from html import escape
from re import Pattern, compile
from typing import Annotated

from app.core.constants import CODE_DIGITS
from app.core.rate_limit import limiter
from app.services.demo_inbox import DemoEmail, DemoInbox
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

CODE_PATTERN: Pattern[str] = compile(rf"\b(\d{{{CODE_DIGITS}}})\b")


def render(emails: list[DemoEmail]) -> str:
    if not emails:
        return '<p class="empty">No emails yet.</p>'
    # escape() stops email text from running as HTML (XSS)
    return "".join(
        '<article class="mail">'
        f'<div class="meta">{mail.sent_at:%H:%M:%S} UTC</div>'
        f'<div class="subject">{escape(mail.subject)}</div>'
        f'<p class="body">{CODE_PATTERN.sub(r'<span class="code">\1</span>', escape(mail.body))}</p>'
        "</article>"
        for mail in emails
    )


def create_demo_router(inbox: DemoInbox) -> APIRouter:
    router = APIRouter(prefix="/demo", tags=["demo"])

    @router.get("/emails", response_class=HTMLResponse)
    @limiter.limit("30/minute")
    async def list_emails(
        request: Request, to: Annotated[str, Query(max_length=254)]
    ) -> HTMLResponse:
        return HTMLResponse(
            render(inbox.latest(to)), headers={"Cache-Control": "no-store"}
        )

    return router
