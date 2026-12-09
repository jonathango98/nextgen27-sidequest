import sqlite3
import threading

import pytest

from app.config import load_config
from app.db import connect
from app.services import booths
from app.services.booths import BoothRefused
from app.services.game_state import GameNotOn, set_state
from app.services.staff import create_account
from tests.conftest import seed_fake_players

PLAYERS = ("testpid01", "testpid02")  # fake data (ENG-047)


@pytest.fixture
def cfg():
    return load_config()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "side-quest.db"


@pytest.fixture
def ids(db_path):
    return seed_fake_players(db_path, *PLAYERS)


@pytest.fixture
def conn(db_path, ids):
    conn = connect(db_path)
    yield conn
    conn.close()


@pytest.fixture
def admin(conn):
    return create_account(conn, "test-admin", "example-password-1", "admin")


@pytest.fixture
def usher(conn):
    return create_account(conn, "test-usher", "example-password-2", "usher")


@pytest.fixture
def booth(conn, admin):
    return booths.add_booth(conn, "Example Booth A", admin)


def _refused(call) -> BoothRefused:
    with pytest.raises(BoothRefused) as refused:
        call()
    return refused.value


def _visit(conn, booth, usher, cfg, public_id="testpid01"):
    return booths.record_visit(
        conn, booth_id=booth, public_id=public_id, staff_id=usher, config=cfg
    )


def _score(conn, player_id):
    return conn.execute(
        "SELECT coalesce(sum(amount), 0) FROM point_ledger WHERE player_id = ?",
        (player_id,),
    ).fetchone()[0]


def _audit_actions(conn):
    return [
        r["action"] for r in conn.execute("SELECT action FROM audit_log ORDER BY id")
    ]


# Booths (GAME-110)


def test_game_110_admin_adds_booths_listed_by_name(conn, admin):
    booths.add_booth(conn, "  Example   Booth B ", admin)
    booths.add_booth(conn, "Example Booth A", admin)
    assert [b.name for b in booths.list_booths(conn)] == [
        "Example Booth A",
        "Example Booth B",
    ]
    assert _audit_actions(conn) == ["booth_add", "booth_add"]


def test_game_110_same_booth_name_is_refused(conn, admin, booth):
    refused = _refused(lambda: booths.add_booth(conn, "example booth a", admin))
    assert (refused.status, refused.code) == (400, "BAD_INPUT")
    assert "Example Booth A" in refused.message
    assert len(booths.list_booths(conn)) == 1


@pytest.mark.parametrize("name", ["", "   ", "x" * (booths.NAME_MAX_CHARS + 1)])
def test_game_110_booth_name_must_fit(conn, admin, name):
    assert _refused(lambda: booths.add_booth(conn, name, admin)).code == "BAD_INPUT"


def test_game_110_admin_renames_a_booth(conn, admin, booth):
    assert booths.rename_booth(conn, booth, "Example Booth C", admin)
    assert booths.find_booth(conn, booth).name == "Example Booth C"
    assert _audit_actions(conn)[-1] == "booth_rename"


def test_game_110_rename_to_the_same_name_writes_nothing(conn, admin, booth):
    assert not booths.rename_booth(conn, booth, "Example Booth A", admin)
    assert _audit_actions(conn) == ["booth_add"]


def test_game_110_rename_can_change_only_the_case(conn, admin, booth):
    assert booths.rename_booth(conn, booth, "EXAMPLE BOOTH A", admin)


def test_game_110_rename_to_another_booths_name_is_refused(conn, admin, booth):
    other = booths.add_booth(conn, "Example Booth B", admin)
    refused = _refused(
        lambda: booths.rename_booth(conn, other, "Example Booth A", admin)
    )
    assert refused.code == "BAD_INPUT"


def test_game_110_rename_a_missing_booth(conn, admin):
    assert (
        _refused(lambda: booths.rename_booth(conn, 999, "Example", admin)).status == 404
    )


# Hidden item numbers (GAME-110, DATA-025, SAFE-010)


def test_game_110_admin_adds_item_numbers_in_order(conn, admin):
    booths.add_item(conn, "12", admin)
    booths.add_item(conn, " 3 ", admin)
    assert [i.item_number for i in booths.list_items(conn)] == [3, 12]
    assert _audit_actions(conn) == ["hidden_item_add", "hidden_item_add"]


def test_data_025_same_item_number_is_refused(conn, admin):
    booths.add_item(conn, "7", admin)
    refused = _refused(lambda: booths.add_item(conn, "07", admin))
    assert (refused.code, refused.message) == (
        "BAD_INPUT",
        "Item 7 is already in the list.",
    )


@pytest.mark.parametrize(
    "text",
    ["", "0", "-1", "+7", "1.5", "7_0", "٧", "abc", str(booths.ITEM_NUMBER_MAX + 1)],
)
def test_game_110_item_number_must_be_a_whole_number_in_range(conn, admin, text):
    assert _refused(lambda: booths.add_item(conn, text, admin)).code == "BAD_INPUT"


