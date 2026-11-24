#!/usr/bin/env python3
# scripts/seed_db.py
"""
Seeds the CampusBite database with realistic Strathmore University campus data:
- SRS §1.2 & §3.5: Quiet Zones (SRZ: libraries, labs) and Non-Reading Hubs (NRH: gazebos, hostels)
- SRS §3.1 Module 2: Multi-vendor catalog (Pate, Strathmore Cafeteria, Spring Olive, Upesi)
- Users: Students, Riders, Vendor Admins, System Admin
- Initial Wallets and Ledger TOPUP entries
- Pickup slots (including one full slot for testing HTTP 409 Conflict)

Idempotent: safe to run repeatedly without duplicate key errors.
Usage:
    python scripts/seed_db.py
"""

import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import Config
from scripts.init_db import init_database


ZONES = [
    # Silent Reading Zones (reading_hub) — delivery strictly blocked (HTTP 422)
    ("STMB Library", "reading_hub", 0, -1.3098, 36.8126, "Sir Thomas More Building Library"),
    ("Usual Library", "reading_hub", 0, -1.3101, 36.8128, "Main Campus Library quiet area"),
    ("Law Library", "reading_hub", 0, -1.3095, 36.8120, "Law School Library reading halls"),
    ("Study Cubicles", "reading_hub", 0, -1.3099, 36.8123, "Student Center academic study cubicles"),
    ("Computer Lab", "reading_hub", 0, -1.3104, 36.8130, "Faculty of IT computer laboratories"),

    # Non-Reading Hubs (non_reading_hub) - Internal Campus (KES 50)
    ("Gazebo Phase 1", "non_reading_hub", 50, -1.3092, 36.8135, "Phase 1 outdoor social gazebo"),
    ("Gazebo Phase 2", "non_reading_hub", 50, -1.3088, 36.8140, "Phase 2 outdoor social gazebo"),
    ("Sports Complex", "non_reading_hub", 50, -1.3082, 36.8145, "Sports complex pavilion seating"),
    ("STC Courtyard", "non_reading_hub", 50, -1.3102, 36.8125, "Student Center open-air courtyard"),
    ("Swimming Pool Area", "non_reading_hub", 50, -1.3085, 36.8142, "Campus swimming pool bleachers"),
    ("Smoking Zone Phase 1", "non_reading_hub", 50, -1.3091, 36.8138, "Phase 1 designated smoking area"),
    ("Smoking Zone Phase 2", "non_reading_hub", 50, -1.3089, 36.8143, "Phase 2 designated smoking area"),

    # Non-Reading Hubs (non_reading_hub) - External Hostels (KES 100 - 120)
    ("Madaraka Hostel A", "non_reading_hub", 100, -1.3115, 36.8150, "Madaraka student hostel block A entrance"),
    ("Madaraka Hostel B", "non_reading_hub", 100, -1.3118, 36.8153, "Madaraka student hostel block B entrance"),
    ("Madaraka Hostel C", "non_reading_hub", 100, -1.3121, 36.8156, "Madaraka student hostel block C entrance"),
    ("Madaraka Hostel D", "non_reading_hub", 100, -1.3124, 36.8160, "Madaraka student hostel block D entrance"),
    ("Qwetu Residences", "non_reading_hub", 110, -1.3130, 36.8170, "Qwetu student residence front gate"),
    ("Kavoka Residences", "non_reading_hub", 110, -1.3135, 36.8175, "Kavoka hostels drop-off hub"),
    ("Parallel Four", "non_reading_hub", 120, -1.3140, 36.8180, "Parallel Four residential block"),
]

USERS = [
    # (user_id, full_name, email, phone, role)
    (1, "Chanteez Mwangi", "chanteez@strathmore.edu", "+254701000001", "student"),
    (2, "Demo Student", "student@strathmore.edu", "+254701000002", "student"),
    (3, "Pate Admin", "pate@strathmore.edu", "+254701000010", "vendor_admin"),
    (4, "Cafeteria Admin", "cafeteria@strathmore.edu", "+254701000011", "vendor_admin"),
    (5, "Spring Olive Admin", "springolive@strathmore.edu", "+254701000012", "vendor_admin"),
    (6, "Upesi Admin", "upesi@strathmore.edu", "+254701000013", "vendor_admin"),
    (7, "James Rider", "rider1@strathmore.edu", "+254701000020", "rider"),
    (8, "Aisha Rider", "rider2@strathmore.edu", "+254701000021", "rider"),
    (9, "Platform Admin", "admin@strathmore.edu", "+254701000099", "admin"),
]

