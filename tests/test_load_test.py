import asyncio
import copy
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
import segno
from fastapi.testclient import TestClient

from app.auth import screen_key, session
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.services import qr, staff
from scripts import load_test as lt

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
FAKE_SCREEN_KEY = "test-only-fake-screen-key"
FAKE_PASSWORD = "test-only-fake-password"
CHURCHES = ("Example Church A", "Example Church B")
STAGING = "https://staging.example.test"


def _results(ms_list, ok=True):
    return [lt.Result("join", "GET /join", ms, ok) for ms in ms_list]


def test_arch_071_refuses_host_not_allowed():
    with pytest.raises(lt.LoadTestError):
        lt.check_host(STAGING, None)
    with pytest.raises(lt.LoadTestError):
        lt.check_host("https://prod.example.test", "staging.example.test")


def test_arch_071_allows_listed_host():
    lt.check_host(STAGING, "other.example.test, Staging.Example.Test")


def test_arch_071_main_refuses_before_any_request(monkeypatch):
    monkeypatch.delenv(lt.ALLOWED_HOSTS_ENV, raising=False)
    assert lt.main(["--base-url", STAGING]) == 2


def test_arch_072_profile_reads_config():
    cfg = load_config()
    profile = lt.profile_from_config(cfg)
    assert profile.signups == cfg["load_test"]["signups"]
    assert profile.spread_seconds == cfg["load_test"]["signup_spread_seconds"]
    assert profile.play_seconds == cfg["load_test"]["play_minutes"] * 60
    assert profile.p95_target_ms == cfg["load_test"]["p95_target_ms"]
    assert profile.ushers == cfg["load_test"]["ushers"]
    assert profile.admins == cfg["load_test"]["admins"]
    assert profile.screens == cfg["load_test"]["screens"]
    doubled = lt.profile_from_config(cfg, scale=2)
    assert doubled.signups == 2 * profile.signups


def test_arch_070_p95_is_nearest_rank():
    values = list(range(1, 101))
    assert lt.percentile(values, 95) == 95
    assert lt.percentile(values, 50) == 50
    assert lt.percentile([7], 95) == 7


def test_arch_070_summary_passes_under_target():
    target = load_config()["load_test"]["p95_target_ms"]
    lines, passed = lt.summarize(_results([target / 2] * 20), target)
    assert passed
    assert lines[-1].startswith("PASS all")


def test_arch_070_slow_group_fails_even_when_most_requests_are_fast():
    target = load_config()["load_test"]["p95_target_ms"]
    slow = [lt.Result("admin", "GET /admin", target * 2, True)]
    lines, passed = lt.summarize(_results([target / 2] * 99) + slow, target)
    assert not passed
    assert any(line.startswith("PASS all") for line in lines)
    assert any(line.startswith("FAIL admin") for line in lines)


def test_arch_070_summary_fails_over_target():
    target = load_config()["load_test"]["p95_target_ms"]
    _, passed = lt.summarize(_results([target / 2] * 18 + [target * 2] * 2), target)
    assert not passed


def test_arch_070_summary_fails_on_any_failed_request():
    target = load_config()["load_test"]["p95_target_ms"]
    results = _results([target / 2] * 19) + _results([target / 2], ok=False)
    _, passed = lt.summarize(results, target)
    assert not passed


def test_arch_070_summary_says_why_requests_failed():
    target = load_config()["load_test"]["p95_target_ms"]
    failed = [lt.Result("join", "GET /join", target / 2, False, "HTTP 502")] * 2
    lines, _ = lt.summarize(_results([target / 2] * 18) + failed, target)
    assert "Failed: 2 x GET /join: HTTP 502" in lines


def test_dec_031_summary_passes_when_retry_worked():
    target = load_config()["load_test"]["p95_target_ms"]
    failed = lt.Result("play", "GET /code/qr", target / 2, False, "ConnectError", True)
    lines, passed = lt.summarize(_results([target / 2] * 19) + [failed], target)
    assert passed
    assert "Failed: 1 x GET /code/qr: ConnectError, worked on retry" in lines


def _svg(payload):
    return segno.make(payload).svg_inline(border=4, omitsize=True, title="My Code")


def test_arch_020_reads_the_code_from_the_page():
    payload = "SQ1.P.FakePlayerId.123456"
    assert lt.read_code(_svg(payload)) == payload


