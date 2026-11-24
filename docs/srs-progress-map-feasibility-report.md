# CampusBite — Full Integration Report, Map Feasibility, RBAC Audit & Mobile Testing Guide

**Date:** 2026-11-24  
**Branch:** `feature/integrate-francis-backend-routes`  
**SRS Baseline:** `docs/CampusBite SRS Final.pdf` (v1.0, 16 Oct 2026)  
**Test Suite Status:** **58 / 58 Passing** (`./scripts/start.sh --test-only`)

---

## 1. Automated Verification Summary (**58 / 58 Passing**)

| Test Module | Count | Scope Verified |
|---|---|---|
| `tests/test_zones.py` | 22 | `TC-ZONE-01` (SRZ block → 422), `TC-ZONE-02` (NRH KES 50 / 100+ fees), `fee_calculator` |
| `tests/test_routes.py` | 7 | `GET /zones`, `GET /zones/valid`, `POST /orders` (422 / 409 / 201), 4s status poll, `POST /handover` (403 / 200), wallet topup |
| `tests/test_francis_routes.py` | 5 | `GET /vendors`, `GET /vendors/<id>/menu`, `POST /auth/register` & `login`, `GET /slots` & `allocate`, `POST /ledger` |
| `tests/test_rbac_and_map.py` | 23 | `POST /zones/validate` (422 / 200 / 404), 4-role login redirects, unseeded `401`, privilege escalation block (`FR-003`), server-side `403` RBAC checks (`NFR-004`), and all HTML/JS page serving |
| `tests/test_placeholder.py` | 1 | Package sentinel |

---

## 2. Leaflet.js Interactive Map + Quiet Zone `HTTP 422` Integration

### SRS Alignment
**Yes — 100% within existing SRS scope:**
- **SRS §2.1 (Client Tier):** *"Interactive spatial selection of campus drop-off points is provided via Leaflet.js rendering free OpenStreetMap tiles, entirely removing the need for paid Google Maps API keys or credit card activations."*
- **SRS §3.3 (Software Interfaces):** *"Spatial rendering of campus drop-off zones is powered by Leaflet.js integrating OpenStreetMap vector tile servers."*
- **SRS §5.2 (`FR-013` / `TC-ZONE-01`):** Suggests updating wording slightly in the next SRS revision from *"is disabled in the UI and rejected with HTTP 422"* to *"is filtered out of the valid dropdown, visually marked restricted on the Leaflet.js map, and rejected with HTTP 422 Unprocessable Entity if selected or submitted."*

### How It Works Now
- Shared client module `campus-checkout.js` is wired into all 5 vendor storefronts (`vendor-pate.html`, `vendor-cafeteria.html`, `vendor-upesi.html`, `vendor-springolive.html`, `vendor-kilimanjaro.html`) alongside **Leaflet 1.9.4 CDN** (`leaflet.css` / `leaflet.js`).
- **Dropdown (`GET /api/v1/zones/valid`)**: Lists only the 14 permitted Non-Reading Hubs for fast 1-click checkout (`NFR-006`).
- **Interactive Map (`GET /api/v1/zones`)**: Plots all **19 seeded Strathmore zones** using `latitude` & `longitude` from `campusbite.db`:
  - **Green pins (`non_reading_hub`)**: Clicking calls `POST /api/v1/zones/validate` → **HTTP 200**, sets the dropdown + delivery fee (KES 50 internal / KES 100+ hostels), and enables **Continue**.
  - **Red pins (`reading_hub`: STMB Library, Usual Library, Law Library, Study Cubicles, Computer Lab)**: Clicking calls `POST /api/v1/zones/validate` → **HTTP 422**, displays the exact Silent Reading Zone error banner (`role="alert"`), clears selection, and keeps **Continue** disabled.

---

## 3. Logins & Role-Based Access Control (RBAC) Audit (`FR-001` – `FR-003`, `NFR-004`)

