# CampusBite — Progress Report, Map Feasibility, RBAC Audit & Mobile Testing Guide

**Date:** 2026-11-24  
**Branch:** `feature/integrate-francis-backend-routes`  
**SRS Baseline:** `docs/CampusBite SRS Final.pdf` (v1.0, 16 Oct 2026)

---

## 1. Current Project Progress & SRS Audit (FR & NFR Compliance)

### Automated Test Status: **35 / 35 Passing**
- `tests/test_zones.py`: 22 passed (`TC-ZONE-01`, `TC-ZONE-02`, `fee_calculator`)
- `tests/test_routes.py`: 7 passed (`GET /zones`, `GET /zones/valid`, `POST /orders` HTTP 422/409/201, `GET /orders/<id>/status`, `POST /orders/<id>/handover` HTTP 403/200, wallet balance & topup)
- `tests/test_francis_routes.py`: 5 passed (`GET /vendors`, `GET /vendors/<id>/menu`, `POST /auth/register`, `POST /auth/login`, `GET /slots`, `POST /slots/allocate`, `POST /ledger`)
- `tests/test_placeholder.py`: 1 passed

### Functional Requirements (FR-001 – FR-026) Status

| SRS Module | Req IDs | Backend Status | Frontend UI Status | Gaps / Notes |
|---|---|---|---|---|
| **Module 1: Identity & RBAC** | `FR-001` – `FR-003` | ⚠️ **Partial** | ❌ **Mocked** | `backend/routes/auth.py` registers/logs in against SQLite `User` and returns `role` + sets `session['role']`, **but** no `@require_role` enforcement exists on routes, and `register()` accepts client-supplied `role` instead of forcing `'student'`. `LOGIN.HTML` uses `sessionStorage` and always goes to `HOME.html` without calling `/api/v1/auth/login`. |
| **Module 2: Multi-Vendor Catalog** | `FR-004` – `FR-007` | ⚠️ **Partial** | ⚠️ **Static/Mocked** | `GET /api/v1/vendors` & `GET /api/v1/vendors/<id>/menu?dietary=...` work in `backend/routes/vendors.py`. Missing `PATCH` vendor inventory management (`FR-006`). HTML pages (`HOME.html`, `vendors.html`, `vendor-*.html`) still use hardcoded JS arrays instead of `fetch('/api/v1/vendors...')`. |
| **Module 3: Pre-Ordering & Slots** | `FR-008` – `FR-011` | ✅ **Core Ready** | ⚠️ **Static/Mocked** | `POST /api/v1/orders` enforces single-vendor cart (`FR-008`), pickup vs. delivery (`FR-009`), and slot capacity caps with **HTTP 409 Conflict** (`FR-010`). Advance 6-hour `'Scheduled'` state (`FR-011`) not yet implemented. |
| **Module 4: Delivery Boundaries & Fees** | `FR-012` – `FR-014` | ✅ **Complete** | ⚠️ **Dropdown Only** | `zone_validator.py` & `fee_calculator.py` block Silent Reading Zones (**HTTP 422**) and price Non-Reading Hubs (KES 50 internal / KES 100+ hostels). Frontend `vendor-*.html` has static `<select id="zone-sel">` with valid hubs only (no Leaflet map yet). |
| **Module 5: Wallet, Escrow & Ledger** | `FR-015` – `FR-019` | ⚠️ **Core Ready** | ⚠️ **sessionStorage** | `TOPUP`, `DEBIT_ESCROW`, `CREDIT_RELEASE`, `REFUND`, and `Wallet.cached_balance == SUM(LedgerEntry)` invariant work atomically in `ledger_model.py` & `wallet.py`. Missing **80/20 vendor/platform + 100% courier delivery fee split** (`FR-018`) and cancel/refund HTTP route (`FR-019` model exists, route not wired). |
| **Module 6: Dispatch, PIN & Polling** | `FR-020` – `FR-024` | ⚠️ **Partial** | ❌ **Missing** | `POST /api/v1/orders/<id>/handover` (**403** on mismatch, escrow release on match) and `GET /api/v1/orders/<id>/status` (4s polling endpoint) are live. Missing 30s courier dispatch/reassignment engine (`FR-020`, `FR-021`) and frontend 4s `setInterval(fetch(...), 4000)` on `orders.html`. |
| **Module 7: Admin & Audit** | `FR-025` – `FR-026` | ❌ **Not Started** | ❌ **Missing** | `backend/controllers/` has no `admin_controller.py` yet; `GET /api/v1/wallet/history` exists for per-user ledger audit. |

### Non-Functional & Technical Stack Constraints Check