def _run(coroutine):
    # Its own thread: the browser tests leave an event loop running in this one.
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(asyncio.run, coroutine).result()


def _tiny_day(transport):
    """A few phones and quick polls, not the real profile, so the test is short."""
    cfg = copy.deepcopy(load_config())
    cfg["qr"] |= {"incoming_poll_seconds": 0.1, "poll_retry_seconds": 0.01}
    cfg["main_screen"]["rotate_seconds"] = 0.2
    profile = lt.Profile(
        signups=6,
        spread_seconds=0,
        play_seconds=4,
        p95_target_ms=1,
        ushers=2,
        admins=2,
        screens=1,
        player_every_seconds=0.4,
        staff_every_seconds=0.1,
    )
    logins = {role: (user, FAKE_PASSWORD) for user, role, _ in staff.PREVIEW_ACCOUNTS}
    return lt.Day("https://testserver", profile, cfg, logins, transport)


def test_dec_031_failed_refresh_is_retried_once():
    calls = []

    def answer(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            raise httpx2.ConnectError("fake dropped connection")
        return httpx2.Response(200, text=f"load delay:30s {_svg('fake')}")

    async def go():
        player = lt.Player(_tiny_day(httpx2.MockTransport(answer)), 0)
        await player.refresh_code()
        await player.client.aclose()
        return player.day.results

    first, retry = _run(go())
    assert (first.route, first.ok, first.recovered) == ("GET /code/qr", False, True)
    assert (retry.route, retry.ok) == ("GET /code/qr retry", True)


def test_safe_030_staff_passwords_come_from_the_environment():
    with pytest.raises(lt.LoadTestError):
        lt.staff_logins({})


def test_arch_070_summary_fails_with_no_requests():
    _, passed = lt.summarize([], load_config()["load_test"]["p95_target_ms"])
    assert not passed


@pytest.fixture
def app(monkeypatch, tmp_path):
    db_path = tmp_path / "load.db"
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    monkeypatch.setenv(screen_key.KEY_ENV, FAKE_SCREEN_KEY)
    app = create_app()
    with TestClient(app):  # runs the migrations
        conn = connect(db_path)
        conn.executemany(
            "INSERT INTO church (name) VALUES (?)", [(n,) for n in CHURCHES]
        )
        for username, role, _ in staff.PREVIEW_ACCOUNTS:
            staff.create_account(conn, username, FAKE_PASSWORD, role)
        conn.close()
        yield app, db_path


def test_arch_072_whole_game_day(app):
    app, db_path = app
    day = _tiny_day(httpx2.ASGITransport(app=app))
    results = _run(lt.run(day))

    assert all(r.ok for r in results), [r for r in results if not r.ok]
    seen = {(r.phase, r.route) for r in results}
    for expected in (
        ("join", "POST /join pin"),
        ("play", "GET /code/incoming"),
        ("play", "POST /scan friend"),
        ("play", "POST /connections/{id}/answer"),
        ("checkin", "POST /scan session"),
        ("paused", "GET /"),
        ("journal", "POST /journal"),
        ("login", "POST /login"),
        ("wrapped", "GET /wrapped/card/{n}.png"),
        ("usher", "POST /usher/scan"),
        ("usher", "POST /usher/booth"),
        ("usher", "POST /usher/box-claim"),
        ("usher", "POST /usher/hidden-item"),
        ("admin", "POST /admin/players/{id}/undo"),
        ("screen", "GET /screen/checkin/{id}"),
        ("screen", "GET /screen/recap"),
    ):
        assert expected in seen
    # Every page a player or an admin can open was opened.
    assert {("play", f"GET {page}") for page in lt.PLAYER_PAGES} <= seen
    assert {("admin", f"GET {page}") for page in lt.ADMIN_PAGES} <= seen

    conn = connect(db_path)
    players = conn.execute("SELECT first_name, is_under_18 FROM player").fetchall()
    counts = {
        table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("connection", "icebreaker_answer", "takeaway")
    }
    conn.close()
    assert len(players) == day.profile.signups
    # SAFE-030: fake adults only.
    assert all(
        p["first_name"] == lt.FIRST_NAME and not p["is_under_18"] for p in players
    )
    assert counts["connection"] > 0
    assert counts["icebreaker_answer"] > counts["connection"]  # both phones answered
    assert counts["takeaway"] == day.profile.signups
