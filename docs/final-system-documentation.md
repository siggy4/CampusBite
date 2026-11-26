# CampusBite — Comprehensive Final System Documentation & Forensic Presentation Report

**System Name:** CampusBite: Multi-Vendor Campus Food Ordering & Delivery Platform  
**Institution:** Strathmore University — Software Engineering  
**SRS Baseline:** `docs/CampusBite SRS Final.pdf` (v1.0, 16 Oct 2026)  
**Active Branch:** `feature/FR-012-FR-013-FR-025-map-pindrop-calibrator`  
**Verified Automated Test Suite:** **70 / 70 Passing** (`./scripts/start.sh --test-only`)

---

## 1. Executive System Architecture

CampusBite is engineered as a **synchronous, zero-build-chain three-tier monolith** per **SRS §2.1, §2.5, and NFR-008**. Rather than adding heavyweight orchestration (`asyncio`, Celery, Redis, WebSockets, Docker, or React/TypeScript transpilation), all behavior runs on native Python `3.12` + Flask `3.1.0`, Python's embedded `sqlite3` engine, and plain browser HTML5/CSS3/ES6 JavaScript paired with CDN-delivered Leaflet `1.9.4` maps.

```mermaid
flowchart TB
    subgraph Client ["Presentation Tier (Mobile & Desktop Browsers — Zero Build Chain)"]
        direction LR
        UI_S["Student Portal<br/>LOGIN.HTML, HOME.html, vendors.html,<br/>vendor-*.html, orders.html, wallet.html,<br/>account-settings.html"]
        UI_V["Vendor Kitchen<br/>vendor-dashboard.html"]
        UI_R["Courier Portal<br/>rider.html"]
        UI_A["Admin & Calibrator<br/>admin.html"]
        JS["Shared Browser Modules<br/>campus-map.js · campus-checkout.js<br/>Leaflet 1.9.4 CDN + 4s Fetch Poll"]
    end

    subgraph Network ["Network & Ingress (LAN Wi-Fi + Cellular HTTPS)"]
        LAN["Direct Wi-Fi / LAN<br/>http://&lt;LAN_IP&gt;:5000"]
        CF["Cloudflare Quick Tunnel<br/>cloudflared --protocol http2<br/>https://*.trycloudflare.com"]
    end

    subgraph Backend ["Application Tier (Python / Flask 3.1.0)"]
        PF["backend/app.py<br/>create_app() + ProxyFix + Static Fallback"]
        CTRL["HTTP Controllers (Flask Blueprints)<br/>backend/routes/*.py (9 Blueprints, /api/v1/*)"]
        SVC["Domain & Business Services<br/>backend/services/*.py + @require_role RBAC"]
        MOD["Persistence Data Models<br/>backend/models/delivery_model.py &amp; ledger_model.py"]
    end

    subgraph Data ["Data Tier (SQLite3 — campusbite.db)"]
        DB["11 Relational Tables · PRAGMA foreign_keys = ON<br/>WAL Journal Mode · BEGIN IMMEDIATE TRANSACTION"]
        SEED["Seed & Calibration Store<br/>scripts/init_db.py · scripts/seed_db.py · scripts/zones_calibrated.json"]
    end

    UI_S & UI_V & UI_R & UI_A --> JS
    JS --> LAN & CF --> PF --> CTRL --> SVC --> MOD --> DB
    SEED --> DB
```

---

## 2. Repository File Types & Directory Purpose

Every file in the repository serves a clear role within the three-tier layout (plus documented hygiene notes):

