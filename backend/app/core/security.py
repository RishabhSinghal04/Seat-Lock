from asyncio import Semaphore, to_thread
from datetime import datetime
from hashlib import sha256
from hmac import new
from secrets import randbelow, token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from pydantic import SecretStr

from app.core.constants import CODE_DIGITS, MAX_CONCURRENT_HASHES
from app.core.logging_config import get_logger


class PasswordService:
    def __init__(self) -> None:
        self._log = get_logger(__name__)
        self._hasher = PasswordHasher()
        self._dummy_hash: str = self._hasher.hash(token_urlsafe(16))
        self._slots = Semaphore(MAX_CONCURRENT_HASHES)

    @property
    def dummy_hash(self) -> str:
        return self._dummy_hash

    async def hash(self, password: SecretStr) -> str:
        async with self._slots:
            return await to_thread(self._hasher.hash, password.get_secret_value())

    async def verify(self, hashed: str, password: SecretStr) -> bool:
        async with self._slots:
            return await to_thread(self._verify, hashed, password.get_secret_value())

    def needs_rehash(self, hashed: str) -> bool:
        return self._hasher.check_needs_rehash(hashed)

    def _verify(self, hashed: str, password: str) -> bool:
        try:
            return self._hasher.verify(hash=hashed, password=password)
        except VerifyMismatchError:
            return False
        except (VerificationError, InvalidHashError):
            self._log.exception("password verification failed")
            raise


class TokenHasher:
    __slots__ = ("_key",)

    def __init__(self, key: bytes) -> None:
        self._key: bytes = key

    def __repr__(self) -> str:
        return "TokenHasher()"

    def hash(self, token: str) -> str:
        return new(key=self._key, msg=token.encode(), digestmod=sha256).hexdigest()


def generate_numeric_code(digits: int = CODE_DIGITS) -> str:
    return f"{randbelow(10**digits):0{digits}d}"


def is_token_stale(issued_at: datetime, password_changed_at: datetime | None) -> bool:
    return password_changed_at is not None and issued_at < password_changed_at
