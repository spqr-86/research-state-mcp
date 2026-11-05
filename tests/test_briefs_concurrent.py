"""Concurrent clients must not overwrite briefs sharing topic and date."""

# ANCHOR: force two independent SQLite clients to select the same filename;
# both saves must keep their own markdown and indexed brief.

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research_state import briefs, db, issued


def test_concurrent_saves_reserve_distinct_paths(tmp_path, monkeypatch):
    database = tmp_path / 'state.sqlite'
    conn = db.connect(database)
    briefs.init_schema(conn)
    issued.init_schema(conn)
    conn.close()
    original = briefs._unique_path
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    selections = 0

    def choose(*args):
        nonlocal selections
        path = original(*args)
        with lock:
            selections += 1
            first_pair = selections <= 2
        if first_pair:
            barrier.wait(timeout=5)
        return path

    monkeypatch.setattr(briefs, '_unique_path', choose)

    def save(label):
        connection = db.connect(database)
        try:
            return briefs.save(connection, job_id=label, topic='same topic', summary=label,
                claims=[], gaps=[], brief_dir=tmp_path / 'briefs', today='2026-11-05')
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(save, ['jobA', 'jobB']))
    assert results[0]['path'] != results[1]['path']
    assert 'jobA' in Path(results[0]['path']).read_text()
    assert 'jobB' in Path(results[1]['path']).read_text()
    connection = db.connect(database)
    try:
        assert connection.execute('SELECT count(*) FROM briefs').fetchone()[0] == 2
    finally:
        connection.close()