| Requirement / Invariant | Status | Evidence |
|---|---|---|
| Synchronous Python 3.10+ Flask (no `asyncio`, Celery, Redis, WebSockets) | ✅ **PASS** | Pure synchronous Flask 3.1.0 + stdlib `sqlite3` (`requirements.txt`). |
| Zero npm / Node build chain | ✅ **PASS** | Plain HTML/CSS/JS; no `package.json` or `node_modules`. |
| `NFR-002` Ledger Balance Invariant | ✅ **PASS** | `ledger_model.py` updates `Wallet.cached_balance` alongside `LedgerEntry` inside `atomic_transaction()` and provides `verify_ledger_invariant()`. |
| `NFR-003` Concurrency (`BEGIN IMMEDIATE TRANSACTION`) | ✅ **PASS** | Implemented in `backend/database.py::atomic_transaction()` and used in `orders.py`, `ledger_model.py`, `slot_service.py`, `auth_service.py`. |
| `NFR-004` Server-side RBAC Enforcement | ❌ **GAP** | `session["role"]` is stored on login, but no route decorator enforces roles yet. |
| `NFR-007` Responsive Viewport (`360px` – `1920px`) | ⚠️ **Partial** | `<meta name="viewport" content="width=device-width, initial-scale=1">` and `@media` breakpoints exist across pages, though full Android browser verification is needed. |
| `NFR-008` Single-Command Startup (`0.0.0.0:5000`) | ✅ **PASS** | `backend/app.py` binds `0.0.0.0:5000`; `./scripts/start.sh` automates DB init/seed + module tests + server start. |

---

## 2. Feasibility Analysis: Interactive Campus Map + Quiet Zone Error (`HTTP 422`)

### Is It Within SRS Scope? **YES — 100% Already Mandated by the SRS**
You do **not** need to expand the SRS scope to justify adding a map. Your SRS already specifies it verbatim:
- **SRS §2.1 (Client Tier):** *"Interactive spatial selection of campus drop-off points is provided via Leaflet.js rendering free OpenStreetMap tiles, entirely removing the need for paid Google Maps API keys or credit card activations."*
- **SRS §3.3 (Software Interfaces):** *"Spatial rendering of campus drop-off zones is powered by Leaflet.js integrating OpenStreetMap vector tile servers."*
- **SRS §5.2 (TC-ZONE-01 / FR-013):** *"Attempting to select 'Sir Thomas More Library' as a drop-off destination is disabled in the UI and rejected with HTTP 422 Unprocessable Entity by the backend."*

> **SRS Update Recommendation:** If you want clicking a Silent Reading Zone on the map to actively trigger and display the backend's `HTTP 422` error banner (rather than making the pin completely unclickable), update **SRS §5.2 (`FR-013`)** wording slightly from *"is disabled in the UI and rejected with HTTP 422"* to: *"is blocked in the dropdown list, visually marked as restricted on the Leaflet.js campus map, and rejected with HTTP 422 Unprocessable Entity if selected or submitted."*

### Why Combining the Dropdown + Leaflet Map Gives `HTTP 422` a Real Purpose
Right now, `<select id="zone-sel">` in `vendor-*.html` (and `GET /api/v1/zones/valid`) only lists valid Non-Reading Hubs—which is great UX for quick selection, **but** hides why `HTTP 422` exists during a demo.

Adding an interactive **Leaflet.js map (via CDN, zero npm)** alongside the dropdown solves both usability and SRS verification:
1. **Dropdown (`GET /api/v1/zones/valid`)**: Lists only the 14 permitted Non-Reading Hubs for fast 1-click checkout (`NFR-006`).
2. **Leaflet.js Map (`GET /api/v1/zones`)**: Plots **all 19 seeded zones** using the `latitude` & `longitude` coordinates already stored in `campusbite.db`:
   - **Green Pins (`non_reading_hub`)**: Clicking selects the zone in the dropdown, sets delivery fee (KES 50 / KES 100+), and enables **Continue**.
   - **Red Pins / Zones (`reading_hub` — STMB Library, Usual Library, Law Library, Study Cubicles, Computer Lab)**: Clicking the marker calls `GET /api/v1/zones/<zone_id>` (or attempts validation/order check against the backend) and displays a clear inline alert banner with the exact **422 Silent Reading Zone error message** while keeping **Continue** disabled.

### Technical Feasibility Assessment: **High Feasibility (Low Effort, Zero Breaking Changes)**

| Layer | Current Readiness | What Needs Adding |
|---|---|---|
| **Database (`Zone`)** | `latitude`, `longitude`, `zone_type`, `delivery_fee` already exist and are seeded for all 19 zones in `scripts/seed_db.py`. | Fine-tune exact Strathmore building GPS coordinates in `scripts/seed_db.py` if pins need tighter campus precision. |
| **Backend (`zones.py` & `orders.py`)** | `GET /api/v1/zones` returns all 19 zones with lat/lng; `GET /api/v1/zones/<id>` validates eligibility; `POST /api/v1/orders` returns `HTTP 422` with user-facing error text. | Optionally add `POST /api/v1/zones/validate` (returns HTTP 200 for hubs or HTTP 422 with `zone_validator.validate_drop_zone()` message for quiet zones) so a map click literally demonstrates an HTTP 422 response in the browser Network tab before final order POST. |
| **Frontend (`vendor-*.html`)** | Not added yet. | Load Leaflet CSS & JS from CDN (`unpkg.com/leaflet`) in the Step 2 Delivery modal, render a `240px`-tall responsive map centered on Strathmore (`-1.3100, 36.8130`), bind click handlers to pins, and display the 422 banner on quiet-zone clicks. |

