# CampusBite — Backend Harmonization & Audit Report
**Branch:** `feature/integrate-francis-backend-routes`  
**Base Commit (Francis):** `e9f6b1a` (*"Add auth, vendors, slots, ledger routes and minimal services"*)  
**Harmonized Commit:** `33ff56f` (*"feat(integration): harmonise Francis routes with SQLite DB and restore full API suite"*)  
**Date:** 2026-11-24  
**Auditor:** Theodhoros Scordoulis (Student ID: 191781)  

---

## 1. Executive Summary

When Francis Wango pushed commit `e9f6b1a` directly to `main`, he introduced initial route structures for authentication, vendors, slots, and ledger entries. However, his commit inadvertently **broke 7 existing integration tests** and disabled the core ordering and zone boundary enforcement features due to:
1. Commenting out active blueprints in `backend/app.py`.
2. Storing state in temporary Python in-memory dictionaries (`users = {}`, `slots = {}`, `ledger = []`) instead of the SQLite database (`campusbite.db`).
3. Removing helper functions (`get_current_user_id()`) that `orders.py` and `wallet.py` rely on.

We successfully **harmonized all files**, connected his endpoints to SQLite, re-enabled all endpoints, and expanded test coverage from **30 to 35 automated tests (100% passing)**.

---

## 2. Before vs. After: Side-by-Side Architectural Comparison

### A. Application Factory & Routing ([`backend/app.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/app.py))

| Aspect | Before (`e9f6b1a`) | After Harmonization (`33ff56f`) | Impact / Reason |
|---|---|---|---|
| **Blueprint Registration** | Commented out `orders_bp`, `wallet_bp`, `zones_bp`. Only `auth`, `vendors`, `slots`, `ledger` registered. | All 7 blueprints registered simultaneously under `/api/v1/`. | **Restored core functionality.** Ordering, zone validation, and wallet balance no longer return HTTP 404. |
| **Root & Static Page Serving** | Removed root `/` and static page handlers. | Restored root `/` (serves `HOME.html`) and case-insensitive static HTML serving. | Prevents browser 404s when opening `http://localhost:5000/` or `.html` files. |
| **Friendly Health Endpoint** | Only `/api/v1/health` | Both `/health` and `/api/v1/health` respond with 200 OK. | Flexible for health checkers, curls, and monitors. |

```python
# BEFORE (in Francis's commit):
# app.register_blueprint(orders_bp,    url_prefix="/api/v1/orders")
# app.register_blueprint(wallet_bp,    url_prefix="/api/v1/wallet")
# app.register_blueprint(zones_bp,     url_prefix="/api/v1/zones")

# AFTER (Harmonized):
app.register_blueprint(auth_bp,    url_prefix="/api/v1/auth")
app.register_blueprint(zones_bp,   url_prefix="/api/v1/zones")
app.register_blueprint(orders_bp,  url_prefix="/api/v1/orders")
app.register_blueprint(wallet_bp,  url_prefix="/api/v1/wallet")
app.register_blueprint(vendors_bp, url_prefix="/api/v1/vendors")
app.register_blueprint(slots_bp,   url_prefix="/api/v1/slots")
app.register_blueprint(ledger_bp,  url_prefix="/api/v1/ledger")
```

---

### B. Authentication & User Identity ([`backend/services/auth_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/auth_service.py) & [`backend/routes/auth.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/auth.py))

| Aspect | Before (`e9f6b1a`) | After Harmonization (`33ff56f`) | Impact / Reason |
|---|---|---|---|
| **Storage Mechanism** | In-memory dictionary: `users = {}`, `next_id = 1`. Lost on server restart. | Persistent SQLite `User` and `Wallet` tables in `campusbite.db`. | Satisfies SRS §3.4 data schema; prevents data loss. |
| **Wallet Provisioning** | No wallet created when a user registered. | Registration atomically executes `INSERT INTO Wallet (user_id, cached_balance) VALUES (?, 0)`. | Fixes foreign key constraint error when a newly registered student attempts to top up or order. |
| **Context Helper** | Removed `get_current_user_id()`. | Restored `get_current_user_id()`, inspecting session, `X-User-Id` header, and fallback to Student 1. | Allows `orders.py` and `wallet.py` to identify the active student without errors. |
| **Current User Profile** | Removed `GET /me`. | Restored `GET /api/v1/auth/me`, returning user profile and real-time wallet balance. | Required by frontend account and dashboard pages. |

---

### C. Vendor Storefronts & Menus ([`backend/services/vendor_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/vendor_service.py) & [`backend/routes/vendors.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/vendors.py))

| Aspect | Before (`e9f6b1a`) | After Harmonization (`33ff56f`) | Impact / Reason |
|---|---|---|---|
| **Vendor Catalog** | Hardcoded 2 mock vendors: `[{'id': 1, 'name': 'Cafeteria'}, {'id': 2, 'name': 'Kilimanjaro'}]`. | Queries SQLite `Vendor` table, returning all 4 SRS §1.2 vendors: Pate, Strathmore Cafeteria, Spring Olive, Upesi. | Reconciled with SRS Module 2 and the actual database seed. |
| **Menu Endpoint** | Missing. No way to fetch menu items for a vendor. | Added `get_vendor_menu()` and route `GET /api/v1/vendors/<id>/menu` with optional `?dietary=` filtering. | Fulfills **FR-004** and **FR-005** (dietary inclusive options for Upesi). |

---

