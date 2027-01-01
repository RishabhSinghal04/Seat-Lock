from asyncio import run

from app.api.v1.demo import create_demo_router
from app.services.demo_inbox import DemoInbox
from fastapi import FastAPI
from fastapi.testclient import TestClient

URL = "/v1/demo/emails"  # "/v1" from include_router + "/demo/emails" from the router


def test_shows_only_own_mail_escaped_with_code() -> None:
    inbox, app = DemoInbox(), FastAPI()
    app.include_router(create_demo_router(inbox), prefix="/v1")
    run(inbox.send(to="A@example.com", subject="<b>Hi</b>", text="Code: 123456"))
    client = TestClient(app)

    mine: str = client.get(URL, params={"to": "a@example.com"}).text
    other: str = client.get(URL, params={"to": "b@example.com"}).text

    assert "&lt;b&gt;Hi&lt;/b&gt;" in mine
    assert '<span class="code">123456</span>' in mine
    assert "No emails yet" in other


def test_keeps_only_newest_mail() -> None:
    inbox = DemoInbox(per_address=1)
    for subject in ("old", "new"):
        run(inbox.send(to="a@example.com", subject=subject, text=""))

    assert [mail.subject for mail in inbox.latest("a@example.com")] == ["new"]
