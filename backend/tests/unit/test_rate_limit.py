import pytest
from app.core.rate_limit import limiter, setup_rate_limiting
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def reset_limits() -> None:
    limiter.reset()  # the limiter is shared, so clear old counts


def test_setup_blocks_requests_over_the_limit() -> None:
    app = FastAPI()
    setup_rate_limiting(app)

    @app.post("/login")
    @limiter.limit("2/minute")
    async def login(request: Request) -> None: ...

    client = TestClient(app)

    assert [client.post("/login").status_code for _ in range(3)] == [200, 200, 429]
