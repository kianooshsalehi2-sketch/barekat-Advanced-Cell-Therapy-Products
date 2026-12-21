"""SQLAlchemy type decorators for application-level encryption of PHI values."""

from __future__ import annotations

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from barekat_cell_therapy.core.config import get_settings
from barekat_cell_therapy.core.crypto import decrypt_db_text, encrypt_db_text


class EncryptedText(TypeDecorator[str]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect):
        if value is None:
            return None
        if get_settings().phi_encryption_enabled and not value.startswith("CFDB1|"):
            return encrypt_db_text(value)
        return value

    def process_result_value(self, value: str | None, dialect):
        return None if value is None else decrypt_db_text(value)


class EncryptedFloat(TypeDecorator[float]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: float | None, dialect):
        if value is None:
            return None
        text_value = str(float(value))
        return encrypt_db_text(text_value) if get_settings().phi_encryption_enabled else text_value

    def process_result_value(self, value: str | None, dialect):
        return None if value is None else float(decrypt_db_text(value))


class EncryptedInteger(TypeDecorator[int]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: int | None, dialect):
        if value is None:
            return None
        text_value = str(int(value))
        return encrypt_db_text(text_value) if get_settings().phi_encryption_enabled else text_value

    def process_result_value(self, value: str | None, dialect):
        return None if value is None else int(decrypt_db_text(value))


class EncryptedBoolean(TypeDecorator[bool]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: bool | None, dialect):
        if value is None:
            return None
        text_value = "true" if value else "false"
        return encrypt_db_text(text_value) if get_settings().phi_encryption_enabled else text_value

    def process_result_value(self, value: str | None, dialect):
        if value is None:
            return None
        return decrypt_db_text(value).strip().lower() in {"true", "1", "yes"}
