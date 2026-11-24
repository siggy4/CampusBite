# CampusBite — Backend Task & Implementation Guide for Francis Wango
**Assignee:** Francis Wango (Student ID: 165685)  
**Partner:** Theodhoros Scordoulis (Student ID: 191781)  
**SRS Reference:** Version 1.0 (Modules 1, 2, and 3)  
**Standard:** IEEE Std 830-1998 / ISO/IEC/IEEE 29148:2018  

---

## 1. Domain Separation Overview

Per Section 1 of the CampusBite Team Delegation Framework:

| Developer | Primary Responsibility | Assigned SRS Modules |
|---|---|---|
| **Francis Wango** (165685) | Customer identity validation, vendor storefronts, menu catalogs, and kitchen pickup slot reservations | **Module 1 (FR-001 – FR-003)**<br>**Module 2 (FR-004 – FR-007)**<br>**Module 3 (FR-008 – FR-011)** |
| **Theodhoros Scordoulis** (191781) | Campus drop-off validation, distance pricing, double-entry escrow ledger, and courier dispatch lifecycle | **Module 4 (FR-012 – FR-014)**<br>**Module 5 (FR-015 – FR-019)**<br>**Module 6 (FR-020 – FR-024)**<br>**Module 7 (FR-025 – FR-026)** |

---

## 2. What Has Already Been Built (Ready for You to Use)

You do **not** need to build the database connection, transaction handling, or schema from scratch. The following are already tested and working:

1. **Database Schema & Seeding**:
   - `scripts/init_db.py` creates all 10 core tables: `User`, `Vendor`, `MenuItem`, `PickupSlot`, `OrderRecord`, `OrderItem`, `Delivery`, `Zone`, `Wallet`, `LedgerEntry`, `EscrowHold`.
   - `scripts/seed_db.py` populates standard test vendors (Pate, Strathmore, Spring Olive, Upesi), users, menus, and slots.
   - Run: `PYTHONPATH=. .venv/bin/python scripts/seed_db.py` to seed at any time.

2. **Connection & Transaction Management (`backend/database.py`)**:
   - `get_db()`: Context manager for read queries, yields connection with `sqlite3.Row` dict access and `PRAGMA foreign_keys = ON`.
   - `atomic_transaction()`: Context manager issuing `BEGIN IMMEDIATE TRANSACTION;` for write safety.

3. **API Contracts (`docs/api_spec.yaml`)**:
   - Complete OpenAPI 3.1 definitions for User, Vendor, MenuItem, and PickupSlot schemas.

4. **Canonical Auth Entry Point (`backend/routes/auth.py`)**:
   - The file is set up and mounted at `/api/v1/auth`.
   - Exports `get_current_user_id()`, which other routes (`orders.py`, `wallet.py`) call to identify the logged-in student. You only need to plug your authentication verification into it!

---

## 3. Your Tasks by SRS Module

### Module 1: Customer Identity & Access Control (FR-001 – FR-003)

| Req ID | Requirement Summary | What You Need to Implement |
|---|---|---|
| **FR-001** | **Mock University Authentication**: Authenticate users via mock university identity provider accepting student IDs and institutional emails (`@strathmore.edu`). Accept any password during prototype evaluation. | In `backend/routes/auth.py` (or `backend/services/auth_service.py`):<br>- Verify email belongs to institutional domain or seeded `User` table.<br>- Hash password or accept test password.<br>- Return session token and user ID. |
| **FR-002** | **Session & Role Enforcement**: Issue signed session token, enforce Role-Based Access Control (RBAC) across `student`, `rider`, `vendor_admin`, `admin`. | Implement a simple decorator `@require_role('student')` in `backend/services/auth_service.py` that inspects `session['role']` or token and returns `HTTP 403` if unauthorized. |
| **FR-003** | **Role Mapping**: Assign `student` role by default upon registration, with vendor/rider privileges granted through administrative seeding. | Registration endpoint `POST /api/v1/auth/register` defaulting `role = 'student'`. |

**Target Files to Create/Update:**
- `backend/routes/auth.py`
- `backend/services/auth_service.py`
- `backend/models/user_model.py`
- `tests/test_auth.py`

