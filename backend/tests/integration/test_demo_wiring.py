from app.core.config import Config
from app.main import create_app
from fastapi.testclient import TestClient
from httpx2._models import Response

ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:5500"]


def test_demo_route_and_cors(settings: Config) -> None:
    config: Config = settings.model_copy(
        update={
            "EMAIL_DEMO_ENABLED": True,
            "ALLOWED_ORIGIN": ORIGINS[0],
            "DEMO_ORIGINS": [ORIGINS[1]],
        }
    )
    client = TestClient(create_app(config))

    assert (
        client.get("/v1/demo/emails", params={"to": "a@example.com"}).status_code == 200
    )
    for origin in ORIGINS:  # Both origins must pass the preflight
        response: Response = client.options(
            "/v1/demo/emails",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        # assert response.headers["access-control-allow-origin"] == origin
        # On failure, this prints the origin, status and reason
        assert response.headers.get("access-control-allow-origin") == origin, (
            origin,
            response.status_code,
            response.text,
        )


def test_demo_route_is_absent_when_disabled(settings: Config) -> None:
    client = TestClient(
        create_app(settings.model_copy(update={"EMAIL_DEMO_ENABLED": False}))
    )

    assert (
        client.get("/v1/demo/emails", params={"to": "a@example.com"}).status_code == 404
    )
