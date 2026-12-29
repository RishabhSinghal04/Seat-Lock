from asyncio import gather
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import sleep
from types import SimpleNamespace

import pytest
from app.core.constants import MAX_CONCURRENT_HASHES
from app.core.security import PasswordService, is_token_stale
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError
from pydantic import SecretStr

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
PASSWORD = SecretStr("correct horse battery staple")


@pytest.fixture
def service() -> PasswordService:
    # Function-scoped on purpose: the asyncio.Semaphore binds to the first event
    # loop that contends on it, and pytest-asyncio gives each test its own loop.
    return PasswordService()


async def test_hash_returns_argon2id_and_not_plaintext(
    service: PasswordService,
) -> None:
    hashed: str = await service.hash(PASSWORD)
    assert hashed.startswith("$argon2id$")
    assert PASSWORD.get_secret_value() not in hashed


async def test_hash_is_salted(service: PasswordService) -> None:
    # Same password twice must give different hashes (random salt).
    assert await service.hash(PASSWORD) != await service.hash(PASSWORD)


async def test_verify_accepts_correct_password(service: PasswordService) -> None:
    hashed: str = await service.hash(PASSWORD)
    assert await service.verify(hashed, PASSWORD) is True


async def test_verify_rejects_wrong_password(service: PasswordService) -> None:
    hashed: str = await service.hash(PASSWORD)
    assert await service.verify(hashed, SecretStr("wrong")) is False


async def test_verify_raises_on_corrupt_hash(service: PasswordService) -> None:
    # A mismatch is a normal False; a corrupt stored hash is a real error.
    with pytest.raises(InvalidHashError):
        await service.verify("not-a-hash", PASSWORD)


def test_dummy_hash_is_a_valid_argon2id_hash(service: PasswordService) -> None:
    assert service.dummy_hash.startswith("$argon2id$")


def test_needs_rehash_true_for_weaker_parameters(service: PasswordService) -> None:
    weak: str = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("x")
    assert service.needs_rehash(weak) is True


async def test_needs_rehash_false_for_fresh_hash(service: PasswordService) -> None:
    assert service.needs_rehash(await service.hash(PASSWORD)) is False


async def test_concurrent_hashing_is_capped(
    service: PasswordService, monkeypatch: pytest.MonkeyPatch
) -> None:
    limit: int = MAX_CONCURRENT_HASHES
    lock = Lock()
    running = peak = 0

    def probe(_password: str) -> str:
        # Cheap stand-in for argon2 that records how many run at the same time.
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        sleep(0.05)
        with lock:
            running -= 1
        return "hash"

    monkeypatch.setattr(service, "_hasher", SimpleNamespace(hash=probe))
    await gather(*(service.hash(PASSWORD) for _ in range(limit * 3)))
    assert 1 < peak <= limit  # parallel, but never above the cap


def test_token_is_never_stale_without_a_password_change() -> None:
    assert not is_token_stale(NOW, None)


def test_token_issued_before_the_change_is_stale() -> None:
    assert is_token_stale(NOW, NOW + timedelta(seconds=1))


def test_token_issued_at_or_after_the_change_is_fresh() -> None:
    assert not is_token_stale(NOW, NOW)
    assert not is_token_stale(NOW + timedelta(seconds=1), NOW)
