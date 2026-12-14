"""The agenda of P.IGE as an ICS feed, for Thunderbird (or a phone) to subscribe to.

What the Agenda shows of its own — events added with « + ajouter » and entries written
ahead for a day — becomes a read-only calendar, refreshed by the reader. Nothing is
written into the calendars P.IGE follows, and they are not repeated in the feed.

* The address carries a random secret (256 bits): whoever has it reads the agenda, so it
  can be replaced (the old one stops working) or switched off from Réglages. It is kept
  encrypted in ``auth.sqlite3`` with the key of the calendar sources, and masked in the
  server's access log.
* Only the title (else the first line), times, place (space › project) and « annulé »
  leave the server: never the rest of an entry's text.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from pige.model import ModelStore
from pige.model.store import Entry, NotFoundError
from pige.server.agenda import Vault
from pige.server.security import AuthStore

FEED_KEY = "agenda_feed"
FEED_PATH = "/api/agenda-feed"
FEED_NAME = "pige.ics"
PAST = timedelta(days=90)
FUTURE = timedelta(days=400)

_SECRET_IN_PATH = re.compile(re.escape(FEED_PATH) + r"/[^/?\s]+")


class _MaskFeedSecret(logging.Filter):
    """Access-log lines show « /api/agenda-feed/... », never the secret."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and any(isinstance(a, str) and FEED_PATH in a for a in record.args):
            record.args = tuple(
                _SECRET_IN_PATH.sub(FEED_PATH + "/...", a) if isinstance(a, str) else a for a in record.args
            )
        return True


def mask_feed_secret_in_logs() -> None:
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _MaskFeedSecret) for f in logger.filters):
        logger.addFilter(_MaskFeedSecret())


def _summary(entry: Entry) -> str:
    if entry.title.strip():
        return entry.title.strip()
    first = next((line.strip() for line in entry.body.splitlines() if line.strip()), "")
    return first[:120] or "(sans titre)"


def feed_ics(
    entries: list[Entry], places: dict[str, str], tz: ZoneInfo, *, origin: str | None, now: datetime
) -> bytes:
    """The entries as one calendar. Times are written in UTC, which every reader understands."""
    import icalendar

    cal = icalendar.Calendar()
    cal.add("prodid", "-//P.IGE//Agenda//FR")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("x-wr-calname", "P.IGE")
    cal.add("refresh-interval", timedelta(minutes=15), parameters={"VALUE": "DURATION"})
    cal.add("x-published-ttl", "PT15M")
    stamp = now.astimezone(timezone.utc)
    for entry in entries:
        event = icalendar.Event()
        event.add("uid", f"{entry.id}@pige")
        event.add("dtstamp", stamp)
        event.add("last-modified", datetime.strptime(entry.updated_at, "%Y-%m-%dT%H:%M:%S.%fZ").replace(
            tzinfo=timezone.utc))
        event.add("summary", _summary(entry))
        day = date.fromisoformat(entry.entry_date)
        if entry.start_time is None:
            event.add("dtstart", day)
            event.add("dtend", day + timedelta(days=1))
            event.add("transp", "TRANSPARENT")
        else:
            begin = datetime.combine(day, time.fromisoformat(entry.start_time), tz)
            event.add("dtstart", begin.astimezone(timezone.utc))
            if entry.end_time is not None:
                end = datetime.combine(day, time.fromisoformat(entry.end_time), tz)
                if end <= begin:  # 22h-1h: ends the next day
                    end = datetime.combine(day + timedelta(days=1), time.fromisoformat(entry.end_time), tz)
                event.add("dtend", end.astimezone(timezone.utc))
        place = places.get(entry.id)
        if place:
            event.add("location", place)
        event.add("status", "CANCELLED" if entry.cancelled else "CONFIRMED")
        if origin:
            event.add("url", f"{origin}/agenda/{entry.entry_date}")
        cal.add_component(event)
    return cal.to_ical()


def build_feed_router(
    store: ModelStore,
    auth_store: AuthStore,
    vault: Vault,
    timezone_name: str,
    public_origin: str | None,
    require_session: Callable[..., str],
) -> APIRouter:
    router = APIRouter(prefix="/api")
    tz = ZoneInfo(timezone_name)

    def current_secret() -> str | None:
        sealed = auth_store.meta(FEED_KEY)
        return vault.open_text(sealed) if sealed else None

    def origin_of(request: Request) -> str:
        return public_origin or str(request.base_url).rstrip("/")

    def view(request: Request) -> dict[str, Any]:
        secret = current_secret()
        url = f"{origin_of(request)}{FEED_PATH}/{secret}/{FEED_NAME}" if secret else None
        return {"url": url}

    @router.get("/v2/agenda-feed")
    def feed_address(request: Request, _sid: str = Depends(require_session)) -> dict[str, Any]:
        return view(request)

    @router.post("/v2/agenda-feed")
    def new_feed_address(request: Request, _sid: str = Depends(require_session)) -> dict[str, Any]:
        """A new address; the previous one, if any, stops working."""
        auth_store.set_meta(FEED_KEY, vault.seal_text(secrets.token_urlsafe(32)))
        return view(request)

    @router.delete("/v2/agenda-feed", status_code=status.HTTP_204_NO_CONTENT)
    def stop_feed(_sid: str = Depends(require_session)) -> Response:
        auth_store.set_meta(FEED_KEY, None)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    def places(entries: list[Entry]) -> dict[str, str]:
        spaces = {s.id: s.name for s in store.list_spaces(include_archived=True)}
        projects: dict[str, str | None] = {}
        out: dict[str, str] = {}
        for e in entries:
            name = spaces.get(e.space_id, "")
            if e.project_id:
                if e.project_id not in projects:
                    try:
                        projects[e.project_id] = store.get_project(e.project_id).name
                    except NotFoundError:
                        projects[e.project_id] = None
                project = projects[e.project_id]
                if project:
                    name = f"{name} › {project}" if name else project
            if name:
                out[e.id] = name
        return out

    @router.api_route(FEED_PATH.removeprefix("/api") + "/{secret}/" + FEED_NAME, methods=["GET", "HEAD"])
    def feed(secret: str, request: Request) -> Response:
        expected = current_secret()
        if not expected or not secrets.compare_digest(secret.encode("utf-8"), expected.encode("utf-8")):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown feed")
        today = datetime.now(tz).date()
        entries = store.planned_entries(today - PAST, today + FUTURE, tz)
        body = feed_ics(entries, places(entries), tz, origin=origin_of(request), now=datetime.now(timezone.utc))
        return Response(
            body,
            media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": f'inline; filename="{FEED_NAME}"'},
        )

    return router