| File Type / Extension | Count / Examples | Purpose in System |
|---|---|---|
| **Python Modules (`.py`)** | `backend/**/*.py`, `scripts/*.py`, `tests/*.py` | Application factory (`app.py`), config (`config.py`), DB transactions (`database.py`), HTTP route controllers (`routes/`), pure business services (`services/`), dataclasses & SQL queries (`models/`), DB schema/seed scripts, and `pytest` suites. |
| **HTML Views (`.html`, `.HTML`)** | 15 files (`LOGIN.HTML`, `HOME.html`, `vendors.html`, `5× vendor-*.html`, `orders.html`, `wallet.html`, `account-settings.html`, `account.html`, `vendor-dashboard.html`, `rider.html`, `admin.html`) | Multi-role user interfaces served directly by Flask (`/` and `/<path:filename>`), organized by role (`student`, `vendor_admin`, `rider`, `admin`). Zero template engine compilation required. |
| **Stylesheets (`.css`)** | 6 files (`HOME.css`, `vendor.css`, `vendors.css`, `orders.css`, `wallet.css`, `account-settings.css`) | Design tokens (`--navy: #12295A`, `--g: #137A4B`, `--bg: #F6F7F2`), responsive flex/grid breakpoints (`360px` mobile to `1920px` desktop per `NFR-007`), floating bottom dock nav, and modal drawers. |
| **Client JavaScript (`.js`)** | 2 shared files (`campus-map.js` [277 lines], `campus-checkout.js` [413 lines]) + inline page scripts | Browser-side API orchestration (`Fetch`), 4-second status short-polling (`FR-024`), `sessionStorage` state sync, Leaflet interactive pindrop map + geofence alert rendering. |
| **SQLite Binary DB (`.db`)** | `campusbite.db` *(gitignored in `.gitignore`)* | Embedded transactional database created & seeded idempotently by `scripts/init_db.py` and `scripts/seed_db.py`. |
| **JSON Data (`.json`)** | `scripts/zones_calibrated.json` | Admin-calibrated Strathmore zone coordinates persisted via `POST /api/v1/admin/zones/sync-seed` so restarts preserve calibrated map pins. |
| **YAML Spec (`.yaml`)** | `docs/api_spec.yaml` | OpenAPI contract defining endpoints, `HTTP 422`/`409`/`403` schemas, and component responses. |
| **Shell Ops Script (`.sh`)** | `scripts/start.sh` | Single-command database init/seed, full test runner (`--test-only`), immediate boot (`--skip-tests`), and cellular HTTPS tunnel (`--public`). |
| **Python Deps (`.txt`)** | `requirements.txt` | Pinned minimal dependencies: `flask==3.1.0`, `werkzeug==3.1.3`, `python-dotenv==1.1.0`. |
| **Docs & Media (`.md`, `.pdf`, `.png`, `.jpg`)** | `README.md`, `docs/*.md`, `docs/CampusBite SRS Final.pdf`, branding PNG/JPGs | System SRS specification, harmonization audits, SRS amendment proposals, forensic presentation reports, and Strathmore visual assets. |

---

## 3. Clarification on "Controllers" vs. "Routes", Services & Models

If a reviewer inspects the folder tree, they will see **`backend/controllers/`** alongside **`backend/routes/`**, **`backend/services/`**, and **`backend/models/`**. Here is the exact architectural relationship:

1. **Why `backend/controllers/` is empty:**  
   `backend/controllers/` (`__init__.py` and nested empty `services/models/tests` folders) is an **unused legacy directory** created during initial Day-1 brainstorming (`00f2db6` / Nov 9). No module imports from it.
2. **Where actual HTTP Controllers live (`backend/routes/*.py`):**  
   In Flask, **Blueprints inside `backend/routes/` ARE the HTTP Controller layer**. Each file in `backend/routes/` parses JSON/query payloads, validates HTTP parameter presence, invokes `@require_role(...)` RBAC guards, delegates domain computation to `backend/services/` or `backend/models/`, and translates results or domain errors into semantic HTTP status codes (`200`, `201`, `400`, `401`, `403`, `404`, `409`, `422`).
3. **Why `backend/services/` and `backend/models/` are separate:**
   - **`backend/services/`** holds framework-agnostic business logic (`zone_validator.py`, `fee_calculator.py`, `auth_service.py`, `vendor_service.py`, `slot_service.py`, `ledger_service.py`). Notably, `zone_validator.py` and `fee_calculator.py` never import Flask directly—making unit tests fast and decoupling HTTP transport from domain policy.
   - **`backend/models/`** holds domain `@dataclass` entities (`Zone`, `Delivery`, `Wallet`, `LedgerEntry`, `EscrowHold`) and raw parameterized `sqlite3` persistence helpers (`delivery_model.py`, `ledger_model.py`).

