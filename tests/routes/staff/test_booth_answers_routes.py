"""Booth answers through the pages (GAME-046, DEC-082, SAFE-045, ARCH-050)."""

import copy
import re

import pytest
from fastapi.testclient import TestClient

from app.auth import csrf, session
from app.auth.current import CurrentPlayer, get_current_player
from app.config import load_config
from app.db import connect
from app.main import create_app
from app.routes.staff import usher
from app.services import booths, qr
from app.services.staff import create_account

# Fake data only (ENG-047, SAFE-030).
FAKE_SESSION_KEY = "test-only-fake-session-key"
FAKE_QR_KEY = "test-only-fake-signing-key"
FAKE_NOW = 1_800_000_000  # fixed clock, not a game number
ADMIN = ("test-admin-1", "test password only 1")
USHER = ("test-usher-1", "test password only 2")
PUBLIC_ID = "testpid01"
CONFIG = load_config()
POINTS = CONFIG["points"]["booth_visit"]  # AI-013
ANSWERS = {
    "answer_example_q1": "Example answer B",
    "answer_example_q2": "Example answer A",
}


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "booth-answers.db"


@pytest.fixture
def client(monkeypatch, db_path):
    monkeypatch.setenv("SQ_DB_PATH", str(db_path))
    monkeypatch.setenv(session.KEY_ENV, FAKE_SESSION_KEY)
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)
    app = create_app()
    app.state.config["booth_questions"] = copy.deepcopy(booths.EXAMPLE_QUESTION_SETS)
    app.dependency_overrides[usher.current_time] = lambda: FAKE_NOW
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        conn = connect(db_path)
        create_account(conn, *ADMIN, "admin")
        create_account(conn, *USHER, "usher")
        conn.execute("INSERT INTO church (name) VALUES ('Example Church A')")
        for n in (1, 2):
            conn.execute(
                "INSERT INTO player"
                " (public_id, first_name, last_name, church_id, is_under_18, pin_hash)"
                " VALUES (?, 'Test', ?, (SELECT id FROM church), 0, 'not-a-real-hash')",
                (f"testpid0{n}", f"Player {n}"),
            )
        conn.execute(
            "INSERT INTO booth (name, question_set) VALUES ('Example Booth A', ?)",
            (booths.EXAMPLE_SET,),
        )
        conn.execute("INSERT INTO booth (name) VALUES ('Example Booth B')")
        conn.close()
        c.get("/staff/login")  # sets the CSRF cookie
        yield c


