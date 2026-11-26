# CampusBite — Proposed Minimal SRS Amendments (`docs/CampusBite SRS Final.pdf`)

**Purpose:** Keep the written Software Requirements Specification (`docs/CampusBite SRS Final.pdf`, v1.0, 16 Oct 2026) 100% aligned with the implemented prototype before proposing a PR branch against `main`. All changes stay strictly inside existing academic-term scope (§2.5) and simply formalize interactive pindrop mapping, SQLite prototyping, and cross-network demo access.

**Recommended Branch Name (per SRS §6.2 Traceability Governance Process):**
`feature/FR-012-FR-013-pindrop-map-and-public-tunnel`

---

## Summary of Proposed Minimal Amendments

| SRS Section | Current Wording (v1.0) | Proposed Minimal Update | Why It Helps |
|---|---|---|---|
| **§2.4 Operating Environment** | *"The database engine is PostgreSQL... Network connectivity is supported over the Strathmore University campus Wi-Fi network or commercial cellular data networks."* | Keep campus Wi-Fi + commercial cellular support explicit; add: *"For off-campus / cellular demo access, Flask honours reverse-proxy `X-Forwarded-*` headers (`ProxyFix`) over an HTTPS tunnel (`./scripts/start.sh --public`), using standard-library SQLite (`campusbite.db`) during prototype demonstrations with a portable relational schema for PostgreSQL."* | Reconciles SQLite prototyping (§2.5 Zero-Build-Chain Stack) with §2.4 and explains cross-Wi-Fi mobile testing. |
| **§3.1 `FR-012` (Permitted Non-Reading Delivery Hubs)** | Restricts delivery destinations to Non-Reading Hubs. | Append: *"Students may choose a hub either from the filtered dropdown or by dropping/dragging a pin on the interactive Leaflet.js campus map (`campus-map.js`), which snaps coordinates within 250 m of a valid Non-Reading Hub."* | Documents both 1-click checkout (`NFR-006`) and map pindrop selection using existing Leaflet.js (§2.1 / §3.3). |
| **§3.1 `FR-013` (Academic Quiet Zone Delivery Prohibition)** | Rejects deliveries to *"STC Library, Usual Library and Law Library, study cubicles, and computer labs."* | Standardize name `'STMB Library'` (matching seeded `Zone` table / `'Sir Thomas More Library'`) and append: *"Both the visible map (`vendors.html`) and checkout map (`Step 2`) render 40 m red Silent Reading Zone geofences; dropping a pin or selecting inside a geofence invokes `POST /api/v1/zones/validate` and surfaces the HTTP `422 Unprocessable Entity` rejection alert."* | Gives `HTTP 422` a direct, testable UI trigger while keeping invalid zones excluded from the dropdown. |
| **§3.4 `Vendor Entity`** | Lists 4 vendors (`Cafeteria, Pate, Spring Olive, Upesi`). | Update vendor list to include seeded 5th campus vendor (`Kilimanjaro`). | Aligns §3.4 entity text with `scripts/seed_db.py` (`vendor_id` 1–5). |
| **§3.1 `FR-025` (Admin Governance)** | Admin manages zone delivery fee & reading-hub status. | Append: *"Admins may also calibrate campus zone `(latitude, longitude)` coordinates via the RBAC-protected Admin Map Calibrator (`admin.html`, `PATCH /api/v1/admin/zones/<id>`, `sync-seed`)."* | Keeps Strathmore zone pins accurate under strict `@require_role("admin")` control (`NFR-004`). |
| **§5.2 `TC-ZONE-01` (Quiet Zone Prohibition Verification)** | *"Attempting to select 'Sir Thomas More Library' as a drop-off destination is disabled in the UI and rejected with HTTP 422 Unprocessable Entity by the backend."* | Update to: *"Silent Reading Zones ('STMB Library', 'Usual Library', 'Law Library', 'Study Cubicles', 'Computer Lab') are omitted from the fast-select checkout dropdown (`GET /api/v1/zones/valid`) and shaded red on the interactive Leaflet.js pindrop map; clicking or dropping a pin inside a 40 m quiet-zone geofence (or submitting `zone_id` / `drop_lat`, `drop_lng` to the backend) triggers `HTTP 422 Unprocessable Entity` with an inline alert."* | Accurately reflects both defensive dropdown filtering and interactive map testing of the `422` rule. |

---

## Items Deliberately Kept Out of Complex Scope (§2.5 Compliance)
- **No Node/npm/TypeScript build step:** Shared client modules (`campus-map.js`, `campus-checkout.js`) use vanilla ES5/ES6 + Leaflet 1.9.4 CDN (`NFR-008`).
- **No heavy WebSockets/Redis/Celery:** All tracking and map validation remain synchronous HTTP REST + 4-second polling (`FR-024`).
- **No paid Google Maps billing:** Leaflet.js + OpenStreetMap tiles + local Haversine geofencing in `backend/services/zone_validator.py` handle all spatial snap and rejection logic on the server.
