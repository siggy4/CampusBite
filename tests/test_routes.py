# tests/test_routes.py
"""
Integration test suite for CampusBite Flask API routes.

SRS Traceability:
  - TC-ZONE-01: Silent Reading Zone rejection -> HTTP 422 Unprocessable Entity
  - TC-ZONE-02: Non-Reading Hub eligibility -> KES 50 / KES 100+ fees
  - TC-SLOT-01: Full pickup slot -> HTTP 409 Conflict
  - TC-FIN-01:  Atomic Escrow hold at checkout
  - TC-DELV-01: 4-digit handover code check (HTTP 403 on mismatch, release on match)
  - FR-024:     4-second client status poll endpoint (/orders/<id>/status)
"""

import json
import pytest
from backend.app import create_app
from backend.config import Config
from backend.models.ledger_model import get_wallet_by_user, verify_ledger_invariant
from scripts.seed_db import seed_database


@pytest.fixture(scope="module")
def client():
    """Configures the Flask test client against the seeded database."""
    # Ensure DB is seeded
    seed_database(Config.DATABASE)

    app = create_app(Config)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


class TestZonesRoutes:
    def test_get_all_zones(self, client):
        """GET /api/v1/zones returns list of 19 campus zones."""
        res = client.get("/api/v1/zones")
        assert res.status_code == 200
        data = res.get_json()
        assert len(data) >= 19
        names = [z["name"] for z in data]
        assert "STMB Library" in names
        assert "Gazebo Phase 1" in names
        assert "Madaraka Hostel A" in names

    def test_get_valid_drop_zones(self, client):
        """GET /api/v1/zones/valid returns only Non-Reading Hubs."""
        res = client.get("/api/v1/zones/valid")
        assert res.status_code == 200
        data = res.get_json()
        names = [z["name"] for z in data]
        # Should include non-reading hubs
        assert "Gazebo Phase 1" in names
        assert "STC Courtyard" in names
        assert "Madaraka Hostel A" in names
        # Must strictly EXCLUDE Silent Reading Zones
        assert "STMB Library" not in names
        assert "Usual Library" not in names
        assert "Computer Lab" not in names