### Backend Enforcement (`backend/services/auth_service.py`, `backend/routes/auth.py`)
- `POST /api/v1/auth/login` authenticates seeded email or numeric user ID (returns `HTTP 401` for unseeded identities per SRS §5.2), sets `session["user_id"]` and `session["role"]`, and returns `redirect_to` + `vendor_id`.
- `POST /api/v1/auth/register` locks public sign-ups to `role="student"` (`FR-003`) unless called by an authenticated `admin`.
- `@require_role(...)` enforces server-side `HTTP 403 Forbidden` across cross-role calls (e.g., students blocked from `/api/v1/admin/overview`, `/api/v1/vendors/<id>/orders`, `/api/v1/delivery/<id>/pickup`, and `/api/v1/orders/<id>/handover`; riders blocked from placing customer orders).

### Role Dashboards & Live API Wiring

| Role | Demo Account | Landing UI | Key Capabilities Wired |
|---|---|---|---|
| **Student (`student`)** | `chanteez@strathmore.edu` | `HOME.html` | Real SQLite wallet chip, Leaflet map checkout (`campus-checkout.js`), real `wallet.html` top-up, and `orders.html` **4s Fetch short-polling** (`FR-024`) |
| **Vendor (`vendor_admin`)** | `pate@strathmore.edu` | `vendor-dashboard.html` | Live 4s kitchen order queue, **Mark Ready** (`POST /orders/<id>/status`), and live stock toggle (`PATCH /vendors/<id>/menu/<item_id>`, `FR-006`) |
| **Rider (`rider`)** | `rider1@strathmore.edu` | `rider.html` | Assigned Non-Reading Hub deliveries (`NFR-005` privacy-masked), **Mark Picked Up**, and **4-digit Handover PIN** entry (`HTTP 403` on wrong PIN, `HTTP 200` + escrow release on match) |
| **Admin (`admin`)** | `admin@strathmore.edu` | `admin.html` | `NFR-002` double-entry ledger reconciliation banner (`all_invariants_valid`), audit table, and live zone fee configuration (`FR-025`, `FR-026`) |

---

## 4. Remaining SRS Scope Items (Next Sprint)
- `FR-018` / `BR-006`: Splitting `release_escrow()` payouts into 80% vendor / 20% platform commission / 100% delivery fee to courier.
- `FR-019`: HTTP endpoint (`POST /api/v1/orders/<id>/cancel`) wiring `ledger_model.refund_escrow()`.
- `FR-020` / `FR-021`: Automated 30-second courier dispatch offer countdown & reassignment (`dispatch_engine.py`).
- `FR-011`: 6-hour advance `'Scheduled'` pre-order window.

---

## 5. Start Script & Android Mobile Testing

### Run Everything with One Command
```bash
./scripts/start.sh              # Seeds DB + runs all 58 tests + starts server on 0.0.0.0:5000
./scripts/start.sh --test-only  # Seeds DB + runs all 58 tests only
./scripts/start.sh --skip-tests # Seeds DB + boots server immediately
```

### Test on Your Android Phone
1. **Same Wi-Fi / Mobile Hotspot (recommended):** Run `./scripts/start.sh` and look for the printed `Android URL` (currently `http://192.168.8.28:5000/` on `wlp0s20f3`). Open `http://<LAN_IP>:5000/LOGIN.HTML` in Android Chrome.
   - *Tip:* If university Wi-Fi uses AP isolation and blocks laptop↔phone connections, turn on your Android's **Mobile Hotspot**, connect your laptop to it, and re-run `./scripts/start.sh`.
2. **Ubuntu Firewall (if Android times out):** `sudo ufw allow 5000/tcp`.
3. **USB Alternative (`adb` not currently installed):** `sudo apt install adb -y`, connect USB with Debugging enabled, run `adb reverse tcp:5000 tcp:5000`, and visit `http://localhost:5000/` on Android Chrome.
4. **Laptop Responsive Preview (`NFR-007`: 360px–1920px):** Open Chrome DevTools (`F12` → `Ctrl+Shift+M`) and verify `360×800` and `390×844` viewports.
