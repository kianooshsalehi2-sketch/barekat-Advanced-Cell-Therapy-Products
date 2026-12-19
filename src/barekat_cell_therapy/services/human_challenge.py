"""Short-lived, single-use human-verification challenges for authentication.

This is a low-friction arithmetic challenge, not a substitute for a managed CAPTCHA
provider against sophisticated automated solvers. It supplements shared IP rate limits.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
from time import monotonic
from typing import Any


_CHALLENGE_ID = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
_REDIS_CONSUME = """
local raw = redis.call('GET', KEYS[1])
if not raw then
  return 0
end
local data = cjson.decode(raw)
if data.digest == ARGV[1] then
  redis.call('DEL', KEYS[1])
  return 1
end
local attempts = tonumber(data.attempts or 0) - 1
if attempts <= 0 then
  redis.call('DEL', KEYS[1])
else
  data.attempts = attempts
  local ttl = redis.call('TTL', KEYS[1])
  redis.call('SET', KEYS[1], cjson.encode(data), 'EX', math.max(ttl, 1))
end
return -1
"""


class HumanChallengeUnavailable(RuntimeError):
    """Raised when a shared challenge backend is required but unavailable."""


class HumanChallengeStore:
    """Issue and atomically consume one-time challenges using Redis or a dev-only cache."""

    TTL_SECONDS = 120
    MAX_ATTEMPTS = 3
    MAX_LOCAL_ITEMS = 10_000

    def __init__(
        self,
        *,
        secret_key: str,
        redis_client: Any | None = None,
        require_redis: bool = False,
    ) -> None:
        if not isinstance(secret_key, str) or not secret_key:
            raise ValueError("A non-empty challenge signing key is required")
        self._secret = secret_key.encode("utf-8")
        self._redis = redis_client
        self._require_redis = require_redis
        self._local: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def _key(challenge_id: str) -> str:
        return "cellforge:human-challenge:" + challenge_id

    def _digest(self, challenge_id: str, answer: str) -> str:
        message = (challenge_id + ":" + answer).encode("utf-8")
        return hmac.new(self._secret, message, hashlib.sha256).hexdigest()

    def _ensure_backend(self) -> None:
        if self._require_redis and self._redis is None:
            raise HumanChallengeUnavailable("Shared challenge storage is unavailable")

    async def issue(self) -> dict[str, Any]:
        self._ensure_backend()
        first = secrets.randbelow(90) + 10
        second = secrets.randbelow(90) + 10
        answer = str(first + second)
        challenge_id = secrets.token_urlsafe(24)
        record = {"digest": self._digest(challenge_id, answer), "attempts": self.MAX_ATTEMPTS}

        if self._redis is not None:
            try:
                await self._redis.set(
                    self._key(challenge_id),
                    json.dumps(record, separators=(",", ":")),
                    ex=self.TTL_SECONDS,
                )
            except Exception as exc:
                raise HumanChallengeUnavailable("Shared challenge storage failed") from exc
        else:
            now = monotonic()
            async with self._lock:
                expired = [
                    key for key, value in self._local.items()
                    if value["expires_at"] <= now
                ]
                for key in expired:
                    self._local.pop(key, None)
                if len(self._local) >= self.MAX_LOCAL_ITEMS:
                    oldest = min(self._local, key=lambda key: self._local[key]["expires_at"])
                    self._local.pop(oldest, None)
                self._local[challenge_id] = {
                    **record,
                    "expires_at": now + self.TTL_SECONDS,
                }

        return {
            "challenge_id": challenge_id,
            "question": "حاصل جمع " + str(first) + " + " + str(second) + " چند است؟",
            "expires_in": self.TTL_SECONDS,
        }

    async def consume(self, challenge_id: str, answer: str) -> bool:
        self._ensure_backend()
        if not isinstance(challenge_id, str) or not _CHALLENGE_ID.fullmatch(challenge_id):
            return False
        normalized = answer.strip() if isinstance(answer, str) else ""
        if len(normalized) > 3 or not normalized.isascii() or not normalized.isdigit():
            normalized = "invalid-answer"
        supplied_digest = self._digest(challenge_id, normalized)

        if self._redis is not None:
            try:
                result = await self._redis.eval(
                    _REDIS_CONSUME,
                    1,
                    self._key(challenge_id),
                    supplied_digest,
                )
            except Exception as exc:
                raise HumanChallengeUnavailable("Shared challenge storage failed") from exc
            return int(result) == 1

        now = monotonic()
        async with self._lock:
            record = self._local.get(challenge_id)
            if record is None or record["expires_at"] <= now:
                self._local.pop(challenge_id, None)
                return False
            if hmac.compare_digest(record["digest"], supplied_digest):
                self._local.pop(challenge_id, None)
                return True
            record["attempts"] -= 1
            if record["attempts"] <= 0:
                self._local.pop(challenge_id, None)
            return False