---

## 3. Audit: Logins & Role-Based Access Control (RBAC) Across UIs

### What Currently Exists
1. **Database (`User` table — `scripts/init_db.py`, `scripts/seed_db.py`)**:
   - Four roles exist in the DB check constraint and seed data: `student` (Chanteez, Demo Student), `vendor_admin` (Pate, Cafeteria, Spring Olive, Upesi Admins), `rider` (James, Aisha), `admin` (Platform Admin).
2. **Backend Auth (`backend/routes/auth.py` & `backend/services/auth_service.py`)**:
   - `POST /api/v1/auth/register` and `POST /api/v1/auth/login` work against SQLite `User` and return `user_id`, `role`, `access_token`, and set `session["user_id"]` and `session["role"]`.
   - `GET /api/v1/auth/me` returns the active user's profile and `role`.

### What Is Missing (RBAC Gaps)
1. **No Server-Side RBAC Enforcement (`FR-002`, `NFR-004`)**:
   - No route currently checks `session.get("role")` (for example, preventing a `student` from calling vendor/rider handover or slot creation endpoints, and `register()` in `backend/routes/auth.py` line 53 accepts `data.get("role", "student")` from the client instead of locking self-registration to `'student'` per `FR-003`).
2. **`LOGIN.HTML` Is Not Connected to the Backend**:
   - `LOGIN.HTML` lines 59–69 intercept form submit, store the typed string in `sessionStorage`, and always redirect to `HOME.html` without calling `POST /api/v1/auth/login` or checking the returned `role`.
3. **No Role-Specific Frontend Interfaces (`§2.3`, `§3.3`)**:
   - Only **Customer** pages exist (`HOME.html`, `vendors.html`, `vendor-*.html`, `orders.html`, `wallet.html`, `account.html`, `account-settings.html`), and `account.html` (line 150) / `account-settings.html` (line 20) hardcode `"Customer"` as the role label.
   - There are **no** dedicated pages yet for:
     - **Vendor (`vendor_admin`)**: kitchen order queue (`Accept` / `Ready`) & stock toggle (`FR-006`).
     - **Rider (`rider`)**: assigned deliveries & 4-digit handover PIN keypad (`FR-020`–`FR-023`).
     - **Admin (`admin`)**: zone fees & ledger audit view (`FR-025`–`FR-026`).

---

## 4. Unified Start & Test Script (`scripts/start.sh`)

A new startup and test runner script has been created at `scripts/start.sh`:
- **Default (`./scripts/start.sh`)**: Seeds `campusbite.db` (`scripts/seed_db.py`), runs all 35 module tests (`test_zones.py`, `test_routes.py`, `test_francis_routes.py`, `test_placeholder.py`), detects your LAN Wi-Fi IP, and starts Flask on `0.0.0.0:5000`.
- **Tests Only (`./scripts/start.sh --test-only`)**: Seeds DB and runs all 35 tests without booting the server.
- **Skip Tests (`./scripts/start.sh --skip-tests`)**: Seeds DB and starts Flask immediately.

---

## 5. Testing on Android & Checking Laptop/Mobile Friendliness

### Method 1: Local Wi-Fi / Hotspot Testing (Fastest — Zero Extra Installs)
`backend/app.py` binds to `0.0.0.0:5000`, and your laptop's active Wi-Fi interface (`wlp0s20f3`) is currently on `192.168.8.28`.
1. Run `./scripts/start.sh` on your laptop — it prints the exact current `Android URL` (e.g., `http://192.168.8.28:5000/`).
2. Connect your Android phone to the **same Wi-Fi network** (if campus Wi-Fi blocks device-to-device traffic via AP isolation, turn on your **Android Mobile Hotspot**, connect your laptop to it, and re-run `./scripts/start.sh` to get the hotspot IP).
3. Open **Chrome on Android** and navigate to `http://<LAN_IP>:5000/LOGIN.HTML` and `http://<LAN_IP>:5000/HOME.html`.
4. If the connection hangs, allow port `5000` through Ubuntu firewall: `sudo ufw allow 5000/tcp`.

### Method 2: USB Port Forwarding via `adb` (Works Even Without Wi-Fi)
`adb` is not currently installed on your laptop. If campus Wi-Fi blocks LAN traffic and you don't want to use a hotspot:
1. `sudo apt install adb -y`
2. Enable **USB Debugging** on Android and connect via USB cable.
3. Run `adb reverse tcp:5000 tcp:5000` — then open `http://localhost:5000/` directly on your Android phone.

### Method 3: Quick Mobile Viewport Check on Laptop (`NFR-007`: 360px – 1920px)
In Chrome/Brave on your laptop, open `http://127.0.0.1:5000/`, press `F12` → `Ctrl+Shift+M` (Device Toolbar), and test at `360×800` (small Android), `390×844` (standard mobile), and `1280×800` (laptop).