---

### Module 2: Multi-Vendor Catalog & Dietary Inclusivity (FR-004 – FR-007)

| Req ID | Requirement Summary | What You Need to Implement |
|---|---|---|
| **FR-004** | **Multi-Vendor Catalogs**: Maintain separate, distinct menu catalogs for the Student Center food vendors (Strathmore Cafeteria, Pate, Spring Olive, Upesi, Auditorium Cafe, Kilimanjaro). | `GET /api/v1/vendors`: Returns list of open vendors.<br>`GET /api/v1/vendors/<vendor_id>/menu`: Returns menu items filtered by `vendor_id`. |
| **FR-005** | **Dietary Filtering**: Enforce dietary categorization for items, explicitly tagging vegetarian, vegan, and lactose-free options (especially Upesi). | Filter query `GET /api/v1/vendors/<vendor_id>/menu?dietary=vegan` inspecting `MenuItem.category`. |
| **FR-006** | **Live Vendor Inventory Management**: Allow authenticated vendors to update item pricing, modify preparation time, and toggle availability. | `PATCH /api/v1/vendors/<vendor_id>/menu/<item_id>`: Updates `price`, `is_available` in `MenuItem` table. |
| **FR-007** | **Automatic Out-of-Stock Suppression**: Automatically grey out or filter items when `is_available == 0`. | Customer menu endpoint should exclude or flag items where `is_available == 0`. |

**Target Files to Create/Update:**
- `backend/routes/vendors.py` (Blueprint mounted at `/api/v1/vendors`)
- `backend/services/catalog_service.py`
- `backend/models/vendor_model.py`
- `tests/test_vendors.py`

---

### Module 3: Pre-Ordering and Capacity-Controlled Slots (FR-008 – FR-011)

| Req ID | Requirement Summary | Notes / What You Need to Implement |
|---|---|---|
| **FR-008** | **Single-Vendor Cart Enforcement**: Restrict each customer order to items originating from a single vendor per transaction. | Validation in `backend/routes/orders.py` already checks that all `item_id`s belong to the selected `vendor_id`. |
| **FR-009** | **Fulfillment Selection**: Allow customers to choose between (a) Self-Pickup at counter, or (b) Courier Delivery. | Support orders without `drop_zone_id` (Self-Pickup, delivery fee = 0). |
| **FR-010** | **Capacity-Controlled Pickup Slots**: Require selection of a 10-minute pickup slot. If slot capacity is reached (`booked_count >= capacity`), disable slot and return **HTTP 409 Conflict**. | Route `GET /api/v1/vendors/<vendor_id>/slots`: Lists slots with capacity and availability.<br>*(Note: Order placement check returning 409 is already implemented in `orders.py`)*. |
| **FR-011** | **Advance Pre-Ordering**: Allow customers to schedule orders up to 6 hours in advance. | Store `slot_time` on the order and set initial status to `scheduled` or `confirmed`. |

**Target Files to Create/Update:**
- `backend/routes/slots.py` (or inside `vendors.py`)
- `backend/services/slot_allocator.py`
- `tests/test_slots.py`

---

## 4. Quick-Start Guide for Francis

1. **Pull the latest branch**:
   ```bash
   git fetch origin
   git checkout -b feature/FR-001-FR-011-auth-catalog origin/main
   ```

2. **Run existing tests to make sure your local environment is clean**:
   ```bash
   PYTHONPATH=. .venv/bin/python -m pytest tests/ -v
   # All 30 tests should pass!
   ```

3. **Start with the Vendor Catalog (`backend/routes/vendors.py`)**:
   - Create `backend/routes/vendors.py` with `vendors_bp = Blueprint("vendors", __name__)`.
   - Register it in `backend/app.py`: `app.register_blueprint(vendors_bp, url_prefix="/api/v1/vendors")`.
   - Implement `GET /` (list vendors) and `GET /<vendor_id>/menu` (list menu items).

4. **Coordinate on `get_current_user_id()`**:
   - As you build `backend/routes/auth.py`, keep the `get_current_user_id()` function signature intact so `backend/routes/orders.py` and `backend/routes/wallet.py` continue to work seamlessly!