---

## 4. Deep-Dive: Backend Modules, Routes & APIs

### A. Entry Point, Middleware & Database Plumbing
- **[backend/app.py](file:///home/sirius67/Documents/projects/CampusBite/backend/app.py):**
  - `create_app(config_object=Config)` builds the Flask app, wraps `app.wsgi_app` with Werkzeug **`ProxyFix(x_for=1, x_proto=1, x_host=1, x_prefix=1)`** so forwarded headers from `cloudflared` HTTPS tunnels preserve scheme/host, and registers **9 Blueprints** under `/api/v1/`.
  - Serves `HOME.html` at `/` and exposes a case-insensitive static handler (`/<path:filename>`) so URLs like `/LOGIN.HTML` or `/login.html` resolve cleanly without 404 errors, plus convenience aliases (`/zones`, `/orders`, `/wallet`, `/vendors`, `/slots`, `/me`).
- **[backend/config.py](file:///home/sirius67/Documents/projects/CampusBite/backend/config.py):** Centralizes `DATABASE_PATH` (`campusbite.db`), `HOST="0.0.0.0"`, `PORT=5000` (env override), `DELIVERY_FEE_INTERNAL=50`, `DELIVERY_FEE_HOSTEL=100`, and `SLOT_POLL_INTERVAL_MS=4000`.
- **[backend/database.py](file:///home/sirius67/Documents/projects/CampusBite/backend/database.py):** Every connection enables `PRAGMA foreign_keys = ON` and `PRAGMA journal_mode = WAL`. All multi-step state mutations use `atomic_transaction()` issuing **`BEGIN IMMEDIATE TRANSACTION`**, acquiring SQLite's write lock upfront to prevent race conditions (`NFR-003`).

### B. Complete Registered API Catalog (Verified from Live `app.url_map`)

| Module & Prefix | Method & Route | Auth / RBAC | Underlying Service / Model | Core Behavior & HTTP Codes |
|---|---|---|---|---|
| **Health (`app.py`)** | `GET /health`, `GET /api/v1/health` | Public | — | `200 OK` liveness JSON |
| **Auth (`/api/v1/auth`)** | `POST /register` | Public (Admin for elevated roles) | `auth_service.register_user` | `201`: creates `User` (`role='student'` locked publicly per `FR-003`) + zero-balance `Wallet`. `400` duplicate/missing. |
| | `POST /login` | Public | `auth_service.login_user` | `200`: matches email or numeric `user_id` against SQLite `User`, sets Flask `session`, returns token + `redirect_to` + `vendor_id`. `401` unseeded (`FR-001`). |
| | `POST /logout` | Session | — | `200`: calls `session.clear()`. |
| | `GET /me` | Session / Header (Student 1 fallback) | `get_current_user_id` + DB join | `200`: current profile, role, landing page, vendor ownership, real-time `wallet_balance`. |
| **Vendors (`/api/v1/vendors`)** | `GET ""` | Public | `vendor_service.get_all_vendors` | `200`: lists open vendors (`is_open = 1`). |
| | `GET /<int:vendor_id>` | Public | `vendor_service.get_vendor_by_id` | `200` vendor metadata or `404`. |
| | `GET /<int:vendor_id>/menu` | Public | `vendor_service.get_vendor_menu` | `200`: menu catalog with optional `?dietary=` filter (`FR-005`). |
| | `GET /<int:vendor_id>/orders` | `@require_role("vendor_admin", "admin")` | `vendors.py` direct SQL join | `200` kitchen order queue with items, slot, destination; `401`/`403` cross-role. |
| | `PATCH /<int:vendor_id>/menu/<int:item_id>` | `@require_role("vendor_admin", "admin")` | `atomic_transaction` | `200`: live `is_available` & `price` updates (`FR-006`). |
| **Slots (`/api/v1/slots`)** | `GET ""` | Public | `slot_service.get_slots_for_vendor` | `200`: pickup windows with `is_full` flag (`?vendor_id=`). |
| | `POST ""` | Prototype Open | `slot_service.create_slot` | `201`: inserts new pickup slot window. |
| | `POST /allocate` | Prototype Open | `slot_service.allocate_slot` | `201` slot decrement/increment or `409 Conflict` if full (`FR-010`). |
| **Zones (`/api/v1/zones`)** | `GET ""` | Public | `delivery_model.get_all_zones` | `200`: all 19 zones (`?type=` optional) with `geofence_radius_m` (`40.0`/`50.0`) & `max_hub_snap_m` (`250.0`). |
| | `GET /valid` | Public | `zone_validator.get_valid_drop_zones_with_fees` | `200`: strictly Non-Reading Hubs + KES fees (`FR-012`). |
| | `GET /<int:zone_id>` | Public | `zone_validator.validate_drop_zone` | `200` zone details & `is_eligible_for_delivery` or `404`. |
| | `POST /validate` | Public | `validate_drop_zone` or `validate_pin_coordinates` | Accepts `zone_id` OR `(lat, lng)`. `200` valid hub + fee; **`422`** Silent Reading Zone / >250 m out-of-bounds (`FR-013`, `TC-ZONE-01`); `404` missing. |
| **Orders (`/api/v1/orders`)** | `GET ""` | Session / Header | `orders.py` query | `200`: last 10 student orders with handover PIN. |
| | `POST ""` | Blocks `rider` / non-customer explicit auth (`403`) | `zone_validator`, `atomic_transaction` | Validates zone/`(drop_lat, drop_lng)` (`422`), slot (`409`), items (`400`/`404`), wallet (`400`); atomically writes `OrderRecord`, `OrderItem`, `PickupSlot`, `LedgerEntry`, `Wallet`, `EscrowHold`, `Delivery`; returns `201` + 4-digit PIN. |
| | `GET /<int:order_id>` | Public (Prototype) | `orders.py` SQL join | `200` full order detail + items + escrow status or `404`. |
| | `GET /<int:order_id>/status` | Public | `orders.py` lightweight select | `200` `{order_id, status, updated_at}` for 4s polling (`FR-024`). |
| | `POST /<int:order_id>/status` | `@require_role("vendor_admin", "rider", "admin")` | `atomic_transaction` | `200`: transitions `confirmed` → `ready` → `in_transit`. `403` student. |
| | `POST /<int:order_id>/handover` | Rejects explicit `student` (`403`) | `ledger_model.release_escrow` | Validates 4-digit PIN: **`403`** mismatch (escrow kept held); `200` match releases escrow & marks `delivered` (`FR-023`). |
| **Wallet (`/api/v1/wallet`)** | `GET /balance` | Session / Header | `ledger_model.get_wallet_by_user`, `verify_ledger_invariant` | `200`: cached balance + live `SUM(LedgerEntry)` invariant verification (`FR-015`). |
| | `POST /topup` | Session / Header | `ledger_model.topup` | `200`: appends `TOPUP` ledger row & increments `cached_balance` (`FR-016`). |
| | `GET /history` | Session / Header | `ledger_model.get_ledger_history` | `200`: immutable audit history for wallet (`FR-026`). |
| **Ledger (`/api/v1/ledger`)** | `POST ""` | Prototype Open | `ledger_service.create_ledger_entry` | `201`: appends direct signed entry + atomic wallet balance update. |
| **Delivery (`/api/v1/delivery`)** | `GET /assigned` | `@require_role("rider", "admin", allow_anonymous_fallback=True)` | `delivery.py` masked SQL join | `200`: privacy-masked deliveries (drop zone, landmark desc, fee — no student email per `NFR-005`). |
| | `POST /<int:delivery_id>/pickup` | `@require_role("rider", "admin")` | `atomic_transaction` | `200`: updates `Delivery='picked_up'` and `OrderRecord='in_transit'`. `403` non-rider. |
| **Admin (`/api/v1/admin`)** | `GET /overview` | `@require_role("admin")` | `verify_ledger_invariant` + queries | `200`: system-wide wallet reconciliation (`all_invariants_valid`), ledger logs, zones, orders (`FR-026`). |
| | `PATCH /zones/<int:zone_id>` | `@require_role("admin")` | `atomic_transaction` | `200`: updates `delivery_fee`, `zone_type`, `latitude`, `longitude`, `description` (`400` bad coords, `403` non-admin). |
| | `GET /zones/export-seed` | `@require_role("admin")` | `admin.py` formatter | `200`: JSON list + copyable Python `ZONES = [...]` seed block. |
| | `POST /zones/sync-seed` | `@require_role("admin")` | `admin.py` file writer | `200`: saves calibrated zones to `scripts/zones_calibrated.json` for `seed_db.py`. |

---

## 5. Deep-Dive: Frontend Modules & How They Connect to Backend

All browser views communicate directly with Flask over relative `/api/v1/...` paths using standard `fetch(..., { credentials: 'same-origin' })`, keeping cross-Wi-Fi (`http://<LAN_IP>:5000`) and cellular HTTPS tunnel (`https://*.trycloudflare.com`) requests same-origin without CORS failures.

### A. Dual Identity Synchronization (`LOGIN.HTML` ↔ Browser ↔ `auth_service.py`)
1. On `LOGIN.HTML`, logging in via email/ID (or clicking any of the 4 Quick Role buttons) sends `POST /api/v1/auth/login`.
2. Backend sets an HTTP-only signed Flask `session` cookie (`user_id`, `role`) AND returns user metadata JSON.
3. Frontend saves that JSON in `sessionStorage.setItem('campusbiteUser', ...)` (`NFR-004`).
4. Subsequent dashboard requests (`HOME.html`, `admin.html`, `vendor-dashboard.html`, `rider.html`, `wallet.html`, `orders.html`, `campus-checkout.js`) include BOTH `credentials: 'same-origin'` (sending the Flask session cookie, which takes precedence in production!) AND `X-User-Id` from `sessionStorage`. Logout calls `POST /api/v1/auth/logout` AND `sessionStorage.clear()`.

### B. Shared Spatial & Checkout Modules (`campus-map.js` + `campus-checkout.js`)
- **[campus-map.js](file:///home/sirius67/Documents/projects/CampusBite/campus-map.js):** Self-contained reusable controller (`window.CampusBiteMap.mount(opts)`) wired into [vendors.html](file:///home/sirius67/Documents/projects/CampusBite/vendors.html) (`#campus-map-section`) and all 5 vendor pages (`vendor-pate.html`, `vendor-cafeteria.html`, `vendor-springolive.html`, `vendor-upesi.html`, `vendor-kilimanjaro.html`).
  - Plots all 19 seeded zones from `GET /api/v1/zones` using custom SVG pindrop `L.divIcon` markers and shaded `L.circle` geofences (`40 m` red Quiet Zones vs green Hubs).
  - Supports **click-anywhere pindrop**, **draggable target pin**, quick-test buttons (`Test Quiet Zone (STMB)` / `Test Hub (Gazebo 1)`), `ResizeObserver` + timed `invalidateSize()` calls so Leaflet never collapses to `0px` inside hidden modals, and an offline button-grid fallback if the CDN is blocked.
- **[campus-checkout.js](file:///home/sirius67/Documents/projects/CampusBite/campus-checkout.js):** Dynamically loads live menu items (`/vendors/<id>/menu`), pickup slots (`/slots?vendor_id=<id>`), and zones (`/zones`) using `data-vendor-id` on the `<script>` tag. Enforces Step 1 (fulfillment) → Step 2 (slot selection OR `CampusBiteMap` pindrop + filtered dropdown validation where `HTTP 422` keeps **Continue** disabled) → Step 3 (`POST /api/v1/orders`).

### C. End-to-End Runtime Workflows (Sequence Diagrams)

#### 1. Order Checkout, Quiet Zone `422` Guard & Atomic Escrow
```mermaid
sequenceDiagram
    actor S as Student (vendor-*.html + campus-map.js)
    participant API as Flask (zones.py / orders.py)
    participant ZV as zone_validator.py
    participant DB as SQLite (BEGIN IMMEDIATE)

    S->>API: POST /api/v1/zones/validate {lat, lng} (drop pin on STMB)
    API->>ZV: validate_pin_coordinates(lat, lng)
    ZV-->>API: ZoneValidationError (<=40m reading_hub, HTTP 422)
    API-->>S: 422 {"valid": false, "error": "Pin dropped inside Silent Reading Zone..."}
    Note over S: Shows role="alert" banner & keeps Continue disabled

    S->>API: POST /api/v1/zones/validate {lat, lng} (Gazebo Phase 1)
    ZV-->>API: ZoneValidationOK (nearest NRH <=250m, KES 50)
    API-->>S: 200 {"valid": true, "zone_id": 6, "delivery_fee": 50}

    S->>API: POST /api/v1/orders {vendor_id, drop_zone_id, items}
    API->>DB: BEGIN IMMEDIATE TRANSACTION
    Note over DB: 1. Check PickupSlot & Wallet.cached_balance >= total<br/>2. Generate 4-digit PIN, insert OrderRecord & OrderItems<br/>3. Append DEBIT_ESCROW LedgerEntry, decrement Wallet<br/>4. Insert EscrowHold ('held') & Delivery ('assigned')
    DB-->>API: COMMIT
    API-->>S: 201 {"order_id", "handover_code": "XXXX", "total_amount_kes"}
```

#### 2. 4-Second Status Polling & Handover PIN Escrow Settlement
```mermaid
sequenceDiagram
    participant VD as vendor-dashboard.html
    participant RD as rider.html
    participant OR as orders.html (4s Poll)
    participant BE as orders.py & delivery.py
    participant LM as ledger_model.py

    VD->>BE: POST /api/v1/orders/{id}/status {"status": "ready"}
    OR->>BE: GET /api/v1/orders/{id}/status (every 4000ms)
    BE-->>OR: {"status": "ready"} -> refreshes progress bar
    RD->>BE: POST /api/v1/delivery/{did}/pickup
    BE-->>RD: 200 ("in_transit")
    RD->>BE: POST /api/v1/orders/{id}/handover {"handover_code": "0000"}
    BE-->>RD: 403 Invalid handover code (Escrow stays 'held')
    RD->>BE: POST /api/v1/orders/{id}/handover {"handover_code": "XXXX"}
    BE->>LM: release_escrow(order_id, vendor_owner_id)
    LM-->>BE: CREDIT_RELEASE appended + EscrowHold = 'released'
    BE-->>RD: 200 Order delivered & escrow released
```

---

## 6. Software Engineering Concepts Employed

| Concept | Where Implemented & Concrete Purpose |
|---|---|
| **Three-Tier Separation & Blueprint Modularity** | `backend/routes/` (HTTP), `backend/services/` (rules), `backend/models/` (SQLite queries) cleanly isolate protocol transport from business logic. |
| **Application Factory Pattern** | `create_app(config_object)` in `backend/app.py` enables deterministic test-client instantiation alongside production boot. |
| **Algebraic Result Union (`ZoneValidationResult`)** | `ZoneValidationOK \| ZoneValidationError` frozen `@dataclass` union in `zone_validator.py` forces explicit branch checks before fee calculation or order writes. |
| **Serialized Write Locking (`BEGIN IMMEDIATE`)** | `atomic_transaction()` in `backend/database.py` acquires SQLite's RESERVED write lock upfront, eliminating Time-Of-Check-to-Time-Of-Use (TOCTOU) race bugs on `PickupSlot.booked_count` and `Wallet.cached_balance` (`NFR-003`). |
| **Double-Entry Financial Ledger & Integer Arithmetic** | `LedgerEntry` (`TOPUP`, `DEBIT_ESCROW`, `CREDIT_RELEASE`, `REFUND`) + `EscrowHold` store exact integer KES (no float drift) verified by `verify_ledger_invariant()`. |
| **Haversine Spatial Geofencing** | Spherical Earth distance (`_haversine_meters`) checks `40 m` Quiet Zone exclusion circles before `250 m` Hub snapping. |
| **Defense-in-Depth RBAC** | Client UI gates (`admin.html`, `vendor-dashboard.html`, `rider.html`) paired with server-side `@require_role` decorators (`HTTP 401`/`403`) so forged API requests still fail cleanly (`NFR-004`). |
| **HTTP Short-Polling (`4s`)** | Lightweight `/orders/<id>/status` endpoint queried on `setInterval(..., 4000)` satisfies live tracking without WebSocket server complexity (`FR-024`, `§2.5`). |
| **Reverse-Proxy Scheme Trust (`ProxyFix`)** | `ProxyFix` ensures session cookies and redirects operate seamlessly over `cloudflared` HTTPS tunnels for mobile cellular access (`§2.4`). |
| **DOM XSS Escaping** | `escHtml()` in `admin.html` sanitizes dynamic DB strings before `innerHTML` rendering. |

---

## 7. Team Member Roles & Verified Contributions

Per the **SRS Cover Page** (`docs/CampusBite SRS Final.pdf` v1.0) and **Git Commit History** (`75bc210` through `27673bd`):

| Team Member | Student ID | SRS Role | Verified Repository Contributions |
|---|---|---|---|
| **Lwanga Siganga** (`siggy4`) | `170023` | **Frontend** | Created the repository (`75bc210`) and led initial multi-page UI creation (`1c670e0`, `952d8e1`, `23cdf02`, `0d51701`, PRs `#2` & `#3`): `LOGIN.HTML`, `HOME.html`, `HOME.css`, `vendors.html`, `vendors.css`, all 5 vendor storefronts (`vendor-pate.html`, `vendor-cafeteria.html`, `vendor-springolive.html`, `vendor-upesi.html`, `vendor-kilimanjaro.html`), `vendor.css`, `orders.html`, `orders.css`, `wallet.html`, `wallet.css`, `account-settings.html`, `account-settings.css`, `account.html`, and branding logos. |
| **Gilbert Goddey** | `220398` | **Frontend** | Frontend team contributor documented on SRS v1.0 cover page, collaborating on the HTML/CSS multi-vendor storefront experience, customer browsing/navigation flows, and SRS design/requirements artifacts merged through the frontend branch releases. |
| **Francis Wango** | `165685` | **Backend** | Authored initial endpoints and stub services (`e9f6b1a`: *"Add auth, vendors, slots, ledger routes and minimal services"*) covering `FR-001`–`FR-007`, `FR-010`, and `FR-015` across `backend/routes/auth.py`, `vendors.py`, `slots.py`, `ledger.py`, and `backend/services/*` (subsequently harmonized with SQLite persistence in `33ff56f`, documented in [docs/backend-harmonization-report.md](file:///home/sirius67/Documents/projects/CampusBite/docs/backend-harmonization-report.md)). |
| **Theodhoros Scordoulis** (`Recklesskenomo`) | `191781` | **Backend & Integration** | Designed & implemented database schema & transactional core (`6d12a41`, `init_db.py`, `database.py`, `config.py`, `api_spec.yaml`), Quiet Zone validator & fee engine (`00f2db6`, `zone_validator.py`, `fee_calculator.py`, `delivery_model.py`, `ledger_model.py`), seed data, orders/wallet/handover verification (`93cc084`, `45ff4ef`), harmonization of Francis's routes onto SQLite (`33ff56f`), server-side RBAC + Vendor/Rider/Admin dashboards + shared JS live wiring (`765e037`: `campus-checkout.js`, `vendor-dashboard.html`, `rider.html`, `admin.html`), visible Leaflet pindrop geofencing (`campus-map.js`), Admin Satellite/GPS Zone Calibrator, cross-Wi-Fi `cloudflared` `--public` launcher (`scripts/start.sh`), and the 70-test `pytest` suite (`b48fe4b`, `27673bd`). |

---

## 8. SRS Alignment, Known Gaps & Extensions Summary

> Full requirement-by-requirement matrix (`FR-001`–`FR-026`, `NFR-001`–`NFR-008`) and demo checklist are detailed in [docs/forensic-presentation-report.md](file:///home/sirius67/Documents/projects/CampusBite/docs/forensic-presentation-report.md), with minimal amendment proposals in [docs/srs-proposed-updates.md](file:///home/sirius67/Documents/projects/CampusBite/docs/srs-proposed-updates.md).

### Verified Aligned Core
- Mock seeded auth + 4-role routing (`FR-001`–`FR-003`), Upesi dietary tags & sold-out hiding (`FR-005`–`FR-007`), single-vendor carts (`FR-008`), Pickup vs Delivery (`FR-009`), atomic `409` slot caps (`FR-010`, `NFR-003`), Non-Reading Hubs + Quiet Zone `422` prohibition + KES `50`/`100+` fees (`FR-012`–`FR-014`), wallet top-up + atomic escrow debit + 4-digit Handover PIN (`403`/`200`) + 4-second polling + Admin ledger audit (`FR-015`–`FR-017`, `FR-022`–`FR-026`, `NFR-005`, `NFR-008`).

### Disclosed Gaps vs. Original SRS v1.0 (Next Sprint / Honest Disclosure)
1. **`FR-004` Outlet Count:** SRS names 6 Student Center vendors; §3.4 lists 4; repo runs **5** (`Pate`, `Strathmore Cafeteria`, `Spring Olive`, `Upesi`, `Kilimanjaro`).
2. **`FR-006` Schema:** Uses boolean `is_available` stock toggle (`PATCH /vendors/<id>/menu/<item_id>`) without integer `stock_count` or prep-time field.
3. **`FR-011` / `BR-002`:** 6-hour `'Scheduled'` pre-ordering & 20-minute minimum lead-time check are not enforced yet.
4. **`FR-018` / `BR-006` Payout Split:** `release_escrow()` transfers 100% to vendor wallet rather than splitting 80% vendor / 20% platform / 100% delivery fee to courier.
5. **`FR-019` Cancel/Refund Route:** `ledger_model.refund_escrow()` exists cleanly in Python, but no public `POST /orders/<id>/cancel` route exposes it yet.
6. **`FR-020` / `FR-021` Dispatch Timeout:** Orders auto-assign directly to the first seeded rider without a 30-second countdown offer & reassignment loop.
7. **`NFR-002` SQLite Triggers & `§2.4`/`§3.3` Engine/UI:** Ledger invariant is enforced in Python `atomic_transaction()` rather than SQL `CREATE TRIGGER`s; repo uses SQLite3 (`§2.1/§2.5/NFR-008`) instead of PostgreSQL (`§2.4/§3.4`) and bespoke responsive CSS instead of Bootstrap 5 CDN (`§3.3`).

### Documented Features Implemented Beyond Original SRS v1.0
1. **Interactive Click/Drag Pindrop Map & Coordinate Validation** (`campus-map.js`, `vendors.html`, `zone_validator.py:validate_pin_coordinates`, `{lat, lng}` / `{drop_lat, drop_lng}`).
2. **Admin-Only Satellite/Street/GPS Zone Coordinate Calibrator** (`admin.html`, `PATCH /admin/zones/<id>`, `export-seed`, `sync-seed` → `scripts/zones_calibrated.json`).
3. **Cross-Wi-Fi Cellular HTTPS Launcher** (`ProxyFix` + `./scripts/start.sh --public` via `cloudflared --protocol http2`).
4. **5th Vendor (`Kilimanjaro`)**, unified `./scripts/start.sh` test runner, and `account-settings.html` / `account.html`.
