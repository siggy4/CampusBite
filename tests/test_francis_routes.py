# tests/test_francis_routes.py
"""
Integration test suite for Francis's routes:
- /api/v1/vendors (Vendor listing and menu)
- /api/v1/slots (Pickup slot listing, creation, allocation)
- /api/v1/auth/register & /api/v1/auth/login (Registration and token issuance)
- /api/v1/ledger (Ledger transaction logging)
"""

import json
import pytest
from backend.app import create_app
from backend.config import Config
from scripts.seed_db import seed_database


@pytest.fixture(scope="module")
def client():
    seed_database(Config.DATABASE)
    app = create_app(Config)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_list_vendors(client):
    """GET /api/v1/vendors returns all open campus vendors from SQLite."""
    res = client.get("/api/v1/vendors")
    assert res.status_code == 200
    vendors = res.get_json()
    assert len(vendors) >= 4
    names = [v["name"] for v in vendors]
    assert "Pate" in names
    assert "Strathmore Cafeteria" in names
    assert "Spring Olive" in names
    assert "Upesi" in names


def test_get_vendor_menu(client):
    """GET /api/v1/vendors/<id>/menu returns menu items from SQLite."""
    res = client.get("/api/v1/vendors/1/menu")
    assert res.status_code == 200
    items = res.get_json()
    assert len(items) > 0
    item_names = [it["name"] for it in items]
    assert "Chapati Wrap" in item_names


def test_register_and_login_user(client):
    """POST /api/v1/auth/register creates user in SQLite and POST /login returns token."""
    from backend.database import get_db

    new_email = "new.student@strathmore.edu"

    def _cleanup_test_user():
        with get_db() as db:
            row = db.execute(
                "SELECT user_id FROM User WHERE LOWER(email) = ?", (new_email,)
            ).fetchone()
            if row:
                db.execute("DELETE FROM Wallet WHERE user_id = ?", (row["user_id"],))
                db.execute("DELETE FROM User WHERE user_id = ?", (row["user_id"],))

    _cleanup_test_user()
    try:
        reg_res = client.post(
            "/api/v1/auth/register",
            data=json.dumps({"email": new_email, "password": "securepassword123", "full_name": "New Student"}),
            content_type="application/json",
        )
        assert reg_res.status_code == 201
        reg_data = reg_res.get_json()
        assert reg_data["email"] == new_email

        login_res = client.post(
            "/api/v1/auth/login",
            data=json.dumps({"email": new_email, "password": "securepassword123"}),
            content_type="application/json",
        )
        assert login_res.status_code == 200
        login_data = login_res.get_json()
        assert "access_token" in login_data
        assert login_data["email"] == new_email
    finally:
        _cleanup_test_user()


def test_slots_list_and_allocate(client):
    """GET /api/v1/slots and POST /api/v1/slots/allocate."""
    list_res = client.get("/api/v1/slots?vendor_id=1")
    assert list_res.status_code == 200
    slots = list_res.get_json()
    assert len(slots) > 0

    # Allocate an open slot
    open_slot = next(s for s in slots if not s["is_full"])
    alloc_res = client.post(
        "/api/v1/slots/allocate",
        data=json.dumps({"user_id": 1, "slot_id": open_slot["slot_id"], "amount": 0}),
        content_type="application/json",
    )
    assert alloc_res.status_code == 201
    assert alloc_res.get_json()["status"] == "allocated"


def test_add_ledger_entry(client):
    """POST /api/v1/ledger inserts transaction and updates wallet."""
    res = client.post(
        "/api/v1/ledger",
        data=json.dumps({"user_id": 1, "amount": 100}),
        content_type="application/json",
    )
    assert res.status_code == 201
    data = res.get_json()
    assert data["amount"] == 100
    assert data["entry_type"] == "TOPUP"