class TestOrderFlowAndInvariants:
    def test_quiet_zone_order_blocked_422(self, client):
        """
        TC-ZONE-01 / FR-013: Ordering food to STMB Library (drop_zone_id=1)
        must return HTTP 422 Unprocessable Entity.
        """
        order_payload = {
            "vendor_id": 1,
            "slot_id": 1,
            "drop_zone_id": 1,  # STMB Library (Silent Reading Zone)
            "items": [{"item_id": 1, "quantity": 1}],
        }
        res = client.post(
            "/api/v1/orders",
            data=json.dumps(order_payload),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert res.status_code == 422
        data = res.get_json()
        assert "error" in data
        assert "Silent Reading Zone" in data["error"]

    def test_full_slot_blocked_409(self, client):
        """
        TC-SLOT-01 / FR-010: Ordering with a full slot (booked_count == capacity)
        must return HTTP 409 Conflict.
        """
        # Find full slot id from DB
        from backend.database import get_db
        with get_db() as db:
            full_slot = db.execute(
                "SELECT slot_id FROM PickupSlot WHERE vendor_id = 1 AND capacity = 10 AND booked_count = 10 LIMIT 1"
            ).fetchone()

        assert full_slot is not None, "Full slot should be seeded in DB"
        slot_id = full_slot["slot_id"]

        order_payload = {
            "vendor_id": 1,
            "slot_id": slot_id,
            "drop_zone_id": 6,  # Gazebo Phase 1 (Valid NRH)
            "items": [{"item_id": 1, "quantity": 1}],
        }
        res = client.post(
            "/api/v1/orders",
            data=json.dumps(order_payload),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert res.status_code == 409
        data = res.get_json()
        assert "error" in data
        assert "fully booked" in data["error"].lower()

    def test_successful_order_placement_and_escrow(self, client):
        """
        FR-017 / TC-FIN-01: Placing a valid order debits wallet, creates EscrowHold,
        and generates a 4-digit handover code.
        """
        # Check initial balance of student 1
        initial_wallet = get_wallet_by_user(1)
        initial_balance = initial_wallet.cached_balance

        # Find open slot
        from backend.database import get_db
        with get_db() as db:
            open_slot = db.execute(
                "SELECT slot_id FROM PickupSlot WHERE vendor_id = 1 AND booked_count < capacity LIMIT 1"
            ).fetchone()
        slot_id = open_slot["slot_id"]

        order_payload = {
            "vendor_id": 1,
            "slot_id": slot_id,
            "drop_zone_id": 6,  # Gazebo Phase 1 (Internal NRH, fee = KES 50)
            "items": [
                {"item_id": 1, "quantity": 1},  # Chapati Wrap (KES 120)
            ],
        }
        res = client.post(
            "/api/v1/orders",
            data=json.dumps(order_payload),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert res.status_code == 201
        data = res.get_json()

        assert "order_id" in data
        assert data["status"] == "confirmed"
        assert len(data["handover_code"]) == 4
        assert data["handover_code"].isdigit()
        assert data["subtotal_kes"] == 120
        assert data["delivery_fee_kes"] == 50
        assert data["total_amount_kes"] == 170

        order_id = data["order_id"]
        handover_code = data["handover_code"]

        # Verify wallet balance was deducted by exactly total_amount
        updated_wallet = get_wallet_by_user(1)
        assert updated_wallet.cached_balance == initial_balance - 170
        assert verify_ledger_invariant(updated_wallet.wallet_id) is True

        # Test Status Polling (FR-024)
        poll_res = client.get(f"/api/v1/orders/{order_id}/status")
        assert poll_res.status_code == 200
        poll_data = poll_res.get_json()
        assert poll_data["order_id"] == order_id
        assert poll_data["status"] == "confirmed"

        # -------------------------------------------------------------------
        # Priority 3: Test Handover Verification (TC-DELV-01 / FR-023)
        # -------------------------------------------------------------------
        # 1. Invalid handover code -> HTTP 403 Forbidden
        wrong_code_res = client.post(
            f"/api/v1/orders/{order_id}/handover",
            data=json.dumps({"handover_code": "0000" if handover_code != "0000" else "9999"}),
            content_type="application/json",
        )
        assert wrong_code_res.status_code == 403
        assert "Invalid handover code" in wrong_code_res.get_json()["error"]

        # 2. Correct handover code -> HTTP 200 OK + Escrow released to vendor!
        correct_code_res = client.post(
            f"/api/v1/orders/{order_id}/handover",
            data=json.dumps({"handover_code": handover_code}),
            content_type="application/json",
        )
        assert correct_code_res.status_code == 200
        assert correct_code_res.get_json()["status"] == "delivered"

        # Verify order status in DB is 'delivered'
        with get_db() as db:
            order_row = db.execute("SELECT status FROM OrderRecord WHERE order_id = ?", (order_id,)).fetchone()
            assert order_row["status"] == "delivered"

            escrow_row = db.execute("SELECT status FROM EscrowHold WHERE order_id = ?", (order_id,)).fetchone()
            assert escrow_row["status"] == "released"

            # Vendor owner (user_id=3) should have received credit in their wallet
            vendor_wallet = db.execute("SELECT wallet_id, cached_balance FROM Wallet WHERE user_id = 3").fetchone()
            assert vendor_wallet["cached_balance"] >= 170
            assert verify_ledger_invariant(vendor_wallet["wallet_id"]) is True


class TestWalletRoutes:
    def test_get_balance(self, client):
        """GET /api/v1/wallet/balance returns current balance and invariant verification."""
        res = client.get("/api/v1/wallet/balance", headers={"X-User-Id": "1"})
        assert res.status_code == 200
        data = res.get_json()
        assert "cached_balance" in data
        assert data["ledger_invariant_verified"] is True

    def test_topup_wallet(self, client):
        """POST /api/v1/wallet/topup credits funds atomically."""
        initial_res = client.get("/api/v1/wallet/balance", headers={"X-User-Id": "1"})
        initial_balance = initial_res.get_json()["cached_balance"]

        topup_res = client.post(
            "/api/v1/wallet/topup",
            data=json.dumps({"amount": 300}),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert topup_res.status_code == 200
        data = topup_res.get_json()
        assert data["new_balance"] == initial_balance + 300

        # Verify invariant still holds
        bal_res = client.get("/api/v1/wallet/balance", headers={"X-User-Id": "1"})
        assert bal_res.get_json()["ledger_invariant_verified"] is True
