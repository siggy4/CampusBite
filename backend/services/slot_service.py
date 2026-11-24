# backend/services/slot_service.py
"""
Pickup Slot Management Service for CampusBite.
Backs slot capacity checks and reservations with the SQLite PickupSlot table.

SRS Traceability:
  FR-010 (Capacity-Controlled Pickup Slots)
  TC-SLOT-01 (Capacity breach handling)
"""

from typing import Optional
from backend.database import atomic_transaction, get_db


def get_slots_for_vendor(vendor_id: int) -> list[dict]:
    """Return upcoming slots for a vendor."""
    with get_db() as db:
        rows = db.execute(
            """
            SELECT slot_id, vendor_id, slot_time, capacity, booked_count
              FROM PickupSlot
             WHERE vendor_id = ?
             ORDER BY slot_time
            """,
            (vendor_id,),
        ).fetchall()

    return [
        {
            "slot_id": r["slot_id"],
            "vendor_id": r["vendor_id"],
            "slot_time": r["slot_time"],
            "capacity": r["capacity"],
            "booked_count": r["booked_count"],
            "is_full": r["booked_count"] >= r["capacity"],
        }
        for r in rows
    ]


def create_slot(vendor_id: int, slot_time: str, capacity: int = 10) -> dict:
    """Create a new pickup slot."""
    with get_db() as db:
        cur = db.execute(
            """
            INSERT INTO PickupSlot (vendor_id, slot_time, capacity, booked_count)
            VALUES (?, ?, ?, 0)
            """,
            (vendor_id, slot_time, capacity),
        )
        slot_id = cur.lastrowid

    return {
        "slot_id": slot_id,
        "vendor_id": vendor_id,
        "slot_time": slot_time,
        "capacity": capacity,
        "booked_count": 0,
    }


def allocate_slot(user_id: int, slot_id: int, amount: int = 0) -> dict:
    """
    FR-010: Atomically allocate a pickup slot, incrementing booked_count.
    Raises ValueError if the slot does not exist or is fully booked.
    """
    with atomic_transaction() as db:
        slot = db.execute(
            "SELECT slot_id, capacity, booked_count FROM PickupSlot WHERE slot_id = ?",
            (slot_id,),
        ).fetchone()

        if not slot:
            raise ValueError(f"Slot {slot_id} does not exist")

        if slot["booked_count"] >= slot["capacity"]:
            raise ValueError(f"Slot {slot_id} is fully booked (capacity {slot['capacity']})")

        db.execute(
            "UPDATE PickupSlot SET booked_count = booked_count + 1 WHERE slot_id = ?",
            (slot_id,),
        )

    return {
        "user_id": user_id,
        "slot_id": slot_id,
        "status": "allocated",
        "booked_count": slot["booked_count"] + 1,
        "capacity": slot["capacity"],
    }
