"""Copy an earlier Daymark SQLite database without changing the old folder."""

import sqlite3
from contextlib import closing
from pathlib import Path


def copy_previous(source, destination):
    source = Path(source).expanduser().resolve()
    if source.is_dir():
        source = source / "db.sqlite3"
    destination = Path(destination)
    if not source.is_file():
        raise ValueError("Cannot find db.sqlite3. Select your previous Daymark folder.")
    if destination.exists():
        raise ValueError(
            "This folder already has a database. Extract a new copy to a different folder before importing."
        )
    required = {
        "desk_user",
        "desk_task",
        "desk_leave",
        "desk_taskevent",
        "desk_holiday",
        "django_migrations",
    }
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
        tables = {
            row[0]
            for row in original.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if not required.issubset(tables):
            raise ValueError(
                "The supplied database does not contain the Daymark tables."
            )
        if original.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("The original database failed its integrity check.")
        # Exclusive creation also prevents a second launcher from overwriting a database.
        destination.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(destination)) as copy:
                original.backup(copy)
                if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("The backup failed its integrity check.")
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
