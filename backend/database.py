# backend/database.py
"""
Database connection helpers for CampusBite.

Design decisions:
- Raw sqlite3 — no ORM overhead, keeps runtime fully synchronous.
- PRAGMA foreign_keys = ON enforced on every connection.
- get_db() yields a connection; commit/rollback handled by context manager.
- atomic_transaction() issues BEGIN IMMEDIATE to serialise concurrent writes
  (slot bookings, escrow holds) without deadlocks.
"""

import sqlite3
import contextlib
from typing import Generator

from backend.config import Config

_DB_PATH: str = Config.DATABASE


def _connect() -> sqlite3.Connection:
    """Return a new sqlite3 connection with row-dict factory and FK enforcement."""
    conn = sqlite3.connect(_DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")   # better concurrent read perf
    return conn


@contextlib.contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager: yields a connection, auto-commits on success,
    rolls back on any exception.

    Usage:
        with get_db() as db:
            db.execute("SELECT ...")
    """
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextlib.contextmanager
def atomic_transaction() -> Generator[sqlite3.Connection, None, None]:
    """
    Serialised write transaction using BEGIN IMMEDIATE TRANSACTION.

    Prevents race conditions for:
    - Slot capacity checks + booking  (prevents double-booking)
    - Escrow hold creation            (prevents balance overspend)
    - Handover code verify + release  (prevents double-release)

    Usage:
        with atomic_transaction() as db:
            row = db.execute("SELECT booked_count, capacity FROM PickupSlot ...").fetchone()
            if row["booked_count"] >= row["capacity"]:
                raise SlotFullError()
            db.execute("UPDATE PickupSlot SET booked_count = booked_count + 1 ...")
    """
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE TRANSACTION;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