WALLETS = [
    (1, 1500),  # Chanteez Mwangi: KES 1500 ready for demo ordering
    (2, 50),    # Demo Student: KES 50 (test insufficient funds)
    (3, 0),     # Pate Admin
    (4, 0),     # Cafeteria Admin
    (5, 0),     # Spring Olive Admin
    (6, 0),     # Upesi Admin
    (7, 0),     # James Rider
    (8, 0),     # Aisha Rider
    (9, 0),     # Platform Admin
]

VENDORS = [
    (1, 3, "STC Courtyard", "Pate", "Delicious swahili and coastal dishes"),
    (2, 4, "STC Courtyard", "Strathmore Cafeteria", "Standard university dining & quick bites"),
    (3, 5, "STC Courtyard", "Spring Olive", "Fresh salads, grills, and juices"),
    (4, 6, "STC Courtyard", "Upesi", "Plant-based, vegan and dietary inclusive meals"),
    (5, 4, "STC Courtyard", "Kilimanjaro", "Nyama choma, grills and Kenyan classics"),
]

MENU_ITEMS = [
    # Pate (vendor_id=1)
    (1, "Chapati Wrap", 120, "Wraps", 1),
    (1, "Ugali & Sukuma Wiki", 80, "Mains", 1),
    (1, "Mandazi (3 pcs)", 50, "Snacks", 1),
    (1, "Chai", 30, "Drinks", 1),
    (1, "Chicken Biryani", 320, "Mains", 1),

    # Strathmore Cafeteria (vendor_id=2)
    (2, "Rice & Chicken Stew", 150, "Mains", 1),
    (2, "Beef Burger", 200, "Burgers", 1),
    (2, "Vegetable Samosa (2)", 60, "Snacks", 1),
    (2, "Fresh Juice", 70, "Drinks", 1),

    # Spring Olive (vendor_id=3)
    (3, "Greek Salad", 180, "Salads", 1),
    (3, "Grilled Tilapia", 250, "Mains", 1),
    (3, "Tropical Smoothie", 120, "Drinks", 1),

    # Upesi (vendor_id=4)
    (4, "Vegan Lentil Bowl", 140, "Vegan", 1),
    (4, "Vegetarian Pasta", 160, "Vegetarian", 1),
    (4, "Fruit Medley", 100, "Snacks", 1),

    # Kilimanjaro (vendor_id=5)
    (5, "Nyama Choma (250g)", 550, "Grills", 1),
    (5, "Grilled Chicken (half)", 480, "Grills", 1),
    (5, "Beef Stew & Rice", 300, "Mains", 1),
]