def test_game_110_admin_removes_an_unclaimed_number(conn, admin):
    item = booths.add_item(conn, "5", admin)
    assert booths.remove_item(conn, item, admin) == 5
    assert booths.list_items(conn) == []
    assert _audit_actions(conn)[-1] == "hidden_item_remove"


def test_game_043_turned_in_item_stays_in_the_list(conn, admin, usher, ids):
    item = booths.add_item(conn, "5", admin)
    conn.execute(
        "UPDATE hidden_item SET claimed_by = ?, recorded_by = ?, claimed_at = 'x' WHERE id = ?",
        (ids["testpid01"], usher, item),
    )
    refused = _refused(lambda: booths.remove_item(conn, item, admin))
    assert (refused.status, refused.code) == (409, "ITEM_CLAIMED")
    assert booths.list_items(conn)[0].is_claimed


def test_game_110_remove_a_missing_item(conn, admin):
    assert _refused(lambda: booths.remove_item(conn, 999, admin)).status == 404


# Booth visits (GAME-041, DATA-024)


def test_game_041_booth_visit_gives_points_from_config(conn, booth, usher, cfg, ids):
    visit = _visit(conn, booth, usher, cfg)
    amount = cfg["points"]["booth_visit"]  # AI-013
    assert visit == booths.Visit("Example Booth A", amount)
    assert _score(conn, ids["testpid01"]) == amount
    row = conn.execute("SELECT * FROM booth_visit").fetchone()
    assert (row["player_id"], row["booth_id"], row["recorded_by"]) == (
        ids["testpid01"],
        booth,
        usher,
    )
    ledger = conn.execute("SELECT * FROM point_ledger").fetchone()
    assert (ledger["reason_code"], ledger["source_type"], ledger["source_id"]) == (
        "booth_visit",
        "booth_visit",
        row["id"],
    )


def test_data_024_second_visit_to_a_booth_pays_nothing(conn, booth, usher, cfg, ids):
    _visit(conn, booth, usher, cfg)
    refused = _refused(lambda: _visit(conn, booth, usher, cfg))
    assert (refused.status, refused.code) == (409, "ALREADY_DONE")
    assert _score(conn, ids["testpid01"]) == cfg["points"]["booth_visit"]


def test_game_041_another_booth_or_player_still_earns(
    conn, admin, booth, usher, cfg, ids
):
    other = booths.add_booth(conn, "Example Booth B", admin)
    _visit(conn, booth, usher, cfg)
    _visit(conn, other, usher, cfg)
    _visit(conn, booth, usher, cfg, public_id="testpid02")
    assert _score(conn, ids["testpid01"]) == 2 * cfg["points"]["booth_visit"]
    assert _score(conn, ids["testpid02"]) == cfg["points"]["booth_visit"]


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_game_102_booth_visit_refused_unless_game_is_on(
    conn, booth, usher, cfg, ids, state, code
):
    set_state(conn, state)
    with pytest.raises(GameNotOn) as refused:
        _visit(conn, booth, usher, cfg)
    assert refused.value.error_code == code
    assert conn.execute("SELECT count(*) FROM booth_visit").fetchone()[0] == 0
    assert _score(conn, ids["testpid01"]) == 0


def test_game_041_missing_booth_or_player_saves_nothing(conn, booth, usher, cfg):
    assert _refused(lambda: _visit(conn, 999, usher, cfg)).status == 404
    assert (
        _refused(lambda: _visit(conn, booth, usher, cfg, public_id="nobody")).status
        == 404
    )
    assert conn.execute("SELECT count(*) FROM booth_visit").fetchone()[0] == 0


