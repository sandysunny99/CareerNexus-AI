"""Engine and session factory for the CareerNexus SQLite database."""

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.careernexus.models import CNBase


def default_db_path() -> Path:
    """``CAREERNEXUS_DB_PATH``, else ``<DATA_DIR>/careernexus/careernexus.db``."""
    explicit = os.environ.get("CAREERNEXUS_DB_PATH")
    if explicit:
        return Path(explicit)
    from app.config import settings

    return settings.data_dir / "careernexus" / "careernexus.db"


def _pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


def add_missing_columns(engine: Engine) -> list[str]:
    """Add columns that newer models have and an older database file lacks.

    ``create_all`` makes missing tables but never alters existing ones. Only
    additive changes are handled; a scalar Python default becomes the column
    default so existing rows get it. Returns the "table.column" names added.
    """
    added: list[str] = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in CNBase.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" '
                ddl += col.type.compile(dialect=engine.dialect)
                default = col.default.arg if col.default is not None else None
                if isinstance(default, (str, int, float)) and not callable(default):
                    literal = (
                        default.replace("'", "''")
                        if isinstance(default, str)
                        else default
                    )
                    ddl += (
                        f" DEFAULT '{literal}'"
                        if isinstance(default, str)
                        else f" DEFAULT {literal}"
                    )
                conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
    return added


class Store:
    """Owns one engine; ``session()`` yields a transaction that commits on exit."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.engine: Engine = create_engine(
            f"sqlite:///{path}", future=True, connect_args={"timeout": 10}
        )
        event.listen(self.engine, "connect", _pragmas)
        CNBase.metadata.create_all(self.engine)
        add_missing_columns(self.engine)
        self._factory = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self._factory() as s:
            try:
                yield s
                s.commit()
            except BaseException:
                s.rollback()
                raise

    def close(self) -> None:
        self.engine.dispose()


_store: Store | None = None
_lock = threading.Lock()


def get_store() -> Store:
    """Process-wide store, created on first use (no work at import time)."""
    global _store
    with _lock:
        if _store is None:
            _store = Store(default_db_path())
        return _store


def set_store(store: Store | None) -> None:
    """Swap the process-wide store (tests)."""
    global _store
    with _lock:
        if _store is not None and _store is not store:
            _store.close()
        _store = store
