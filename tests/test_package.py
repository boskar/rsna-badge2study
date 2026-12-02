"""Basic package and database tests."""

from rsna_badge2study import __version__
from rsna_badge2study.database import initialize_database


def test_package_has_version() -> None:
    assert __version__ == "0.1.0"


def test_database_initialization_creates_worklist_table(tmp_path) -> None:
    import sqlite3

    database_path = tmp_path / "test.sqlite3"
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='worklist_items'"
        ).fetchone()

    assert row is not None
