import hashlib
import sqlite3

import pytest

from research_state import db, issued


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "state.sqlite")
    issued.init_schema(c)
    return c


FRAG = {
    "text": "The constant k defaults to 60.",
    "char_start": 100,
    "char_end": 130,
    "prefix": "before ",
    "suffix": " after",
    "paragraph_index": 3,
    "score": 4.2,
}


def test_record_returns_a_stable_id(conn):
    first = issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    second = issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    assert first["fragment_id"] == second["fragment_id"]
    assert len(first["fragment_id"]) == 16


def test_id_changes_with_url_offset_or_fetch_time(conn):
    base = issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    other_url = issued.record(conn, url="https://e.com/b", fetched_at=1753500000, fragment=FRAG)
    later = issued.record(conn, url="https://e.com/a", fetched_at=1753600000, fragment=FRAG)
    moved = issued.record(
        conn,
        url="https://e.com/a",
        fetched_at=1753500000,
        fragment={**FRAG, "char_start": 200},
    )
    ids = {
        base["fragment_id"],
        other_url["fragment_id"],
        later["fragment_id"],
        moved["fragment_id"],
    }
    assert len(ids) == 4


def test_get_returns_the_stored_snapshot(conn):
    fid = issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)[
        "fragment_id"
    ]
    stored = issued.get(conn, fid)
    assert stored["exact"] == FRAG["text"]
    assert stored["url"] == "https://e.com/a"
    assert stored["prefix"] == "before "
    assert stored["char_start"] == 100


def test_get_returns_none_for_unknown_id(conn):
    assert issued.get(conn, "deadbeefdeadbeef") is None


def test_record_is_idempotent(conn):
    issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    assert conn.execute("SELECT COUNT(*) FROM issued_fragments").fetchone()[0] == 1


def test_record_keeps_the_original_fragment_fields(conn):
    result = issued.record(conn, url="https://e.com/a", fetched_at=1753500000, fragment=FRAG)
    assert result["text"] == FRAG["text"]
    assert result["score"] == FRAG["score"]


def test_collision_refuses_to_reuse_another_windows_id(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, fetched_at = "https://e.com/a", 1753500000
    first = issued.record(conn, url, fetched_at, FRAG)
    fragment_id = first["fragment_id"]
    monkeypatch.setattr(issued, "make_id", lambda *args: fragment_id)

    with pytest.raises(issued.FragmentIdCollision, match="fragment ID collision"):
        issued.record(conn, url, fetched_at, {**FRAG, "text": "The constant k defaults to 42."})

    assert issued.record(conn, url, fetched_at, FRAG)["fragment_id"] == fragment_id
    assert issued.get(conn, fragment_id)["exact"] == FRAG["text"]


def test_reissuing_keeps_legacy_id_readable(conn: sqlite3.Connection) -> None:
    url, fetched_at = "https://e.com/a", 1753500000
    start, end = FRAG["char_start"], FRAG["char_end"]
    legacy_id = hashlib.sha256(f"{url}\x00{start}\x00{fetched_at}".encode()).hexdigest()[:16]
    conn.execute(
        "INSERT INTO issued_fragments"
        " (fragment_id, url, exact, char_start, char_end, fetched_at, issued_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (legacy_id, url, FRAG["text"], start, end, fetched_at, fetched_at),
    )
    conn.commit()
    legacy = issued.get(conn, legacy_id)

    reissued = issued.record(conn, url, fetched_at, FRAG)

    assert legacy is not None
    assert legacy["exact"] == FRAG["text"]
    assert reissued["fragment_id"] != legacy_id
    assert issued.get(conn, legacy_id) == legacy


def test_changed_exact_gets_a_new_id_at_the_same_url_span_and_fetch_time(
    conn: sqlite3.Connection,
) -> None:
    url, fetched_at = "https://e.com/a", 1753500000
    new_exact = "The constant k defaults to 42."
    first = issued.record(conn, url, fetched_at, FRAG)
    second = issued.record(conn, url, fetched_at, {**FRAG, "text": new_exact})

    assert first["fragment_id"] != second["fragment_id"]
    assert issued.get(conn, first["fragment_id"])["exact"] == FRAG["text"]
    assert issued.get(conn, second["fragment_id"])["exact"] == new_exact