### D. Pickup Slot Allocation ([`backend/services/slot_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/slot_service.py) & [`backend/routes/slots.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/slots.py))

| Aspect | Before (`e9f6b1a`) | After Harmonization (`33ff56f`) | Impact / Reason |
|---|---|---|---|
| **Storage Mechanism** | In-memory dictionary: `slots = {}`. | Queries and updates the `PickupSlot` table in `campusbite.db`. | Ensures slot bookings persist and match database capacity constraints. |
| **Capacity Enforcement** | Naive echo: returned `{user_id, slot_id, amount}` with no capacity checks. | Enforces `booked_count < capacity`. Rejects full slots with a `ValueError` mapped to **HTTP 409 Conflict**. | Fulfills **FR-010** and **TC-SLOT-01** (Capacity-controlled pickup slots). |
| **Slot Listing** | Missing GET route. | Added `GET /api/v1/slots?vendor_id=<id>`, returning slot times, capacity, and `is_full` flags. | Enables frontend slot selector to display available time windows. |

---

### E. Financial Ledger & Wallet Updates ([`backend/services/ledger_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/ledger_service.py) & [`backend/routes/ledger.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/ledger.py))

| Aspect | Before (`e9f6b1a`) | After Harmonization (`33ff56f`) | Impact / Reason |
|---|---|---|---|
| **Storage Mechanism** | In-memory list: `ledger = []`. | SQLite `LedgerEntry` and `Wallet` tables. | Preserves append-only financial audit trail (SRS §3.4). |
| **Balance Invariant** | Did not touch user wallet balance. | Wrapped in `atomic_transaction()` (BEGIN IMMEDIATE); atomically increments `Wallet.cached_balance`. | Enforces **NFR-002**: `Wallet.cached_balance == SUM(LedgerEntry.amount)`. |

---

## 3. Test Suite Verification: 23 Passing (7 Failing) → 35/35 Passing

### Test Run on Francis's Commit (`e9f6b1a`):
```text
FAILED tests/test_routes.py::TestZonesRoutes::test_get_all_zones - 404 != 200
FAILED tests/test_routes.py::TestZonesRoutes::test_get_valid_drop_zones - 404 != 200
FAILED tests/test_routes.py::TestOrderFlowAndInvariants::test_quiet_zone_order_blocked_422 - 404 != 422
FAILED tests/test_routes.py::TestOrderFlowAndInvariants::test_full_slot_blocked_409 - 404 != 409
FAILED tests/test_routes.py::TestOrderFlowAndInvariants::test_successful_order_placement_and_escrow - 404 != 201
FAILED tests/test_routes.py::TestWalletRoutes::test_get_balance - 404 != 200
FAILED tests/test_routes.py::TestWalletRoutes::test_topup_wallet - 404 != 200
========================= 7 failed, 23 passed in 0.43s =========================
```

### Test Run After Harmonization (`33ff56f`):
```text
============================= test session starts ==============================
rootdir: /home/sirius67/Documents/projects/CampusBite
collected 35 items

tests/test_francis_routes.py::test_list_vendors PASSED                   [  2%]
tests/test_francis_routes.py::test_get_vendor_menu PASSED                [  5%]
tests/test_francis_routes.py::test_register_and_login_user PASSED        [  8%]
tests/test_francis_routes.py::test_slots_list_and_allocate PASSED        [ 11%]
tests/test_francis_routes.py::test_add_ledger_entry PASSED               [ 14%]
tests/test_placeholder.py::test_placeholder PASSED                       [ 17%]
tests/test_routes.py::TestZonesRoutes::test_get_all_zones PASSED         [ 20%]
tests/test_routes.py::TestZonesRoutes::test_get_valid_drop_zones PASSED  [ 22%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_quiet_zone_order_blocked_422 PASSED [ 25%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_full_slot_blocked_409 PASSED [ 28%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_successful_order_placement_and_escrow PASSED [ 31%]
tests/test_routes.py::TestWalletRoutes::test_get_balance PASSED          [ 34%]
tests/test_routes.py::TestWalletRoutes::test_topup_wallet PASSED         [ 37%]
tests/test_zones.py (22 zone tests) ......................               [100%]

============================== 35 passed in 0.51s ==============================
```

---

## 4. Summary of Files Changed in Harmonization

| File | Status | Description |
|---|---|---|
| [`backend/app.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/app.py) | Modified | Re-enabled all 7 blueprints, restored root `/` and static page router. |
| [`backend/services/auth_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/auth_service.py) | Modified | Backed registration/login with SQLite `User` and `Wallet` tables. |
| [`backend/routes/auth.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/auth.py) | Modified | Re-exposed `get_current_user_id()` and `GET /me`. |
| [`backend/services/vendor_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/vendor_service.py) | Modified | Queries real vendors and menu items from SQLite. |
| [`backend/routes/vendors.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/vendors.py) | Modified | Added `GET /<id>/menu` endpoint with dietary filtering. |
| [`backend/services/slot_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/slot_service.py) | Modified | Backed slot capacity & booking with SQLite `PickupSlot`. |
| [`backend/routes/slots.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/slots.py) | Modified | Added `GET /` to list slots by vendor. |
| [`backend/services/ledger_service.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/services/ledger_service.py) | Modified | Atomically updates `LedgerEntry` and `Wallet` in SQLite. |
| [`tests/test_francis_routes.py`](file:///home/sirius67/Documents/projects/CampusBite/tests/test_francis_routes.py) | Added | 5 new tests covering vendors, menu, auth, slots, and ledger. |
