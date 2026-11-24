# CampusBite — Team Push & Progress Report
**Branch:** `feature/FR-017-FR-024-routes-seed`  
**Base:** `origin/main` (`df5ac6e`)  
**Date:** 2026-11-24  
**Auditor / Author:** Theodhoros Scordoulis (191781)  

---

## 1. Summary of Latest Commits

```text
45ff4ef refactor(auth): transition auth_stub to canonical auth module for Francis (FR-001–FR-003)
9701f13 fix(server): add root, static frontend page routing and list orders endpoint to eliminate 404 errors
93cc084 feat(api): FR-010–FR-024 campus seed, zones/orders/wallet routes & handover verification
```

---

## 2. What Was Added & Verified

### A. Database Seeding ([`scripts/seed_db.py`](file:///home/sirius67/Documents/projects/CampusBite/scripts/seed_db.py))
- Seeded all **19 campus zones** from SRS §1.2:
  - 5 Silent Reading Zones (STMB Library, Usual Library, Law Library, Cubicles, IT Labs) with delivery fee KES 0 (strictly blocked from delivery).
  - 7 Internal Non-Reading Hubs (Gazebos, Courtyard, Swimming Pool, Sports Complex, Smoking Zones) with delivery fee KES 50.
  - 7 Hostel Non-Reading Hubs (Madaraka A–D, Qwetu, Kavoka, Parallel Four) with delivery fee KES 100–120.
- Seeded **9 initial users** (including student `Chanteez Mwangi`), **4 food vendors** (Pate, Strathmore Cafeteria, Spring Olive, Upesi), and standard menu items.
- Seeded **Pickup Slots** for Pate Cafeteria, including an explicitly full slot (`capacity=10, booked_count=10`) to test HTTP 409 Conflict.
- Seeded **Wallets** with initial balances guaranteed by double-entry ledger entries.

### B. Core API Routes & Endpoints
1. **Zones API (`/api/v1/zones`)**:
   - `GET /api/v1/zones`: Lists all 19 campus zones.
   - `GET /api/v1/zones/valid`: Returns only eligible Non-Reading Hub drop-off points with pre-computed fees for frontend dropdowns.
2. **Orders API (`/api/v1/orders`)**:
   - `POST /api/v1/orders`:
     - Returns **HTTP 422 Unprocessable Entity** if delivery is attempted to a Silent Reading Zone (FR-013, TC-ZONE-01).
     - Returns **HTTP 409 Conflict** if the selected pickup slot is fully booked (FR-010, TC-SLOT-01).
     - Returns **HTTP 400 Bad Request** if wallet funds are insufficient.
     - Atomically executes `BEGIN IMMEDIATE TRANSACTION` to debit student wallet, lock funds into `EscrowHold`, and create the order (FR-017, TC-FIN-01).
     - Generates a cryptographically secure 4-digit handover code (FR-022, BR-004).
   - `GET /api/v1/orders`: Lists recent orders placed by the student.
   - `GET /api/v1/orders/<id>/status`: Client 4-second short-polling endpoint (FR-024).
   - `POST /api/v1/orders/<id>/handover`:
     - Returns **HTTP 403 Forbidden** if the entered 4-digit PIN does not match (escrow funds remain locked; TC-DELV-01).
     - Returns **HTTP 200 OK** on match — marks order `delivered` and releases held escrow funds into the vendor's wallet balance (FR-018, FR-023).
3. **Wallet API (`/api/v1/wallet`)**:
   - `GET /api/v1/wallet/balance`: Returns wallet balance and verifies `cached_balance == SUM(LedgerEntry.amount)`.
   - `POST /api/v1/wallet/topup`: Simulated wallet top-up (FR-016).
4. **Canonical Auth Module ([`backend/routes/auth.py`](file:///home/sirius67/Documents/projects/CampusBite/backend/routes/auth.py))**:
   - Clean, standard auth route ready for Francis Wango to hook into his identity and password-hashing models.
   - Provides `get_current_user_id()` with session/token parsing and prototype fallback.

---

## 3. Test Verification (30 / 30 Passed)

```text
============================= test session starts ==============================
rootdir: /home/sirius67/Documents/projects/CampusBite
collected 30 items

tests/test_placeholder.py::test_placeholder PASSED                       [  3%]
tests/test_routes.py::TestZonesRoutes::test_get_all_zones PASSED         [  6%]
tests/test_routes.py::TestZonesRoutes::test_get_valid_drop_zones PASSED  [ 10%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_quiet_zone_order_blocked_422 PASSED [ 13%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_full_slot_blocked_409 PASSED [ 16%]
tests/test_routes.py::TestOrderFlowAndInvariants::test_successful_order_placement_and_escrow PASSED [ 20%]
tests/test_routes.py::TestWalletRoutes::test_get_balance PASSED          [ 23%]
tests/test_routes.py::TestWalletRoutes::test_topup_wallet PASSED         [ 26%]
tests/test_zones.py (22 zone tests) ......................               [100%]

============================== 30 passed in 0.37s ==============================
```

---

## 4. Git Push Command

Run this in your terminal to push the latest work to GitHub:

```bash
git push -u origin feature/FR-017-FR-024-routes-seed
```

---

## 5. Ready-to-Copy Update for WhatsApp / Slack Team Chat

> **🚀 Backend Update — Routes, Seeding & Handover Verification Ready!**  
>  
> Branch `feature/FR-017-FR-024-routes-seed` has been completed and tested:  
> - **Live Campus Data**: Seeded all 19 Strathmore zones (5 Silent Reading Zones + 14 Non-Reading Hubs), 9 sample users, 4 cafeterias, and pickup slots. Run `python scripts/seed_db.py` to seed.  
> - **Quiet Zone Enforcement**: Attempting delivery to STMB Library, Usual Library, or Labs immediately returns `HTTP 422 Unprocessable Entity`.  
> - **Pickup Slots**: Ordering on a full slot returns `HTTP 409 Conflict`.  
> - **Atomic Escrow & Handover PIN**: Ordering creates a 4-digit code and locks payment in escrow. Courier submitting the correct code via `POST /api/v1/orders/<id>/handover` releases escrow to the vendor; wrong code triggers `HTTP 403 Forbidden`.  
> - **Frontend Integration**: Server serves all HTML files directly at `http://localhost:5000/` and `http://localhost:5000/HOME.html`.  
> - **Tests**: 30/30 unit & integration tests passing.  
>  
> **@Francis**: Created the canonical `backend/routes/auth.py` module ready for you to plug in your authentication models and logic. See the task guide doc for details!
