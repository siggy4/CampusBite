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

    def test_validate_pin_coordinates_inside_quiet_zone_returns_422(self, client):
        """Pindrop inside STMB Library 40m geofence must return HTTP 422."""
        zones = {z["name"]: z for z in client.get("/api/v1/zones").get_json()}
        stmb = zones["STMB Library"]
        # Exact center and ~11m offset both fall inside the 40m quiet geofence
        for lat_offset in (0.0, 0.0001):
            res = client.post(
                "/api/v1/zones/validate",
                data=json.dumps({"lat": stmb["latitude"] + lat_offset, "lng": stmb["longitude"]}),
                content_type="application/json",
            )
            assert res.status_code == 422
            data = res.get_json()
            assert data["valid"] is False
            assert data["zone_name"] == "STMB Library"
            assert "Silent Reading Zone" in data["error"]

    def test_validate_pin_coordinates_near_non_reading_hubs_returns_200(self, client):
        """Pindrop near Gazebo Phase 1 (KES 50) or Madaraka Hostel A (KES 100) snaps to hub."""
        zones = {z["name"]: z for z in client.get("/api/v1/zones").get_json()}
        gazebo = zones["Gazebo Phase 1"]
        hostel = zones["Madaraka Hostel A"]

        res_gazebo = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"lat": gazebo["latitude"] + 0.0001, "lng": gazebo["longitude"]}),
            content_type="application/json",
        )
        assert res_gazebo.status_code == 200
        g_data = res_gazebo.get_json()
        assert g_data["valid"] is True
        assert g_data["zone_id"] == gazebo["zone_id"]
        assert g_data["delivery_fee"] == 50

        res_hostel = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"lat": hostel["latitude"], "lng": hostel["longitude"]}),
            content_type="application/json",
        )
        assert res_hostel.status_code == 200
        h_data = res_hostel.get_json()
        assert h_data["valid"] is True
        assert h_data["zone_id"] == hostel["zone_id"]
        assert h_data["delivery_fee"] == 100

    def test_validate_pin_coordinates_out_of_campus_returns_422(self, client):
        """Pindrop outside 250m campus hub radius must return HTTP 422."""
        res = client.post(
            "/api/v1/zones/validate",
            data=json.dumps({"lat": -1.2500, "lng": 36.8000}),
            content_type="application/json",
        )
        assert res.status_code == 422
        data = res.get_json()
        assert data["valid"] is False
        assert "outside CampusBite delivery boundaries" in data["error"]

    def test_order_with_pin_coordinates_blocks_quiet_and_accepts_hub(self, client):
        """POST /api/v1/orders enforces coordinate geofencing when drop_zone_id is omitted."""
        zones = {z["name"]: z for z in client.get("/api/v1/zones").get_json()}
        slots = client.get("/api/v1/slots?vendor_id=1").get_json()
        open_slot = next(s for s in slots if not s.get("is_full", True))

        stmb = zones["STMB Library"]
        blocked = client.post(
            "/api/v1/orders",
            data=json.dumps({
                "vendor_id": 1,
                "slot_id": open_slot["slot_id"],
                "drop_lat": stmb["latitude"],
                "drop_lng": stmb["longitude"],
                "items": [{"item_id": 1, "quantity": 1}],
            }),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert blocked.status_code == 422
        assert "Silent Reading Zone" in blocked.get_json()["error"]

        gazebo = zones["Gazebo Phase 1"]
        allowed = client.post(
            "/api/v1/orders",
            data=json.dumps({
                "vendor_id": 1,
                "slot_id": open_slot["slot_id"],
                "drop_lat": gazebo["latitude"],
                "drop_lng": gazebo["longitude"],
                "items": [{"item_id": 1, "quantity": 1}],
            }),
            content_type="application/json",
            headers={"X-User-Id": "1"},
        )
        assert allowed.status_code == 201
        order_data = allowed.get_json()
        assert order_data["delivery_fee_kes"] == 50

        detail = client.get(f"/api/v1/orders/{order_data['order_id']}").get_json()
        assert detail["drop_zone_id"] == gazebo["zone_id"]
        assert detail["drop_zone_name"] == "Gazebo Phase 1"

    def test_proxy_fix_forwarded_https_headers_for_public_tunnel(self, client):
        """Cross-Wi-Fi HTTPS tunnel forwarded headers work with Flask session login."""
        fwd_headers = {
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "demo.trycloudflare.com",
        }
        login_res = client.post(
            "/api/v1/auth/login",
            data=json.dumps({"identity": "chanteez@strathmore.edu", "password": "any"}),
            content_type="application/json",
            headers=fwd_headers,
        )
        assert login_res.status_code == 200
        me_res = client.get("/api/v1/auth/me", headers=fwd_headers)
        assert me_res.status_code == 200
        assert me_res.get_json()["role"] == "student"
        client.post("/api/v1/auth/logout")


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

    @pytest.mark.parametrize("uid", ["1", "3", "7"])
    def test_zone_calibrator_blocks_non_admin_roles_with_403(self, client, uid):
        """FR-025 / NFR-004: Student (1), Vendor (3), Rider (7) cannot access zone calibration."""
        patch_res = client.patch(
            "/api/v1/admin/zones/6",
            data=json.dumps({"latitude": -1.3099, "longitude": 36.8139}),
            content_type="application/json",
            headers={"X-User-Id": uid},
        )
        assert patch_res.status_code == 403
        assert client.get("/api/v1/admin/zones/export-seed", headers={"X-User-Id": uid}).status_code == 403
        assert client.post("/api/v1/admin/zones/sync-seed", headers={"X-User-Id": uid}).status_code == 403

    def test_zone_calibrator_requires_authentication_401(self, client):
        """FR-025 / NFR-004: Unauthenticated caller receives HTTP 401 on zone calibrator endpoints."""
        client.post("/api/v1/auth/logout")
        assert client.get("/api/v1/admin/zones/export-seed").status_code == 401
        assert client.post("/api/v1/admin/zones/sync-seed").status_code == 401
        assert client.patch(
            "/api/v1/admin/zones/6",
            data=json.dumps({"latitude": -1.3095, "longitude": 36.8135}),
            content_type="application/json",
        ).status_code == 401

    def test_admin_can_calibrate_export_and_sync_zone_coordinates(self, client, tmp_path, monkeypatch):
        """FR-025: Admin updates lat/lng, invalid bounds return 400, export & seed sync work."""
        import backend.routes.admin as admin_routes

        zones_before = {z["zone_id"]: z for z in client.get("/api/v1/zones").get_json()}
        orig = zones_before[6]

        try:
            # Invalid latitude bounds rejected cleanly with HTTP 400
            bad_res = client.patch(
                "/api/v1/admin/zones/6",
                data=json.dumps({"latitude": 120.5, "longitude": 36.8136}),
                content_type="application/json",
                headers={"X-User-Id": "9"},
            )
            assert bad_res.status_code == 400

            # Valid coordinate update by Admin (user 9)
            ok_res = client.patch(
                "/api/v1/admin/zones/6",
                data=json.dumps({"latitude": -1.309555, "longitude": 36.813777}),
                content_type="application/json",
                headers={"X-User-Id": "9"},
            )
            assert ok_res.status_code == 200
            updated = ok_res.get_json()
            assert updated["latitude"] == pytest.approx(-1.309555, abs=1e-6)
            assert updated["longitude"] == pytest.approx(36.813777, abs=1e-6)

            # Export seed tuples reflect updated coordinate
            exp_res = client.get("/api/v1/admin/zones/export-seed", headers={"X-User-Id": "9"})
            assert exp_res.status_code == 200
            exp_data = exp_res.get_json()
            assert exp_data["count"] >= 19
            assert "ZONES = [" in exp_data["python_code"]
            assert "-1.309555" in exp_data["python_code"]

            # Sync seed file to isolated temp path
            temp_seed = tmp_path / "zones_calibrated.json"
            monkeypatch.setattr(admin_routes, "CALIBRATED_ZONES_PATH", temp_seed)
            sync_res = client.post("/api/v1/admin/zones/sync-seed", headers={"X-User-Id": "9"})
            assert sync_res.status_code == 200
            assert temp_seed.is_file()
            saved = json.loads(temp_seed.read_text(encoding="utf-8"))
            z6 = next(z for z in saved if z["zone_id"] == 6)
            assert z6["latitude"] == pytest.approx(-1.309555, abs=1e-6)
        finally:
            client.patch(
                "/api/v1/admin/zones/6",
                data=json.dumps({
                    "latitude": orig["latitude"],
                    "longitude": orig["longitude"],
                    "delivery_fee": orig["delivery_fee"],
                    "zone_type": orig["zone_type"],
                }),
                content_type="application/json",
                headers={"X-User-Id": "9"},
            )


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
        "/vendors.html",
        "/campus-map.js",
        "/campus-checkout.js",
    ])
    def test_role_uis_and_assets_served(self, client, path):
        res = client.get(path)
        assert res.status_code == 200
