import pytest
from fastapi import HTTPException

from app.auth import hall_link
from app.services import qr
from app.services.sessions import Session

# Fake data only (SAFE-030).
FAKE_QR_KEY = "test-only-fake-signing-key"
OTHER_QR_KEY = "test-only-other-signing-key"
CLOSES = "2027-03-06T15:25:00Z"


def _session(public_id="testsession1", closes_at=CLOSES):
    return Session(
        1, public_id, "Example Session 1", None, None, None, None, None, closes_at
    )


@pytest.fixture(autouse=True)
def qr_key(monkeypatch):
    monkeypatch.setenv(qr.KEY_ENV, FAKE_QR_KEY)


def test_game_028_no_token_until_a_link_is_made():
    assert hall_link.token(_session(closes_at=None)) is None
    assert hall_link.path(_session(closes_at=None)) is None


def test_game_028_link_opens_with_its_token():
    session = _session()
    assert hall_link.require_token(session, hall_link.token(session)) is session
    assert hall_link.path(session) == (
        f"/screen/checkin/testsession1?t={hall_link.token(session)}"
    )


def test_arch_010_admin_link_is_https():
    assert hall_link.link("example.test", _session()).startswith(
        "https://example.test/screen/checkin/"
    )


@pytest.mark.parametrize("given", ["", "0" * hall_link.TOKEN_HEX_CHARS, "wrong"])
def test_arch_037_wrong_or_missing_token_is_not_found(given):
    with pytest.raises(HTTPException) as refused:
        hall_link.require_token(_session(), given)
    assert refused.value.status_code == 404


def test_arch_037_no_session_or_no_link_is_not_found():
    for session in (None, _session(closes_at=None)):
        with pytest.raises(HTTPException):
            hall_link.require_token(session, "")


def test_game_028_new_close_time_stops_the_old_link():
    old = hall_link.token(_session())
    moved = _session(closes_at="2027-03-06T15:28:00Z")
    with pytest.raises(HTTPException):
        hall_link.require_token(moved, old)


def test_game_028_one_sessions_token_does_not_open_another():
    token = hall_link.token(_session("testsession1"))
    with pytest.raises(HTTPException):
        hall_link.require_token(_session("testsession2"), token)


def test_arch_023_new_signing_key_stops_old_links(monkeypatch):
    old = hall_link.token(_session())
    monkeypatch.setenv(qr.KEY_ENV, OTHER_QR_KEY)
    with pytest.raises(HTTPException):
        hall_link.require_token(_session(), old)


def test_arch_023_no_signing_key_is_not_found(monkeypatch):
    token = hall_link.token(_session())
    monkeypatch.delenv(qr.KEY_ENV)
    with pytest.raises(HTTPException):
        hall_link.require_token(_session(), token)


def test_arch_023_link_key_is_not_the_signing_key():
    # The token uses a key derived for this one purpose, never the QR key itself.
    assert qr.derived_key(hall_link.PURPOSE) != FAKE_QR_KEY.encode()
    assert qr.derived_key(hall_link.PURPOSE) != qr.derived_key("another-purpose")
