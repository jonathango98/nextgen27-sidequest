import pytest

from app.config import load_config
from app.db import connect, migrate
from app.routes.staff.console import DASH_NOTES
from app.services import (
    booths,
    churches,
    connections,
    dashboard_preview,
    game_state,
    journal,
    leaderboards,
    players,
    sessions,
)
from app.services.staff import create_account
from tests.conftest import make_fake_pin

CONFIG = load_config()


@pytest.fixture
def preview_conn(tmp_path, monkeypatch):
    # The preview seeds above this one, as the app runs them at start (ENG-113).
    monkeypatch.setenv(
        players.PREVIEW_PIN_ENV, make_fake_pin(CONFIG["auth"]["pin_digits"])
    )
    conn = connect(tmp_path / "preview.db")
    migrate(conn)
    churches.seed_examples(conn)
    create_account(conn, "test-admin-1", "test password only 1", "admin")
    players.seed_preview(conn, CONFIG)
    connections.seed_preview(conn, CONFIG)
    sessions.seed_preview(conn)
    leaderboards.seed_preview(conn, CONFIG)
    journal.seed_preview(conn, sessions.PREVIEW_ENDED_SESSION)
    booths.seed_preview(conn)
    yield conn
    conn.close()


def _actions(conn):
    return {r["action"] for r in conn.execute("SELECT action FROM audit_log")}


def test_eng_113_dashboard_preview_fills_every_dashboard_part_once(preview_conn):
    conn = preview_conn
    assert "dashboard examples" in dashboard_preview.seed_preview(conn, CONFIG)
    counts = {
        t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]
        for t in ("player", "connection", "audit_log", "takeaway", "point_ledger")
    }
    assert (
        dashboard_preview.seed_preview(conn, CONFIG) == []
    )  # a restart adds nothing twice
    for table, n in counts.items():
        assert conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == n
    # ARCH-050: each kind of admin action, written by the real services.
    assert {
        "manual_award",
        "manual_revoke",
        "review_approve",
        "review_reject",
        "pause",
        "game_on",
        "church_hide",
        "church_show",
    } <= _actions(conn)
    # SAFE-007: more notes wait than the dashboard lists.
    waiting = conn.execute(
        "SELECT count(*) AS n FROM takeaway WHERE review_status = 'pending'"
    ).fetchone()["n"]
    assert waiting > DASH_NOTES
    # ARCH-062: the burst player tops the list.
    top = connections.most_connected(conn)[0]
    assert top.connections == len(dashboard_preview.BURST[1])
    # The game and the church list end as they started.
    assert game_state.current_state(conn) == "on"
    assert not conn.execute(
        "SELECT is_hidden FROM church WHERE name = ?", (churches.EXAMPLE_CHURCHES[2],)
    ).fetchone()["is_hidden"]


def test_eng_113_dashboard_preview_leaves_an_off_game_off(preview_conn):
    game_state.set_state(preview_conn, "off")
    dashboard_preview.seed_preview(preview_conn, CONFIG)
    assert game_state.current_state(preview_conn) == "off"
    assert not {"pause", "game_on"} & _actions(preview_conn)


def test_eng_113_dashboard_preview_needs_the_preview_pin(tmp_path, monkeypatch):
    monkeypatch.delenv(players.PREVIEW_PIN_ENV, raising=False)
    conn = connect(tmp_path / "preview.db")
    migrate(conn)
    churches.seed_examples(conn)
    create_account(conn, "test-admin-1", "test password only 1", "admin")
    sessions.seed_preview(conn)
    assert dashboard_preview.seed_preview(conn, CONFIG) == []
    assert conn.execute("SELECT count(*) AS n FROM audit_log").fetchone()["n"] == 0
    conn.close()


def _statuses_shown(conn):
    one = lambda sql: conn.execute(sql).fetchone() is not None
    return {
        "hidden note": one("SELECT 1 FROM takeaway WHERE review_status = 'hidden'"),
        "locked player": one(
            "SELECT 1 FROM player WHERE locked_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
        ),
        "staff off": one("SELECT 1 FROM staff_account WHERE is_active = 0"),
        "church hidden": one(
            f"SELECT 1 FROM church WHERE is_hidden = 1 AND name = '{dashboard_preview.HIDDEN_CHURCH}'"
        ),
        "check-in open": one(
            "SELECT 1 FROM session WHERE starts_at IS NULL AND checkin_opened_at IS NOT NULL"
        ),
        "start time": one("SELECT 1 FROM session WHERE starts_at IS NOT NULL"),
        "item turned in": one("SELECT 1 FROM hidden_item WHERE claimed_by IS NOT NULL"),
    }


def test_ui_060_preview_shows_one_of_each_status_once(preview_conn):
    conn = preview_conn
    dashboard_preview.seed_preview(conn, CONFIG)
    assert all(_statuses_shown(conn).values()), _statuses_shown(conn)
    # Test Player 1 keeps logging in with the preview PIN.
    assert (
        conn.execute(
            "SELECT locked_at FROM player WHERE last_name = 'Player 1'"
        ).fetchone()["locked_at"]
        is None
    )
    assert dashboard_preview.seed_preview(conn, CONFIG) == []


def test_ui_060_preview_that_had_the_examples_still_gets_the_statuses(
    preview_conn, monkeypatch
):
    # pr-115 ran the first version of this seed, which had no statuses.
    monkeypatch.setattr(dashboard_preview, "_statuses", lambda *args: [])
    dashboard_preview.seed_preview(preview_conn, CONFIG)
    monkeypatch.undo()
    monkeypatch.setenv(
        players.PREVIEW_PIN_ENV, make_fake_pin(CONFIG["auth"]["pin_digits"])
    )
    added = dashboard_preview.seed_preview(preview_conn, CONFIG)
    assert "dashboard examples" not in added
    assert dashboard_preview.HIDDEN_CHURCH in added