def test_data_024_two_ushers_at_once_pay_once(db_path, conn, booth, usher, cfg, ids):
    other_usher = create_account(conn, "test-usher-2", "example-password-3", "usher")
    results = []

    def scan(staff_id):
        own = connect(db_path)
        try:
            _visit(own, booth, staff_id, cfg)
            results.append("saved")
        except BoothRefused as refused:
            results.append(refused.code)
        finally:
            own.close()

    threads = [threading.Thread(target=scan, args=(s,)) for s in (usher, other_usher)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ALREADY_DONE", "saved"]
    assert _score(conn, ids["testpid01"]) == cfg["points"]["booth_visit"]


# Hidden item turn-ins (GAME-043, DATA-025). Fake item numbers only (SAFE-010).


@pytest.fixture
def item(conn, admin):
    return booths.add_item(conn, "1", admin)


def _claim(conn, usher, cfg, text="1", public_id="testpid01"):
    return booths.claim_item(
        conn, item_text=text, public_id=public_id, staff_id=usher, config=cfg
    )


def test_game_043_first_player_claims_item_with_points_from_config(
    conn, item, usher, cfg, ids
):
    claim = _claim(conn, usher, cfg)
    amount = cfg["points"]["hidden_item"]  # AI-013
    assert claim == booths.ItemClaim(1, amount)
    assert _score(conn, ids["testpid01"]) == amount
    row = conn.execute("SELECT * FROM hidden_item WHERE id = ?", (item,)).fetchone()
    assert (row["claimed_by"], row["recorded_by"]) == (ids["testpid01"], usher)
    assert row["claimed_at"] is not None
    ledger = conn.execute("SELECT * FROM point_ledger").fetchone()
    assert (ledger["reason_code"], ledger["source_type"], ledger["source_id"]) == (
        "hidden_item",
        "hidden_item",
        item,
    )
    assert booths.list_items(conn)[0].is_claimed


def test_game_043_second_claim_by_another_player_is_refused(
    conn, item, usher, cfg, ids
):
    _claim(conn, usher, cfg)
    refused = _refused(lambda: _claim(conn, usher, cfg, public_id="testpid02"))
    assert (refused.status, refused.code, refused.message) == (
        409,
        "ITEM_CLAIMED",
        "This item was already turned in.",
    )
    assert _score(conn, ids["testpid02"]) == 0
    row = conn.execute("SELECT claimed_by FROM hidden_item").fetchone()
    assert row["claimed_by"] == ids["testpid01"]


def test_game_043_same_player_cannot_claim_an_item_twice(conn, item, usher, cfg, ids):
    _claim(conn, usher, cfg)
    assert _refused(lambda: _claim(conn, usher, cfg)).code == "ITEM_CLAIMED"
    assert _score(conn, ids["testpid01"]) == cfg["points"]["hidden_item"]


def test_game_043_one_player_can_turn_in_different_items(
    conn, admin, item, usher, cfg, ids
):
    booths.add_item(conn, "2", admin)
    _claim(conn, usher, cfg, text="1")
    _claim(conn, usher, cfg, text="2")
    assert _score(conn, ids["testpid01"]) == 2 * cfg["points"]["hidden_item"]


def test_game_043_number_not_in_the_list_saves_nothing(conn, item, usher, cfg, ids):
    refused = _refused(lambda: _claim(conn, usher, cfg, text="2"))
    assert (refused.status, refused.code) == (404, "NOT_FOUND")
    assert "Item 2" in refused.message
    assert _score(conn, ids["testpid01"]) == 0


@pytest.mark.parametrize("text", ["", "abc", "0", "-1", "1.5", "+1", "10000"])
def test_game_043_bad_item_number_is_refused(conn, item, usher, cfg, ids, text):
    refused = _refused(lambda: _claim(conn, usher, cfg, text=text))
    assert (refused.status, refused.code) == (400, "BAD_INPUT")
    assert conn.execute("SELECT claimed_by FROM hidden_item").fetchone()[0] is None


def test_game_043_unknown_player_saves_nothing(conn, item, usher, cfg):
    refused = _refused(lambda: _claim(conn, usher, cfg, public_id="nobody"))
    assert refused.status == 404
    assert conn.execute("SELECT claimed_by FROM hidden_item").fetchone()[0] is None
    assert conn.execute("SELECT count(*) FROM point_ledger").fetchone()[0] == 0


@pytest.mark.parametrize(("state", "code"), [("paused", "PAUSED"), ("off", "GAME_OFF")])
def test_game_102_item_turn_in_refused_unless_game_is_on(
    conn, item, usher, cfg, ids, state, code
):
    set_state(conn, state)
    with pytest.raises(GameNotOn) as refused:
        _claim(conn, usher, cfg)
    assert refused.value.error_code == code
    assert conn.execute("SELECT claimed_by FROM hidden_item").fetchone()[0] is None
    assert _score(conn, ids["testpid01"]) == 0


def test_data_025_claimed_item_never_changes(conn, item, usher, cfg, ids):
    _claim(conn, usher, cfg)
    with pytest.raises(sqlite3.IntegrityError, match="already claimed"):
        conn.execute(
            "UPDATE hidden_item SET claimed_by = ? WHERE id = ?",
            (ids["testpid02"], item),
        )


def test_data_025_two_ushers_at_once_claim_once(db_path, conn, item, usher, cfg, ids):
    other_usher = create_account(conn, "test-usher-2", "example-password-3", "usher")
    results = []

    def scan(staff_id, public_id):
        own = connect(db_path)
        try:
            _claim(own, staff_id, cfg, public_id=public_id)
            results.append("saved")
        except BoothRefused as refused:
            results.append(refused.code)
        finally:
            own.close()

    threads = [
        threading.Thread(target=scan, args=args)
        for args in ((usher, "testpid01"), (other_usher, "testpid02"))
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ITEM_CLAIMED", "saved"]
    total = conn.execute("SELECT coalesce(sum(amount), 0) FROM point_ledger").fetchone()
    assert total[0] == cfg["points"]["hidden_item"]


def test_eng_113_preview_adds_fake_item_numbers_once(conn, admin):
    booths.add_item(conn, str(booths.PREVIEW_ITEM_NUMBERS[0]), admin)
    added = booths.seed_preview(conn)
    assert added == list(booths.PREVIEW_ITEM_NUMBERS[1:])  # only what is missing
    assert [i.item_number for i in booths.list_items(conn)] == list(
        booths.PREVIEW_ITEM_NUMBERS
    )
    assert booths.seed_preview(conn) == []  # a restart adds nothing twice
