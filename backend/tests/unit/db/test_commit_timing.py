"""Records (prints; does not assert) the median commit time with synchronous=FULL (ARCHITECTURE 5.2).

P6 runs the same measurement on the home server's HDD and records it in the ledger [PERF-DISK-001/003].
Run with `pytest -s tests/unit/db/test_commit_timing.py` to see the number.
"""

import statistics
import time
from pathlib import Path

from oneshelf.db.connection import connect, transaction
from oneshelf.db.migrate import migrate


def test_record_median_single_row_commit_time(tmp_path: Path) -> None:
    db = tmp_path / "t.db"
    migrate(db, tmp_path / "snap")
    conn = connect(db)
    samples = []
    for i in range(50):
        t0 = time.perf_counter()
        with transaction(conn):
            conn.execute(
                "INSERT INTO app_meta(key,value) VALUES (?,?)",
                (f"k{i}", "v"),
            )
        samples.append((time.perf_counter() - t0) * 1000)
    print(
        f"\n[commit-timing] median of 50 single-row commits, synchronous=FULL: {statistics.median(samples):.2f} ms"
    )
    conn.close()
    assert len(samples) == 50
