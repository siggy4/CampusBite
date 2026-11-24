# tests/test_rbac_and_map.py
"""
Verification suite for:
- Leaflet Campus Map backend validation endpoint (/api/v1/zones/validate -> 422 / 200)
- FR-001 / FR-002 / FR-003 / NFR-004: Role-based logins, unseeded 401 rejection,
  privilege escalation guard on registration, and server-side RBAC 403 checks
- Serving all role dashboards & shared Leaflet checkout JS cleanly
"""

import json
import pytest
from backend.app import create_app
from backend.config import Config
from backend.database import get_db
from scripts.seed_db import seed_database


@pytest.fixture(scope="module")
def client():
    seed_database(Config.DATABASE)
    app = create_app(Config)
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


class TestMapZoneValidationEndpoint:
    def test_validate_quiet_zone_returns_422(self, client):
        """Map click on STMB Library (zone_id=1) returns HTTP 422 + error reason."""
        res = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"zone_id": 1}),
            content_type="application/json",
        )
        assert res.status_code == 422
        data = res.get_json()
        assert data["valid"] is False
        assert "Silent Reading Zone" in data["error"]

    def test_validate_non_reading_hub_returns_200(self, client):
        """Map click on Gazebo Phase 1 (zone_id=6) returns HTTP 200 + delivery_fee=50."""
        res = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"zone_id": 6}),
            content_type="application/json",
        )
        assert res.status_code == 200
        data = res.get_json()
        assert data["valid"] is True
        assert data["delivery_fee"] == 50

    def test_validate_missing_zone_returns_404(self, client):
        res = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"zone_id": 99999}),
            content_type="application/json",
        )
        assert res.status_code == 404


class TestAuthAndRoleBasedAccess:
    @pytest.mark.parametrize("identity,expected_role,expected_page", [
        ("chanteez@strathmore.edu", "student", "HOME.html"),
        ("pate@strathmore.edu", "vendor_admin", "vendor-dashboard.html"),
        ("rider1@strathmore.edu", "rider", "rider.html"),
        ("admin@strathmore.edu", "admin", "admin.html"),
        ("1", "student", "HOME.html"),
    ])
    def test_role_login_redirects_correctly(self, client, identity, expected_role, expected_page):
        res = client.post(
            "/api/v1/auth/login",
            data=json.dumps({"identity": identity, "password": "any"}),
            content_type="application/json",
        )
        assert res.status_code == 200
        data = res.get_json()
        assert data["role"] == expected_role
        assert data["redirect_to"] == expected_page
        assert client.post("/api/v1/auth/logout").status_code == 200

    def test_unseeded_identity_rejected_401(self, client):
        """SRS §5.2 FR-001: unseeded user string fails with HTTP 401 Unauthorized."""
        res = client.post(
            "/api/v1/auth/login",
            data=json.dumps({"identity": "unseeded.person@strathmore.edu", "password": "123"}),
            content_type="application/json",
        )
        assert res.status_code == 401

    def test_public_register_cannot_escalate_role(self, client):
        """FR-003: public registration forces role='student' even if 'admin' is requested."""
        email = "escalation.test@strathmore.edu"

        def _cleanup():
            with get_db() as db:
                r = db.execute("SELECT user_id FROM User WHERE LOWER(email)=?", (email,)).fetchone()
                if r:
                    db.execute("DELETE FROM Wallet WHERE user_id=?", (r["user_id"],))
                    db.execute("DELETE FROM User WHERE user_id=?", (r["user_id"],))

        _cleanup()
        try:
            res = client.post(
                "/api/v1/auth/register",
                data=json.dumps({"email": email, "password": "pw", "role": "admin"}),
                content_type="application/json",
            )
            assert res.status_code == 201
            assert res.get_json()["role"] == "student"
        finally:
            _cleanup()

    def test_rbac_blocks_unauthorized_roles_with_403(self, client):
        """FR-002 / NFR-004: server-side RBAC blocks cross-role calls with HTTP 403."""
        # Student (user 1) blocked from Admin, Vendor Kitchen, Rider Pickup, and Handover
        assert client.get("/api/v1/admin/overview", headers={"X-User-Id": "1"}).status_code == 403
        assert client.get("/api/v1/vendors/1/orders", headers={"X-User-Id": "1"}).status_code == 403
        assert client.post("/api/v1/delivery/1/pickup", headers={"X-User-Id": "1"}).status_code == 403
        assert client.post(
            "/api/v1/orders/1/handover",
            data=json.dumps({"handover_code": "0000"}),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        ).status_code == 403

        # Rider (user 7) blocked from placing customer order
        assert client.post(
            "/api/v1/orders",
            data=json.dumps({"vendor_id": 1, "items": [{"item_id": 1, "quantity": 1}]}),
            content_type="application/json",
            headers={"X-User-Id": "7"},
        ).status_code == 403

    def test_rbac_allows_authorized_roles(self, client):
        # Vendor admin (user 3) can view vendor 1 orders
        assert client.get("/api/v1/vendors/1/orders", headers={"X-User-Id": "3"}).status_code == 200
        # Rider (user 7) can view assigned deliveries
        assert client.get("/api/v1/delivery/assigned", headers={"X-User-Id": "7"}).status_code == 200
        # Admin (user 9) can view overview & ledger invariants
        admin_res = client.get("/api/v1/admin/overview", headers={"X-User-Id": "9"})
        assert admin_res.status_code == 200
        assert admin_res.get_json()["all_invariants_valid"] is True


class TestFrontendAndRolePagesServed:
    @pytest.mark.parametrize("path", [
        "/LOGIN.HTML",
        "/HOME.html",
        "/vendor-pate.html",
        "/vendor-cafeteria.html",
        "/vendor-upesi.html",
        "/vendor-springolive.html",
        "/vendor-kilimanjaro.html",
        "/vendor-dashboard.html",
        "/rider.html",
        "/admin.html",
        "/campus-checkout.js",
    ])
    def test_role_uis_and_assets_served(self, client, path):
        res = client.get(path)
        assert res.status_code == 200
