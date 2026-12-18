"""Regression tests for the one-time human-verification challenge."""
import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient

from barekat_cell_therapy.api.main import create_app
from barekat_cell_therapy.core.database import Base, engine
from barekat_cell_therapy.services.human_challenge import (
    HumanChallengeStore,
    HumanChallengeUnavailable,
)


def solve(question: str) -> str:
    match = re.search(r"([0-9]{2})\s*\+\s*([0-9]{2})", question)
    assert match, question
    return str(int(match.group(1)) + int(match.group(2)))


def test_local_challenges_are_single_use_and_reject_wrong_answers():
    store = HumanChallengeStore(secret_key="unit-test-secret-key")

    async def run():
        challenge = await store.issue()
        answer = solve(challenge["question"])
        assert await store.consume(challenge["challenge_id"], "0") is False
        assert await store.consume(challenge["challenge_id"], answer) is True
        assert await store.consume(challenge["challenge_id"], answer) is False

    asyncio.run(run())


def test_wrong_answers_exhaust_the_challenge_after_three_attempts():
    store = HumanChallengeStore(secret_key="unit-test-secret-key")

    async def run():
        challenge = await store.issue()
        for _ in range(store.MAX_ATTEMPTS):
            assert await store.consume(challenge["challenge_id"], "999") is False
        assert await store.consume(challenge["challenge_id"], solve(challenge["question"])) is False

    asyncio.run(run())


def test_challenge_store_fails_closed_when_shared_redis_is_required():
    store = HumanChallengeStore(
        secret_key="unit-test-secret-key",
        redis_client=None,
        require_redis=True,
    )
    with pytest.raises(HumanChallengeUnavailable):
        asyncio.run(store.issue())


class FakeRedis:
    def __init__(self):
        self.items = {}

    async def set(self, key, value, ex):
        self.items[key] = {"value": value, "ttl": ex}
        return True

    async def eval(self, script, key_count, key, supplied_digest):
        item = self.items.get(key)
        if item is None:
            return 0
        record = json.loads(item["value"])
        if record["digest"] == supplied_digest:
            self.items.pop(key, None)
            return 1
        record["attempts"] -= 1
        if record["attempts"] <= 0:
            self.items.pop(key, None)
        else:
            item["value"] = json.dumps(record)
        return -1


def test_redis_backed_challenge_consumption_is_single_use():
    redis = FakeRedis()
    store = HumanChallengeStore(
        secret_key="unit-test-secret-key",
        redis_client=redis,
        require_redis=True,
    )

    async def run():
        challenge = await store.issue()
        answer = solve(challenge["question"])
        assert await store.consume(challenge["challenge_id"], answer) is True
        assert await store.consume(challenge["challenge_id"], answer) is False

    asyncio.run(run())


def test_auth_api_requires_challenge_and_rejects_replay():
    Base.metadata.create_all(engine)
    with TestClient(create_app()) as client:
        payload = {"email": "missing-user@example.test", "password": "not-the-password"}
        missing = client.post("/api/v1/auth/login", json=payload)
        assert missing.status_code == 400
        assert "Human verification" in missing.json()["detail"]

        issued = client.get("/api/v1/auth/challenge")
        assert issued.status_code == 200
        challenge = issued.json()
        assert "answer" not in challenge
        headers = {
            "X-Human-Challenge-ID": challenge["challenge_id"],
            "X-Human-Challenge-Answer": solve(challenge["question"]),
        }
        failed_login = client.post("/api/v1/auth/login", json=payload, headers=headers)
        assert failed_login.status_code == 401
        replay = client.post("/api/v1/auth/login", json=payload, headers=headers)
        assert replay.status_code == 400
