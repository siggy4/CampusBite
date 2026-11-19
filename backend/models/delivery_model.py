# backend/models/delivery_model.py
"""
Data-access layer for Zone and Delivery entities.

Covers FR-012 – FR-016:
  FR-012  Campus drop-off zone validation
  FR-013  Silent Reading Zone (SRZ) rejection
  FR-014  Non-Reading Hub eligibility
  FR-015  Delivery fee lookup by zone
  FR-016  Delivery record creation & status lifecycle

No ORM — raw sqlite3 via backend.database helpers.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from backend.database import get_db


# ---------------------------------------------------------------------------
# Domain dataclasses (plain Python — no Flask coupling)
# ---------------------------------------------------------------------------

@dataclass
class Zone:
    zone_id: int
    name: str
    zone_type: str          # 'reading_hub' | 'non_reading_hub'
    delivery_fee: int       # KES
    latitude: Optional[float]
    longitude: Optional[float]
    description: Optional[str]

    @property
    def is_reading_hub(self) -> bool:
        """True for Silent Reading Zones: STMB Library, cubicles, labs."""
        return self.zone_type == "reading_hub"

    @property
    def is_non_reading_hub(self) -> bool:
        """True for valid drop-off locations: Gazebos, Hostels, Courtyards."""
        return self.zone_type == "non_reading_hub"


@dataclass
class Delivery:
    delivery_id: int
    order_id: int
    rider_id: int
    drop_zone_id: int
    status: str             # 'assigned' | 'picked_up' | 'delivered' | 'failed'
    picked_up_at: Optional[str]
    delivered_at: Optional[str]


# ---------------------------------------------------------------------------
# Zone queries
# ---------------------------------------------------------------------------

def _row_to_zone(row: sqlite3.Row) -> Zone:
    return Zone(
        zone_id=row["zone_id"],
        name=row["name"],
        zone_type=row["zone_type"],
        delivery_fee=row["delivery_fee"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        description=row["description"],
    )


def get_zone_by_id(zone_id: int) -> Optional[Zone]:
    """FR-012: Fetch a single zone record by primary key."""
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)
        ).fetchone()
    return _row_to_zone(row) if row else None


def get_all_zones() -> list[Zone]:
    """Return all zones ordered by type (non_reading_hub first)."""
    with get_db() as db:
        rows = db.execute(
            """
            SELECT * FROM Zone
            ORDER BY
                CASE zone_type WHEN 'non_reading_hub' THEN 0 ELSE 1 END,
                name
            """
        ).fetchall()
    return [_row_to_zone(r) for r in rows]


def get_non_reading_hubs() -> list[Zone]:
    """FR-014: Return only valid drop-off zones."""
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM Zone WHERE zone_type = 'non_reading_hub' ORDER BY name"
        ).fetchall()
    return [_row_to_zone(r) for r in rows]


# ---------------------------------------------------------------------------
# Delivery queries
# ---------------------------------------------------------------------------

def _row_to_delivery(row: sqlite3.Row) -> Delivery:
    return Delivery(
        delivery_id=row["delivery_id"],
        order_id=row["order_id"],
        rider_id=row["rider_id"],
        drop_zone_id=row["drop_zone_id"],
        status=row["status"],
        picked_up_at=row["picked_up_at"],
        delivered_at=row["delivered_at"],
    )


def create_delivery(order_id: int, rider_id: int, drop_zone_id: int) -> Delivery:
    """FR-016: Insert a new Delivery record (status = 'assigned')."""
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO Delivery (order_id, rider_id, drop_zone_id, status)
            VALUES (?, ?, ?, 'assigned')
            """,
            (order_id, rider_id, drop_zone_id),
        )
        delivery_id = cur.lastrowid
        row = db.execute(
            "SELECT * FROM Delivery WHERE delivery_id = ?", (delivery_id,)
        ).fetchone()
    return _row_to_delivery(row)


def get_delivery_by_order(order_id: int) -> Optional[Delivery]:
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM Delivery WHERE order_id = ?", (order_id,)
        ).fetchone()
    return _row_to_delivery(row) if row else None