def _log_in(client, account=USHER):
    username, password = account
    response = client.post(
        "/staff/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303


def _db(db_path, sql, params=()):
    conn = connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _booth(db_path, name):
    return _db(db_path, "SELECT id FROM booth WHERE name = ?", (name,))[0]["id"]


def _post(client, path, data):
    return client.post(
        path,
        data={**data, "csrf_token": client.cookies[csrf.COOKIE]},
        headers={"HX-Request": "true"},
    )


def _scan(client, booth, public_id=PUBLIC_ID):
    code = qr.payload(qr.PLAYER_KIND, public_id, FAKE_NOW, CONFIG["qr"])
    return _post(client, "/usher/booth", {"booth": str(booth), "payload": code})


def _ticket(html):
    return re.search(r'name="ticket" value="([^"]+)"', html).group(1)


def _save(client, booth, ticket, answers=ANSWERS):
    return _post(
        client, "/usher/booth", {"booth": str(booth), "ticket": ticket, **answers}
    )


def _counts(db_path):
    return tuple(
        _db(db_path, f"SELECT count(*) AS n FROM {t}")[0]["n"]
        for t in ("booth_visit", "booth_answer", "point_ledger")
    )


# Usher (GAME-046, GAME-112)


def test_game_046_scan_at_an_asking_booth_shows_the_questions(client, db_path):
    _log_in(client)
    response = _scan(client, _booth(db_path, "Example Booth A"))
    assert response.status_code == 200
    html = response.text
    assert html.count("<select") == 2 and html.count("required") == 2
    assert "Example question 1" in html and "Example answer C" in html
    assert 'class="form booth-questions"' in html
    assert response.headers["cache-control"] == "no-store"
    assert _counts(db_path) == (0, 0, 0)  # nothing saved until Save


def test_game_046_save_records_the_visit_points_and_answers(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    response = _save(client, booth, _ticket(_scan(client, booth).text))
    assert response.status_code == 200
    assert f"Saved! Test P. earned {POINTS} points at Example Booth A." in response.text
    # 03 who-sees-what: the usher sees answers only while recording.
    assert "Example answer B" not in response.text
    assert _counts(db_path) == (1, 2, 1)


def test_game_046_save_without_every_answer_saves_nothing(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    ticket = _ticket(_scan(client, booth).text)
    response = _save(client, booth, ticket, {"answer_example_q1": "Example answer B"})
    assert response.status_code == 400
    assert "Pick an answer for every question." in response.text
    assert _counts(db_path) == (0, 0, 0)


def test_safe_045_free_text_answer_is_refused(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    ticket = _ticket(_scan(client, booth).text)
    answers = {**ANSWERS, "answer_example_q2": "Something typed"}
    assert _save(client, booth, ticket, answers).status_code == 400
    assert _counts(db_path) == (0, 0, 0)


def test_arch_026_save_needs_a_real_ticket(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    response = _save(client, booth, f"{booth}.testpid01.{FAKE_NOW}.forged")
    assert (response.status_code, _counts(db_path)) == (410, (0, 0, 0))


def test_data_024_second_scan_at_an_asking_booth_is_refused(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    _save(client, booth, _ticket(_scan(client, booth).text))
    response = _scan(client, booth)
    assert response.status_code == 409
    assert 'data-error-code="ALREADY_DONE"' in response.text


def test_game_041_booth_without_questions_saves_on_scan(client, db_path):
    _log_in(client)
    response = _scan(client, _booth(db_path, "Example Booth B"), "testpid02")
    assert "Saved! Test P." in response.text and "<select" not in response.text
    assert _counts(db_path) == (1, 0, 1)


# Admin (GAME-110, ARCH-050)


def test_game_110_admin_picks_a_question_set(client, db_path):
    _log_in(client, ADMIN)
    booth = _booth(db_path, "Example Booth B")
    page = client.get("/admin/booths").text
    assert f'<option value="{booths.EXAMPLE_SET}"' in page
    response = client.post(
        "/admin/booths",
        data={
            "action": "questions",
            "booth": str(booth),
            "question_set": booths.EXAMPLE_SET,
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303
    row = _db(db_path, "SELECT question_set FROM booth WHERE id = ?", (booth,))[0]
    assert row["question_set"] == booths.EXAMPLE_SET


def test_game_046_admin_page_says_when_a_set_is_locked(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    _save(client, booth, _ticket(_scan(client, booth).text))
    client.cookies.clear()
    client.get("/staff/login")
    _log_in(client, ADMIN)
    assert "Locked, since this booth has visits." in client.get("/admin/booths").text


def test_game_046_admin_fixes_an_answer_with_an_audit_row(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    _save(client, booth, _ticket(_scan(client, booth).text))
    client.cookies.clear()
    client.get("/staff/login")
    _log_in(client, ADMIN)
    page = client.get(f"/admin/players?player={PUBLIC_ID}").text
    assert "Booth answers" in page and "Example question 1" in page
    answer_id = _db(
        db_path, "SELECT id FROM booth_answer WHERE question_id = 'example_q1'"
    )[0]["id"]
    response = client.post(
        f"/admin/players/{PUBLIC_ID}/booth-answers",
        data={
            "answer_id": str(answer_id),
            "answer": "Example answer C",
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 303
    row = _db(db_path, "SELECT answer FROM booth_answer WHERE id = ?", (answer_id,))[0]
    assert row["answer"] == "Example answer C"
    actions = [r["action"] for r in _db(db_path, "SELECT action FROM audit_log")]
    assert "booth_answer_fix" in actions


def test_game_112_ushers_cannot_change_an_answer(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    _save(client, booth, _ticket(_scan(client, booth).text))
    answer_id = _db(db_path, "SELECT id FROM booth_answer")[0]["id"]
    response = client.post(
        f"/admin/players/{PUBLIC_ID}/booth-answers",
        data={
            "answer_id": str(answer_id),
            "answer": "Example answer C",
            "csrf_token": client.cookies[csrf.COOKIE],
        },
    )
    assert response.status_code == 403


# Player (GAME-046, 03 who-sees-what)


def test_game_046_player_sees_own_answers_on_quests(client, db_path):
    _log_in(client)
    booth = _booth(db_path, "Example Booth A")
    _save(client, booth, _ticket(_scan(client, booth).text))
    client.app.dependency_overrides[get_current_player] = lambda: CurrentPlayer(
        public_id=PUBLIC_ID, score=POINTS
    )
    page = client.get("/quests").text
    assert "Your booth answers" in page and "Example answer B" in page
    client.app.dependency_overrides[get_current_player] = lambda: CurrentPlayer(
        public_id="testpid02", score=0
    )
    other = client.get("/quests").text
    assert "Your booth answers" not in other and "Example answer B" not in other