def seed_database(db_path: str = Config.DATABASE) -> None:
    init_database(db_path)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        # 1. Seed Zones
        for name, ztype, fee, lat, lng, desc in ZONES:
            conn.execute(
                """
                INSERT INTO Zone (name, zone_type, delivery_fee, latitude, longitude, description)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    zone_type=excluded.zone_type,
                    delivery_fee=excluded.delivery_fee,
                    latitude=excluded.latitude,
                    longitude=excluded.longitude,
                    description=excluded.description
                """,
                (name, ztype, fee, lat, lng, desc),
            )

        # 2. Seed Users
        for uid, name, email, phone, role in USERS:
            conn.execute(
                """
                INSERT INTO User (user_id, full_name, email, phone, password_hash, role)
                VALUES (?, ?, ?, ?, 'mock_hash_for_prototype', ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    full_name=excluded.full_name,
                    email=excluded.email,
                    phone=excluded.phone,
                    role=excluded.role
                """,
                (uid, name, email, phone, role),
            )

        # 3. Seed Wallets & TOPUP entries to ensure invariant:
        # cached_balance == SUM(LedgerEntry.amount)
        for uid, target_balance in WALLETS:
            row = conn.execute("SELECT wallet_id, cached_balance FROM Wallet WHERE user_id = ?", (uid,)).fetchone()
            if not row:
                cur = conn.execute(
                    "INSERT INTO Wallet (user_id, cached_balance) VALUES (?, 0)",
                    (uid,),
                )
                wallet_id = cur.lastrowid
            else:
                wallet_id, _ = row

            # Verify existing sum of ledger
            ledger_sum = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM LedgerEntry WHERE wallet_id = ?",
                (wallet_id,),
            ).fetchone()[0]

            diff = target_balance - ledger_sum
            if diff > 0:
                conn.execute(
                    """
                    INSERT INTO LedgerEntry (wallet_id, entry_type, amount, description)
                    VALUES (?, 'TOPUP', ?, 'Initial demo balance top-up')
                    """,
                    (wallet_id, diff),
                )
                conn.execute(
                    "UPDATE Wallet SET cached_balance = cached_balance + ? WHERE wallet_id = ?",
                    (diff, wallet_id),
                )

        # 4. Seed Vendors
        zone_map = {
            r[0]: r[1]
            for r in conn.execute("SELECT name, zone_id FROM Zone").fetchall()
        }

        for vid, owner_id, zname, vname, vdesc in VENDORS:
            zid = zone_map.get(zname, 9)
            conn.execute(
                """
                INSERT INTO Vendor (vendor_id, owner_id, zone_id, name, description, is_open)
                VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(vendor_id) DO UPDATE SET
                    owner_id=excluded.owner_id,
                    zone_id=excluded.zone_id,
                    name=excluded.name,
                    description=excluded.description,
                    is_open=1
                """,
                (vid, owner_id, zid, vname, vdesc),
            )

        # 5. Seed Menu Items
        for vid, iname, price, category, avail in MENU_ITEMS:
            row = conn.execute(
                "SELECT item_id FROM MenuItem WHERE vendor_id = ? AND name = ?",
                (vid, iname),
            ).fetchone()
            if not row:
                conn.execute(
                    """
                    INSERT INTO MenuItem (vendor_id, name, description, price, category, is_available)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (vid, iname, f"{iname} prepared fresh daily", price, category, avail),
                )

        # 6. Seed Pickup Slots for Vendor 1 (Pate) including open and full slots
        # Check if full slot exists
        full_slot = conn.execute(
            "SELECT slot_id FROM PickupSlot WHERE vendor_id = 1 AND capacity = 10 AND booked_count = 10"
        ).fetchone()

        if not full_slot:
            # Insert a designated full slot for HTTP 409 testing
            conn.execute(
                """
                INSERT INTO PickupSlot (vendor_id, slot_time, capacity, booked_count)
                VALUES (1, '2026-11-24T12:40:00Z', 10, 10)
                """
            )

        # Also ensure standard open slot exists for all vendors 1..5
        for vid, _, _, _, _ in VENDORS:
            open_slot = conn.execute(
                "SELECT slot_id FROM PickupSlot WHERE vendor_id = ? AND booked_count < capacity LIMIT 1",
                (vid,),
            ).fetchone()
            if not open_slot:
                for t in ("2026-11-24T12:50:00Z", "2026-11-24T13:00:00Z", "2026-11-24T13:10:00Z"):
                    conn.execute(
                        """
                        INSERT INTO PickupSlot (vendor_id, slot_time, capacity, booked_count)
                        VALUES (?, ?, 10, 0)
                        """,
                        (vid, t),
                    )

        conn.commit()
        print(f"[seed_db] ✅ Successfully seeded database at: {db_path}")
        print(f"          - 19 Campus Zones (5 SRZ Quiet Zones, 14 Non-Reading Hubs)")
        print(f"          - 9 Users (Chanteez Mwangi user_id=1, Demo Student, Riders, Admins)")
        print(f"          - 4 Vendors (Pate, Strathmore Cafeteria, Spring Olive, Upesi)")
        print(f"          - Menu items and Pickup Slots (including 1 full slot with capacity 10/10)")

    except Exception as exc:
        conn.rollback()
        print(f"[seed_db] ❌ Error seeding database: {exc}", file=sys.stderr)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    seed_database()
