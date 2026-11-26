# CampusBite — Forensic Architecture & SRS Alignment Presentation Report

**Project:** CampusBite (Strathmore University Campus Food Pre-Ordering, Wallet Escrow & Quiet-Zone Delivery System)  
**SRS Baseline:** `docs/CampusBite SRS Final.pdf` (v1.0, 16 Oct 2026)  
**Target Branch Proposal:** `feature/FR-012-FR-013-FR-025-map-pindrop-calibrator` (based on `feature/integrate-francis-backend-routes`)  
**Automated Verification Status:** **70 / 70 Tests Passing** (`./scripts/start.sh --test-only`)

---

## Slide 1 — Executive Summary & Architecture Stack

CampusBite is built around a **zero-build-chain, synchronous monolith** designed specifically to satisfy **SRS §2.1, §2.5, and NFR-008** (one-command startup, no external DB daemon, no npm/Node compilation step, no asyncio/Redis/Celery):

| Architectural Layer | Technology Used | Purpose & SRS Basis |
|---|---|---|
| **Client Tier** | Vanilla HTML5, CSS3 (`HOME.css`, `vendor.css`), Vanilla JS (`campus-map.js`, `campus-checkout.js`), Leaflet `1.9.4` CDN | Multi-role web portals (Student, Vendor, Rider, Admin) + interactive OpenStreetMap/Satellite map (`§2.1`, `§2.5`, `§3.3`, `NFR-007`) |
| **Transport / Updates** | REST JSON over HTTP/HTTPS (`ProxyFix` WSGI) + 4-second JavaScript `Fetch` short-polling | Synchronous updates on `orders.html`, `vendor-dashboard.html`, `rider.html` (`§2.1`, `FR-024`) |
| **Application Tier** | Python `3.12.3` + Flask `3.1.0` (`backend/app.py`, 9 blueprints) | Server-side RBAC (`@require_role`), Quiet Zone geofencing, slot concurrency, atomic escrow (`FR-001`–`FR-026`) |
| **Data Tier** | Python standard-library `sqlite3` (`campusbite.db`, `PRAGMA foreign_keys = ON`, `WAL` mode) | Serialized writes via `BEGIN IMMEDIATE TRANSACTION` across 11 relational tables (`§2.1`, `NFR-002`, `NFR-003`) |
| **Remote / Cellular Testing** | `./scripts/start.sh --public` (`cloudflared --protocol http2` / `ssh -T localhost.run`) | Exposes local Flask over HTTPS for off-Wi-Fi 4G/5G testing (`§2.4`) |

```mermaid
flowchart LR
    C["Browser / Mobile Chrome (HTML + campus-map.js + Leaflet CDN)"] -->|"HTTPS Tunnel (cloudflared) / LAN HTTP"| P["Flask + ProxyFix (backend/app.py)"]
    P -->|"@require_role RBAC"| R["Blueprints: auth, vendors, slots, zones, orders, wallet, delivery, admin"]
    R --> S["Services: auth_service, zone_validator, fee_calculator, slot_service, vendor_service, ledger_service"]
    S -->|"BEGIN IMMEDIATE TRANSACTION"| DB["SQLite3 (campusbite.db: 11 tables, WAL, FK=ON)"]
```

---

## Slide 2 — Repository Module Map: Where Everything Lives & How It Works

### A. Backend Core & Configuration (`backend/`)

