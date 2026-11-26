# backend/services/vendor_service.py
"""
Vendor and Menu Catalog Service for CampusBite.
Backs vendor storefront queries with the SQLite Vendor and MenuItem tables.

SRS Traceability:
  FR-004 (Multi-Vendor Catalogs): Strathmore Cafeteria, Pate, Spring Olive, Upesi
  FR-005 (Dietary Filtering): Tagging vegetarian, vegan, lactose-free
  FR-007 (Automatic Out-of-Stock Suppression)
"""

from typing import Optional
from backend.database import get_db


def get_all_vendors() -> list[dict]:
    """FR-004: Return all open vendors from the database."""
    with get_db() as db:
        rows = db.execute(
            """
            SELECT v.vendor_id as id, v.name, v.description, v.is_open,
                   z.name as zone_name
              FROM Vendor v
         LEFT JOIN Zone z ON v.zone_id = z.zone_id
             WHERE v.is_open = 1
             ORDER BY v.vendor_id
            """
        ).fetchall()

    return [
        {
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "is_open": bool(r["is_open"]),
            "zone_name": r["zone_name"],
        }
        for r in rows
    ]


def get_vendor_by_id(vendor_id: int) -> Optional[dict]:
    """Return single vendor details."""
    with get_db() as db:
        row = db.execute(
            "SELECT vendor_id as id, name, description, is_open FROM Vendor WHERE vendor_id = ?",
            (vendor_id,),
        ).fetchone()

    if not row:
        return None

    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "is_open": bool(row["is_open"]),
    }


def get_vendor_menu(vendor_id: int, dietary: Optional[str] = None) -> list[dict]:
    """
    FR-004 / FR-005: Return menu items for a specific vendor.
    Allows optional dietary filtering (e.g. vegan, vegetarian).
    """
    query = """
        SELECT item_id as id, vendor_id, name, description, price, category, is_available
          FROM MenuItem
         WHERE vendor_id = ?
    """
    params = [vendor_id]

    if dietary:
        query += " AND LOWER(category) = ?"
        params.append(dietary.strip().lower())

    with get_db() as db:
        rows = db.execute(query, params).fetchall()

    return [
        {
            "id": r["id"],
            "vendor_id": r["vendor_id"],
            "name": r["name"],
            "description": r["description"],
            "price": r["price"],
            "category": r["category"],
            "is_available": bool(r["is_available"]),
        }
        for r in rows
    ]
