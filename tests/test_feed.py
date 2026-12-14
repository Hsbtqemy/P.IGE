"""The agenda of P.IGE as an ICS feed: secret address, contents, nothing else leaks."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
icalendar = pytest.importorskip("icalendar")

from fastapi.testclient import TestClient  # noqa: E402

from pige.model.store import Entry  # noqa: E402
from pige.server.app import CSRF_HEADER, create_app  # noqa: E402
from pige.server.auth import hash_password, new_api_token  # noqa: E402
from pige.server.config import Settings  # noqa: E402
from pige.server.feed import _MaskFeedSecret, feed_ics  # noqa: E402

PASSWORD = "correct horse battery staple"
_HASH = hash_password(PASSWORD)
_TOKEN, _TOKEN_HASH = new_api_token()
PARIS = ZoneInfo("Europe/Paris")
WEB = {CSRF_HEADER: "web"}


def _settings(tmp_path, **extra) -> Settings:
    return Settings(
        data_dir=tmp_path, password_hash=_HASH, session_secret="s" * 48, api_token_hashes=frozenset({_TOKEN_HASH}),
        cookie_secure=False, background_jobs=False, **extra,
    )


def web(app) -> TestClient:
    c = TestClient(app)
    assert c.post("/api/login", json={"password": PASSWORD}).status_code == 200
    return c


def events_of(body: bytes) -> dict[str, icalendar.Event]:
    cal = icalendar.Calendar.from_ical(body)
    return {str(e["summary"]): e for e in cal.walk("VEVENT")}


def test_feed_shows_agenda_events_only_with_the_secret(tmp_path):
    app = create_app(_settings(tmp_path, public_origin="https://pige.example.org"))
    c = web(app)
    assert c.get("/api/v2/agenda-feed").json() == {"url": None}
    space = c.post("/api/v2/spaces", json={"name": "FoReLLIS"}, headers=WEB).json()
    project = c.post("/api/v2/projects", json={"space_id": space["id"], "name": "DICODIACHRO"}, headers=WEB).json()
    day = (date.today() + timedelta(days=3)).isoformat()
    c.post("/api/v2/entries", json={
        "entry_date": day, "project_id": project["id"], "kind": "meeting", "title": "Comité", "body": "secret du comité",
        "start_time": "09:30", "end_time": "11:00", "source": "journal", "agenda": True}, headers=WEB)
    c.post("/api/v2/entries", json={
        "entry_date": day, "space_id": space["id"], "kind": "meeting", "title": "Colloque", "body": "Colloque",
        "source": "journal", "agenda": True}, headers=WEB)
    c.post("/api/v2/entries", json={  # written on the day itself: not planned, not in the feed
        "entry_date": date.today().isoformat(), "space_id": space["id"], "title": "Note du jour", "body": "x",
        "source": "journal"}, headers=WEB)

    url = c.post("/api/v2/agenda-feed", headers=WEB).json()["url"]
    assert url.startswith("https://pige.example.org/api/agenda-feed/") and url.endswith("/pige.ics")
    path = url.removeprefix("https://pige.example.org")

    reader = TestClient(app)  # Thunderbird: no session, no token
    r = reader.get(path)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert b"secret du comit" not in r.content
    events = events_of(r.content)
    assert set(events) == {"Comité", "Colloque"}
    meeting = events["Comité"]
    start = datetime.combine(date.fromisoformat(day), datetime.strptime("09:30", "%H:%M").time(), PARIS)
    assert meeting["dtstart"].dt == start.astimezone(timezone.utc)
    assert meeting["dtend"].dt - meeting["dtstart"].dt == timedelta(hours=1, minutes=30)
    assert str(meeting["location"]) == "FoReLLIS › DICODIACHRO"
    assert str(meeting["url"]) == f"https://pige.example.org/agenda/{day}"
    assert events["Colloque"]["dtstart"].dt == date.fromisoformat(day)

    assert reader.get(path.replace("/pige.ics", "x/pige.ics")).status_code == 404
    new_url = c.post("/api/v2/agenda-feed", headers=WEB).json()["url"]
    assert new_url != url and reader.get(path).status_code == 404  # the old address stops working
    assert c.delete("/api/v2/agenda-feed", headers=WEB).status_code == 204
    assert reader.get(new_url.removeprefix("https://pige.example.org")).status_code == 404
    assert c.get("/api/v2/agenda-feed").json() == {"url": None}


def test_feed_address_is_managed_from_the_web_app_only(tmp_path):
    app = create_app(_settings(tmp_path))
    token = TestClient(app, headers={"Authorization": f"Bearer {_TOKEN}"})
    assert token.post("/api/v2/agenda-feed").status_code == 403
    assert token.get("/api/v2/agenda-feed").status_code == 403
    assert TestClient(app).get("/api/v2/agenda-feed").status_code == 401
    assert web(app).post("/api/v2/agenda-feed").status_code == 403  # no client header: CSRF
    assert TestClient(app).get("/api/agenda-feed/anything/pige.ics").status_code == 404


def test_feed_survives_a_new_server_key_by_stopping(tmp_path):
    c = web(create_app(_settings(tmp_path)))
    url = c.post("/api/v2/agenda-feed", headers=WEB).json()["url"]
    other = create_app(Settings(
        data_dir=tmp_path, password_hash=_HASH, session_secret="t" * 48, api_token_hashes=frozenset(),
        cookie_secure=False, background_jobs=False,
    ))
    assert url.startswith("http://testserver/api/agenda-feed/")
    assert TestClient(other).get(urlsplit(url).path).status_code == 404


def _entry(**over) -> Entry:
    base = dict(
        id="e" * 32, space_id="s" * 32, project_id=None, task_id=None, kind="meeting", title="Soirée", body="",
        entry_date="2026-10-24", start_time="22:00", end_time="01:00", decision_applied=None, source="journal",
        mail_message_id=None, created_at="2026-10-01T10:00:00.000000Z", updated_at="2026-10-02T10:00:00.000000Z",
        version=1, revision=1, agenda=True, counted=False,
    )
    base.update(over)
    return Entry(**base)  # type: ignore[arg-type]


def test_ics_times_and_cancelled():
    now = datetime(2026, 10, 20, tzinfo=timezone.utc)
    body = feed_ics([_entry(), _entry(id="f" * 32, title="", body="\nAppel Paul\nsuite", start_time="14:00",
                                      end_time=None, cancelled=True)],
                    {}, PARIS, origin=None, now=now)
    events = events_of(body)
    late = events["Soirée"]
    assert late["dtend"].dt - late["dtstart"].dt == timedelta(hours=3)  # ends the next day
    assert late["uid"] == "e" * 32 + "@pige" and "url" not in late
    call = events["Appel Paul"]
    assert call["status"] == "CANCELLED" and "dtend" not in call


def test_access_log_never_shows_the_secret():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4", "GET", "/api/agenda-feed/S3cr3t/pige.ics?x=1", "1.1", 200), None)
    _MaskFeedSecret().filter(record)
    assert "S3cr3t" not in record.getMessage() and "/api/agenda-feed/.../pige.ics" in record.getMessage()