| File | Responsibility & Internal Mechanics | Key Symbols / Routes |
|---|---|---|
| [backend/app.py](file:///home/sirius67/Documents/projects/CampusBite/backend/app.py) | Flask app factory, wraps WSGI with `ProxyFix` for HTTPS tunnels, registers all 9 blueprints under `/api/v1/`, serves root HTML/CSS/JS assets (case-insensitive lookup) and friendly API aliases (`/zones`, `/vendors`, `/me`). | `create_app`, `health` (`/api/v1/health`) |
| [backend/config.py](file:///home/sirius67/Documents/projects/CampusBite/backend/config.py) | Centralizes DB path (`campusbite.db`), `HOST="0.0.0.0"`, `PORT=5000` (env override), fee tiers (`DELIVERY_FEE_INTERNAL=50`, `DELIVERY_FEE_HOSTEL=100`), slot defaults (`10`), `HANDOVER_CODE_LENGTH=4`. | `Config` |
| [backend/database.py](file:///home/sirius67/Documents/projects/CampusBite/backend/database.py) | Enables `sqlite3.Row`, `PRAGMA foreign_keys = ON`, and `PRAGMA journal_mode = WAL`. Provides `get_db()` and `atomic_transaction()` (`BEGIN IMMEDIATE TRANSACTION`). | `get_db`, `atomic_transaction` |

### B. Authentication & RBAC (`backend/routes/auth.py`, `backend/services/auth_service.py`)

- **How it works:** Users authenticate via email or numeric `user_id` against the seeded `User` table (`POST /api/v1/auth/login`). Unseeded identities fail with **HTTP `401`** (`FR-001`). Login sets Flask `session["user_id"]` and `session["role"]` and returns role landing redirect (`HOME.html`, `vendor-dashboard.html`, `rider.html`, `admin.html`).
- **Role safety:** `POST /api/v1/auth/register` hardcodes `role="student"` unless called by an authenticated `admin` (`FR-003`).
- **RBAC decorator (`@require_role`):** Checks `get_explicit_auth_user()` (in production, Flask session takes precedence; in `TESTING=True`, `X-User-Id` header takes precedence for multi-actor tests). Returns **`HTTP 401`** when unauthenticated or **`HTTP 403 Forbidden`** when a caller's role is unauthorized (`FR-002`, `NFR-004`).

### C. Multi-Vendor Catalog & Pickup Slots (`vendors.*`, `slots.*`)

| Module | Behavior | Key Routes |
|---|---|---|
| [backend/routes/vendors.py](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/vendors.py) & [vendor_service.py](file:///home/sirius67/Documents/projects/CampusBite/backend/services/vendor_service.py) | Lists open vendors (`FR-004`), filters menus by `?dietary=` (`FR-005`), serves kitchen orders to `vendor_admin`/`admin`, and toggles live stock / prices (`PATCH /vendors/<id>/menu/<item_id>`, `FR-006`). | `GET /api/v1/vendors`, `GET /api/v1/vendors/<id>/menu`, `GET /vendors/<id>/orders`, `PATCH /vendors/<id>/menu/<item_id>` |
| [backend/routes/slots.py](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/slots.py) & [slot_service.py](file:///home/sirius67/Documents/projects/CampusBite/backend/services/slot_service.py) | Lists vendor pickup slots with `is_full` flag (`booked_count >= capacity`) and executes atomic slot allocation returning `HTTP 409 Conflict` when full (`FR-010`, `NFR-003`). | `GET /api/v1/slots`, `POST /api/v1/slots`, `POST /api/v1/slots/allocate` |

### D. Quiet-Zone Geofencing & Fee Engine (`zones.py`, `zone_validator.py`, `fee_calculator.py`, `delivery_model.py`)

- **How it works:**
  1. `Zone` stores 19 Strathmore locations split into 5 `reading_hub` (Silent Reading Zones) and 14 `non_reading_hub` (permitted drop hubs).
  2. `GET /api/v1/zones/valid` returns strictly permitted Non-Reading Hubs (`FR-012`); `GET /api/v1/zones` returns all 19 zones with `geofence_radius_m` (`40.0 m` for reading hubs, `50.0 m` display for drop hubs) and `max_hub_snap_m` (`250.0 m`) for interactive Leaflet rendering.
  3. **`validate_drop_zone(zone_id)` & `validate_pin_coordinates(lat, lng)`** ([backend/services/zone_validator.py](file:///home/sirius67/Documents/projects/CampusBite/backend/services/zone_validator.py)):
     - For pindrop coordinates, Haversine distance checks **all Silent Reading Zones first (`<= 40.0 m`)** → rejects immediately with **`HTTP 422 Unprocessable Entity`** (`TC-ZONE-01`, `BR-003`).
     - Otherwise snaps to the nearest `non_reading_hub` within **`250.0 m`** and calculates delivery fee (`KES 50` internal campus vs `KES 100–120` Madaraka/Qwetu/Kavoka/Parallel Four hostels via `fee_calculator.py`, `FR-014`).
     - Pins outside campus boundaries (`> 250 m` from every hub) return `HTTP 422`.

### E. Atomic Order Checkout, Wallet, Double-Entry Escrow & Handover (`orders.py`, `wallet.py`, `delivery.py`, `ledger_model.py`)

- **Checkout Transaction (`POST /api/v1/orders` in [backend/routes/orders.py](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/orders.py)):**
  1. **Before ledger touch:** Enforces `FR-013` geofencing (`drop_zone_id` or `drop_lat`/`drop_lng` → `HTTP 422` if quiet zone), blocks riders/vendors/admins unless student/test auth.
  2. **Inside single `BEGIN IMMEDIATE TRANSACTION` (`NFR-003`):**
     - Verifies slot capacity (`booked_count >= capacity` → `HTTP 409 Conflict`).
     - Re-computes prices from DB `MenuItem`, rejecting cross-vendor items (`FR-008`) and unavailable items (`FR-007`).
     - Verifies `Wallet.cached_balance >= total_amount` (`HTTP 400` if insufficient).
     - Generates 4-digit `handover_code`, creates `OrderRecord` (`confirmed`) + `OrderItem` rows, increments `PickupSlot.booked_count`, inserts negative `DEBIT_ESCROW` row into `LedgerEntry`, decrements `Wallet.cached_balance`, creates `EscrowHold` (`held`), and inserts `Delivery` (`assigned`) when delivery is chosen.
- **Handover & Fund Release (`POST /api/v1/orders/<id>/handover`):**
  - Enforces RBAC (`student` caller blocked with `HTTP 403`).
  - Mismatched 4-digit PIN returns **`HTTP 403 Forbidden`** without releasing escrow (`TC-DELV-01`, `BR-004`).
  - Correct PIN triggers `ledger_model.release_escrow()`, appends `CREDIT_RELEASE` to the vendor's wallet, marks `EscrowHold` as `released`, and sets `OrderRecord` & `Delivery` to `delivered`.

### F. System Admin Console & Interactive Zone Calibrator (`admin.py`, `admin.html`)

- **Strict Admin RBAC (`FR-025`, `FR-026`, `NFR-004`):**
  - `GET /api/v1/admin/overview` verifies `Wallet.cached_balance == SUM(LedgerEntry.amount)` across every wallet (`all_invariants_valid`) and feeds the ledger audit table.
  - `PATCH /api/v1/admin/zones/<id>` (`@require_role("admin")`) updates fees, `zone_type`, `description`, and `(latitude, longitude)` coordinates (validated `-90..90`, `-180..180`).
  - `GET /api/v1/admin/zones/export-seed` exports Python `ZONES = [...]` seed tuples; `POST /api/v1/admin/zones/sync-seed` persists calibrated zones into `scripts/zones_calibrated.json` (automatically read by `scripts/seed_db.py` on restart).
  - [admin.html](file:///home/sirius67/Documents/projects/CampusBite/admin.html) hides `#admin-workspace` for non-admins and provides a Leaflet **Satellite View (`Esri World Imagery`) / Street View (`OSM`)** calibrator with draggable zone markers, click-to-place pins, mobile GPS snap (`📡 Use My GPS`), and `45 m` Quiet Zone overlap warnings.

### G. Frontend Multi-Role Interface Inventory

| UI Page | Target Role | Backend Integration |
|---|---|---|
| [LOGIN.HTML](file:///home/sirius67/Documents/projects/CampusBite/LOGIN.HTML) | All roles | `POST /api/v1/auth/login`, saves `campusbiteUser` in `sessionStorage`, 4 quick-role demo buttons (`student`, `vendor_admin`, `rider`, `admin`) |
| [HOME.html](file:///home/sirius67/Documents/projects/CampusBite/HOME.html) | Student | Live `/api/v1/auth/me` greeting & wallet chip, role switch notice, card grid, banner link to `vendors.html#campus-map-section` |
| [vendors.html](file:///home/sirius67/Documents/projects/CampusBite/vendors.html) | Student | Mounts shared Leaflet map ([campus-map.js](file:///home/sirius67/Documents/projects/CampusBite/campus-map.js)) visibly above the 5 vendor cards |
| `vendor-pate.html`, `vendor-cafeteria.html`, `vendor-springolive.html`, `vendor-upesi.html`, `vendor-kilimanjaro.html` | Student | Shared menu + cart + 3-step checkout ([campus-checkout.js](file:///home/sirius67/Documents/projects/CampusBite/campus-checkout.js) + [campus-map.js](file:///home/sirius67/Documents/projects/CampusBite/campus-map.js)) supporting Pickup Slots (`409` guard) & Leaflet Pindrop Delivery (`422` guard) |
| [orders.html](file:///home/sirius67/Documents/projects/CampusBite/orders.html) | Student | Order history + 4-digit Handover PIN display + **4-second Fetch short-polling** against `/api/v1/orders/<id>/status` (`FR-024`) |
| [wallet.html](file:///home/sirius67/Documents/projects/CampusBite/wallet.html) | Student | Real SQLite balance, `TOPUP` simulator modal (`POST /api/v1/wallet/topup`), and ledger entry log (`/api/v1/wallet/history`) |
| [vendor-dashboard.html](file:///home/sirius67/Documents/projects/CampusBite/vendor-dashboard.html) | Vendor Admin | Live 4s kitchen queue (`GET /vendors/<id>/orders`), **Mark Ready** (`POST /orders/<id>/status`), real-time item availability toggle (`PATCH /vendors/<id>/menu/<item_id>`) |
| [rider.html](file:///home/sirius67/Documents/projects/CampusBite/rider.html) | Rider | Privacy-masked active delivery list (`GET /delivery/assigned`), **Mark Picked Up** (`POST /delivery/<id>/pickup`), 4-digit Handover PIN entry (`POST /orders/<id>/handover`) |
| [admin.html](file:///home/sirius67/Documents/projects/CampusBite/admin.html) | System Admin | Ledger invariant banner (`NFR-002`), audit log, fee editor, and interactive Satellite/Street Zone Calibrator (`FR-025`, `FR-026`) |
| [account-settings.html](file:///home/sirius67/Documents/projects/CampusBite/account-settings.html) | Student | Live profile info, wallet balance preview, and logout (`POST /api/v1/auth/logout` + `sessionStorage.clear()`) |

> **Forensic Repository Hygiene Note:** `backend/controllers/` contains an unused empty scaffold (`__init__.py`, `services/`) retained from early project setup; all active controllers live under `backend/routes/`. Root also holds `account.html` (an alternate standalone profile page alongside the linked `account-settings.html`) and a copy of `CampusBite SRS Final.pdf` alongside `docs/CampusBite SRS Final.pdf`.

---

## Slide 3 — Database Schema & Concurrency Design (`scripts/init_db.py`)

`scripts/init_db.py` creates **11 normalized tables** (`PRAGMA foreign_keys = ON`, `WAL` mode):
1. `User` (`CHECK (role IN ('student', 'rider', 'vendor_admin', 'admin'))`)
2. `Zone` (`CHECK (zone_type IN ('reading_hub', 'non_reading_hub'))`, `delivery_fee`, `latitude`, `longitude`)
3. `Vendor` (links `owner_id` -> `User`, `zone_id` -> `Zone`)
4. `MenuItem` (integer KES `price`, `category`, `is_available`)
5. `PickupSlot` (`CHECK (booked_count <= capacity)` last-resort guard)
6. `OrderRecord` (`status` state machine, `handover_code`, integer KES `total_amount`)
7. `OrderItem` (`unit_price` snapshot, `CHECK (quantity > 0)`)
8. `Wallet` (`cached_balance` per unique `user_id`)
9. `LedgerEntry` (`TOPUP`, `DEBIT_ESCROW`, `CREDIT_RELEASE`, `REFUND`)
10. `EscrowHold` (`held`, `released`, `refunded`, `UNIQUE(order_id)`)
11. `Delivery` (`assigned`, `picked_up`, `delivered`, `failed`, `UNIQUE(order_id)`)

**Why integers (`KES`) & `BEGIN IMMEDIATE`?**  
All monetary arithmetic uses integer Kenya Shillings (zero floating-point rounding drift), and `BEGIN IMMEDIATE TRANSACTION` acquires SQLite's write lock upfront so two concurrent checkouts competing for the last slot or last wallet shilling serialize cleanly without deadlocks (`NFR-003`).

---

## Slide 4 — Full SRS Traceability Matrix & Honest Gap Audit

### A. Functional Requirements (`FR-001` – `FR-026`)

| ID | SRS Summary | Status | Exact Evidence / Forensic Gap Note |
|---|---|---|---|
| **FR-001** | Seeded student ID / email mock auth (`401` unseeded) | **Implemented** | `auth_service.py:login_user`, `LOGIN.HTML`, `test_unseeded_identity_rejected_401` |
| **FR-002** | Session issue & server-side RBAC | **Implemented** | `auth.py`, `auth_service.py:require_role`, `test_rbac_blocks_unauthorized_roles_with_403` |
| **FR-003** | Default `'student'` role mapping | **Implemented** | `auth.py:register`, `test_public_register_cannot_escalate_role` |
| **FR-004** | Multi-vendor catalogs | **Partial (Scope Variance)** | SRS names 6 outlets (*Cafeteria 1&2, Pate, Spring Olive, Upesi, Auditorium*); repo seeds **5** (`Pate`, `Strathmore Cafeteria`, `Spring Olive`, `Upesi`, `Kilimanjaro`) |
| **FR-005** | Upesi dietary tags (`vegan`, `vegetarian`, etc.) | **Implemented** | `vendor_service.py:get_vendor_menu(?dietary=)`, `vendor-upesi.html`, `campus-checkout.js` |
| **FR-006** | Live inventory/price/prep-time edit | **Partial** | Live `is_available` & `price` work (`PATCH /vendors/<id>/menu/<item_id>` & `vendor-dashboard.html`); **integer `stock_count` & prep-time editor not present** |
| **FR-007** | Out-of-stock suppression in UI & checkout | **Implemented** | `campus-checkout.js` greys out `.out`, `orders.py` blocks `is_available=0` (`HTTP 400`) |
| **FR-008** | Single-vendor cart enforcement | **Implemented** | Per-vendor pages + `orders.py` rejects items where `row["vendor_id"] != vendor_id` |
| **FR-009** | Pickup vs Courier Delivery choice | **Implemented** | `campus-checkout.js` (`btn-pickup` / `btn-delivery`) |
| **FR-010** | 10-min slot capacity cap (`409` on full) | **Implemented** | `seed_db.py` (10-min intervals, capacity 10), `orders.py` & `slot_service.py` -> `HTTP 409`, `test_full_slot_blocked_409` |
| **FR-011** | Advance pre-ordering up to 6h (`'Scheduled'`) | **Not Implemented** | Orders currently confirm immediately; **6h `'Scheduled'` state & `BR-002` 20-min lead-time check not built** |
| **FR-012** | Restricted to Non-Reading Hubs | **Implemented** | `GET /api/v1/zones/valid`, `campus-checkout.js`, `test_get_valid_drop_zones` |
| **FR-013** | Reject Silent Reading Zones (`HTTP 422`) | **Implemented** | `zone_validator.py`, `zones.py`, `orders.py`, `test_zones.py` & `test_rbac_and_map.py` |
| **FR-014** | Dynamic fee (`KES 50` internal / `KES 100+` hostels) | **Implemented** | `fee_calculator.py`, `test_zones.py` |
| **FR-015** | Wallet + double-entry ledger | **Implemented** | `ledger_model.py`, `wallet.py`, `ledger_service.py` |
| **FR-016** | Simulated wallet top-up | **Implemented** | `POST /api/v1/wallet/topup`, `wallet.html`, `test_topup_wallet` |
| **FR-017** | Atomic debit + `EscrowHold` creation | **Implemented** | `orders.py` + `ledger_model.py`, `test_successful_order_placement_and_escrow` |
| **FR-018** | Escrow payout split (`80%` vendor / `20%` fee / `100%` delivery) | **Partial (Forensic Gap)** | `ledger_model.release_escrow()` credits **100%** of `EscrowHold.amount` to vendor wallet; **80/20 split & courier delivery credit not split yet** |
| **FR-019** | Automatic refund route on cancel/timeout | **Partial (Forensic Gap)** | `ledger_model.refund_escrow()` exists in model layer, **no public `/orders/<id>/cancel` HTTP route yet** |
| **FR-020 / 021** | 30-second courier dispatch offer & auto-reassign | **Not Implemented** | `orders.py` auto-assigns directly to seeded rider (`role='rider'`); **30s countdown & timeout re-routing not built** |
| **FR-022** | 4-digit Handover PIN on confirmation | **Implemented** | `orders.py` generates 4-digit PIN displayed in `orders.html` & modal alert |
| **FR-023** | PIN verification (`403` wrong / release right) | **Implemented** | `POST /api/v1/orders/<id>/handover`, `rider.html`, `test_routes.py` |
| **FR-024** | 4-second Fetch short-polling | **Implemented** | `setInterval(..., 4000)` in `orders.html`, `vendor-dashboard.html`, `rider.html` calling `/orders/<id>/status` |
| **FR-025** | Admin fee & zone governance | **Implemented (+Extended)** | `admin.py`, `admin.html` (+ Zone Coordinate Calibrator; vendor/rider approval buttons not built) |
| **FR-026** | Ledger audit dashboard & invariant check | **Implemented** | `GET /api/v1/admin/overview`, `admin.html` |

### B. Non-Functional Requirements (`NFR-001` – `NFR-008`) Audit

| NFR | Status | Honest Technical Reality |
|---|---|---|
| **NFR-001** (<3s response) | **Met in Tests** | Full 70-test suite executes in ~0.75s; indexed SQLite queries |
| **NFR-002** (Ledger Invariant & Triggers) | **Partial** | `cached_balance == SUM(LedgerEntry.amount)` holds atomically in Python & is verified by `verify_ledger_invariant()`, **but SQLite `CREATE TRIGGER` locks on `Wallet` are not defined in `init_db.py`** |
| **NFR-003** (`BEGIN IMMEDIATE`) | **Implemented** | `backend/database.py:atomic_transaction()` wraps all writes |
| **NFR-004** (Server RBAC & `sessionStorage`) | **Implemented** | `@require_role` enforces 401/403; logout clears session & `sessionStorage` *(Note: `GET /zones` and `GET /orders/<id>` remain public-readable in prototype mode for map/tracking convenience)* |
| **NFR-005** (Courier Privacy Masking) | **Implemented** | `GET /api/v1/delivery/assigned` returns drop zone, description & fee only — never student email or personal history |
| **NFR-006 / 007** (Usability & 360px–1920px Responsive) | **Implemented (Manual Check Rec.)** | Responsive CSS breakpoints in `HOME.css`, `vendor.css`, `admin.html`; mobile layout verified structurally via CSS rules (automated Chrome DevTools visual check unavailable in sandbox) |
| **NFR-008** (Zero-Daemon Single Boot) | **Implemented** | `python backend/app.py` or `./scripts/start.sh` boots cleanly on standard Python + SQLite3 |

---

## Slide 5 — Features Implemented Beyond the Original SRS (`v1.0`)

These additions stay strictly inside **SRS §2.5 Zero-Build-Chain** guardrails and are documented in [docs/srs-proposed-updates.md](file:///home/sirius67/Documents/projects/CampusBite/docs/srs-proposed-updates.md):

1. **Interactive Pindrop Map & Coordinate Geofencing** ([campus-map.js](file:///home/sirius67/Documents/projects/CampusBite/campus-map.js), [vendors.html](file:///home/sirius67/Documents/projects/CampusBite/vendors.html), [backend/services/zone_validator.py](file:///home/sirius67/Documents/projects/CampusBite/backend/services/zone_validator.py)):
   - *Not in SRS v1.0:* SRS §5.2 `TC-ZONE-01` assumed Silent Reading Zones were merely disabled in the UI dropdown. Because disabled options never let a presenter or student test `HTTP 422` interactively in the browser, we added a visible exploratory Leaflet map (`vendors.html#campus-map-section`) plus click/drag pindrop coordinate validation (`40 m` Quiet Zone geofence → `HTTP 422`; `250 m` hub snap → `HTTP 200`; `POST /api/v1/orders` `{drop_lat, drop_lng}`).
2. **Admin-Only Zone Coordinate Calibrator** ([admin.html](file:///home/sirius67/Documents/projects/CampusBite/admin.html), [backend/routes/admin.py](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/admin.py)):
   - *Not in SRS v1.0:* Extends `FR-025` beyond fee/policy edits so an authenticated `admin` (`HTTP 403` for all others) can switch to Esri Satellite imagery, drag pins, click map spots, or use phone GPS, export Python `ZONES`, and persist coordinates to `scripts/zones_calibrated.json`.
3. **Cross-Wi-Fi / Cellular HTTPS Tunnel Launcher** ([backend/app.py](file:///home/sirius67/Documents/projects/CampusBite/backend/app.py) `ProxyFix`, [scripts/start.sh](file:///home/sirius67/Documents/projects/CampusBite/scripts/start.sh) `--public`):
   - *Operationalizes SRS §2.4:* Supports *"commercial cellular data networks"* during local demos via `cloudflared tunnel --protocol http2` (or `ngrok` / non-TUI `ssh -T localhost.run`).
4. **5th Vendor (`Kilimanjaro`)** ([scripts/seed_db.py](file:///home/sirius67/Documents/projects/CampusBite/scripts/seed_db.py), [vendor-kilimanjaro.html](file:///home/sirius67/Documents/projects/CampusBite/vendor-kilimanjaro.html)):
   - SRS §3.4 lists 4 vendors; repo includes `Kilimanjaro` (`vendor_id=5`).
5. **Unified Ops Script & Account Settings UI** ([scripts/start.sh](file:///home/sirius67/Documents/projects/CampusBite/scripts/start.sh), [account-settings.html](file:///home/sirius67/Documents/projects/CampusBite/account-settings.html), [account.html](file:///home/sirius67/Documents/projects/CampusBite/account.html)).

---

## Slide 6 — Forensic Lecturer Demo Script (5-Minute Verification Flow)

1. **Test Suite & Boot (1 min):** Run `./scripts/start.sh --public` → point out **70 / 70 tests passing**, automatic SQLite seeding, and the printed `https://*.trycloudflare.com` link working on normal 4G/5G mobile data.
2. **Quiet Zone `HTTP 422` Map Proof (1 min):** Open `/vendors.html#campus-map-section` → drop pin on **STMB Library** (or press `Test Quiet Zone (STMB)`) → show `HTTP 422` Silent Reading Zone alert (`40 m` geofence) → drop pin on **Gazebo Phase 1** → `HTTP 200` + `KES 50`.
3. **Admin-Only Calibrator RBAC (1 min):** Try Admin Calibrator routes as Student (`HTTP 403`), then log in as **🛡️ Admin (`admin@strathmore.edu`)** → switch to **🛰️ Satellite View**, drag a zone pin, show auto-save + **Ledger Invariant Verified (`NFR-002`)**.
4. **Full Order → Kitchen → Rider 4-Digit PIN Lifecycle (2 min):** Place an order as Student (`chanteez@strathmore.edu`) → note wallet debit & 4-digit PIN on `orders.html` → switch to Vendor (`pate@strathmore.edu`) & click **Mark Ready** → switch to Rider (`rider1@strathmore.edu`), test wrong PIN (**HTTP 403**), enter right PIN (**HTTP 200**, order delivered, escrow released).
