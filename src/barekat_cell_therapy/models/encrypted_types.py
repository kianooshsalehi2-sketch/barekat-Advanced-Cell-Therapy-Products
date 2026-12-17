"""SQLAlchemy encrypted column types for application-layer PHI protection."""
from __future__ import annotations

from typing import Any

from sqlalchemy.types import Text, TypeDecorator

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.encryption import decrypt_text, encrypt_text, is_encrypted


class _EncryptedBase(TypeDecorator):
    impl = Text
    cache_ok = True
    python_type = object

    def __init__(self, context: str):
        super().__init__()
        self.context = context

    def _serialize(self, value: Any) -> str:
        return str(value)

    def _deserialize(self, value: str) -> Any:
        return value

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None:
            return None
        serialized = self._serialize(value)
        if get_settings().phi_encryption_enabled:
            return encrypt_text(serialized, self.context)
        return serialized

    def process_result_value(self, value: str | None, dialect) -> Any:
        if value is None:
            return None
        if is_encrypted(value):
            value = decrypt_text(value, self.context)
        elif get_settings().phi_encryption_enabled:
            raise ValueError(
                f"Plaintext value found in encrypted database column {self.context}; "
                "run the PHI encryption migration before enabling the application."
            )
        return self._deserialize(value)


class EncryptedText(_EncryptedBase):
    """Encrypt text/JSON columns while preserving the Python string API."""

    python_type = str


class EncryptedFloat(_EncryptedBase):
    python_type = float

    def _deserialize(self, value: str) -> float:
        return float(value)


class EncryptedInteger(_EncryptedBase):
    python_type = int

    def _deserialize(self, value: str) -> int:
        return int(value)


class EncryptedBoolean(_EncryptedBase):
    python_type = bool

    def _serialize(self, value: Any) -> str:
        return "1" if bool(value) else "0"

    def _deserialize(self, value: str) -> bool:
        if value not in {"0", "1"}:
            raise ValueError("Invalid encrypted Boolean representation")
        return value == "1"
