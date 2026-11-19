# tests/test_zones.py
"""
TC-ZONE-01 — Silent Reading Zone (SRZ) rejection
TC-ZONE-02 — Non-Reading Hub eligibility & fee logic

Requirement traceability:
  FR-012  Campus drop-off zone validation
  FR-013  SRZ rejection → HTTP 422
  FR-014  Non-Reading Hub eligibility
  FR-015  Delivery fee calculation
  BR-003  KES 50 for internal Non-Reading Hubs
  BR-004  KES 100+ for Hostel Non-Reading Hubs

Test isolation strategy:
  - Uses an in-memory SQLite database (":memory:") initialised fresh per test.
  - Monkeypatches backend.database._DB_PATH and backend.models.delivery_model
    so no test ever touches campusbite.db on disk.
  - Pure unit tests: no Flask app, no HTTP client needed for service-layer tests.
"""

from __future__ import annotations

import sqlite3
import sys
import types
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# ---------------------------------------------------------------------------
# Path bootstrap — allow running from project root: pytest tests/test_zones.py
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------------------
# In-memory DB fixture
# ---------------------------------------------------------------------------

ZONE_DDL = """
CREATE TABLE IF NOT EXISTS Zone (
    zone_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL UNIQUE,
    zone_type     TEXT    NOT NULL CHECK (zone_type IN ('reading_hub', 'non_reading_hub')),
    delivery_fee  INTEGER NOT NULL DEFAULT 50,
    latitude      REAL,
    longitude     REAL,
    description   TEXT
);
"""

SEED_ZONES = [
    # (name, zone_type, delivery_fee)
    ("STMB Library",         "reading_hub",     0),
    ("Cubicle Block A",      "reading_hub",     0),
    ("Computer Lab 3",       "reading_hub",     0),
    ("Gazebo A",             "non_reading_hub", 50),
    ("Main Courtyard",       "non_reading_hub", 50),
    ("Student Hostel North", "non_reading_hub", 100),
    ("Student Hostel South", "non_reading_hub", 120),
]


@pytest.fixture
def mem_db():
    """Fresh in-memory SQLite connection with Zone table seeded."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(ZONE_DDL)
    for name, ztype, fee in SEED_ZONES:
        conn.execute(
            "INSERT INTO Zone (name, zone_type, delivery_fee) VALUES (?,?,?)",
            (name, ztype, fee),
        )
    conn.commit()
    return conn


def _make_zone_getter(conn: sqlite3.Connection):
    """Return a get_zone_by_id function that queries the in-memory DB."""
    from backend.models.delivery_model import _row_to_zone

    def _get(zone_id: int):
        row = conn.execute(
            "SELECT * FROM Zone WHERE zone_id = ?", (zone_id,)
        ).fetchone()
        return _row_to_zone(row) if row else None

    return _get


def _make_hub_getter(conn: sqlite3.Connection):
    """Return a get_non_reading_hubs function backed by the in-memory DB."""
    from backend.models.delivery_model import _row_to_zone

    def _get():
        rows = conn.execute(
            "SELECT * FROM Zone WHERE zone_type = 'non_reading_hub' ORDER BY name"
        ).fetchall()
        return [_row_to_zone(r) for r in rows]

    return _get


# ===========================================================================
# TC-ZONE-01 — Silent Reading Zone MUST be rejected
# ===========================================================================

class TestTCZONE01_ReadingZoneRejection:
    """
    TC-ZONE-01: Attempting to set a Silent Reading Zone as a drop-off point
    must return a ZoneValidationError with http_status=422.
    """

    @pytest.mark.parametrize("zone_name,expected_id_offset", [
        ("STMB Library",    1),   # zone_id=1
        ("Cubicle Block A", 2),   # zone_id=2
        ("Computer Lab 3",  3),   # zone_id=3
    ])
    def test_reading_hub_returns_422(self, mem_db, zone_name, expected_id_offset):
        """TC-ZONE-01: Every reading_hub zone must yield http_status=422."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationError

        with (
            patch("backend.services.zone_validator.get_zone_by_id",
                  side_effect=_make_zone_getter(mem_db)),
        ):
            result = validate_drop_zone(expected_id_offset)

        assert isinstance(result, ZoneValidationError), (
            f"Expected ZoneValidationError for '{zone_name}', got {type(result)}"
        )
        assert result.http_status == 422, (
            f"Expected HTTP 422 for reading hub, got {result.http_status}"
        )
        assert result.zone is not None
        assert result.zone.zone_type == "reading_hub"
        assert "Silent Reading Zone" in result.reason

    def test_stmb_library_specific_message(self, mem_db):
        """TC-ZONE-01: Error message must reference SRZ and suggest alternatives."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationError

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            result = validate_drop_zone(1)   # STMB Library

        assert isinstance(result, ZoneValidationError)
        msg = result.reason.lower()
        assert "silent reading zone" in msg
        assert any(w in msg for w in ("gazebo", "hostel", "courtyard")), (
            "Error message must suggest valid alternatives."
        )

    def test_unknown_zone_returns_404(self, mem_db):
        """TC-ZONE-01: Non-existent zone_id must yield http_status=404."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationError

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            result = validate_drop_zone(9999)

        assert isinstance(result, ZoneValidationError)
        assert result.http_status == 404
        assert result.zone is None

    def test_is_reading_hub_true_for_srz(self, mem_db):
        """is_reading_hub() helper must return True for reading_hub zones."""
        from backend.services.zone_validator import is_reading_hub

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            assert is_reading_hub(1) is True   # STMB Library
            assert is_reading_hub(2) is True   # Cubicle Block A
            assert is_reading_hub(3) is True   # Computer Lab 3

    def test_is_reading_hub_conservative_on_missing(self, mem_db):
        """is_reading_hub() must return True (fail-safe) for unknown zone_id."""
        from backend.services.zone_validator import is_reading_hub

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            assert is_reading_hub(9999) is True


# ===========================================================================
# TC-ZONE-02 — Non-Reading Hub eligibility & fee structure
# ===========================================================================

class TestTCZONE02_NonReadingHubEligibility:
    """
    TC-ZONE-02: Non-Reading Hub zones must be approved for delivery,
    and the correct fee tier must be returned (KES 50 internal / KES 100+ hostel).
    """

    @pytest.mark.parametrize("zone_name,zone_id,expected_fee", [
        ("Gazebo A",             4, 50),
        ("Main Courtyard",       5, 50),
        ("Student Hostel North", 6, 100),
        ("Student Hostel South", 7, 120),
    ])
    def test_non_reading_hub_returns_ok(self, mem_db, zone_name, zone_id, expected_fee):
        """TC-ZONE-02: Non-Reading Hub zones must yield ZoneValidationOK."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationOK

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            result = validate_drop_zone(zone_id)

        assert isinstance(result, ZoneValidationOK), (
            f"Expected ZoneValidationOK for '{zone_name}', got {type(result).__name__}: "
            f"{getattr(result, 'reason', '')}"
        )
        assert result.zone.zone_type == "non_reading_hub"
        assert result.delivery_fee == expected_fee, (
            f"Expected fee KES {expected_fee} for '{zone_name}', got {result.delivery_fee}"
        )

    def test_internal_fee_is_50_kes(self, mem_db):
        """BR-003: Internal Non-Reading Hubs (Gazebos, Courtyards) charge KES 50."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationOK

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            gazebo = validate_drop_zone(4)   # Gazebo A — fee=50
            courtyard = validate_drop_zone(5)  # Main Courtyard — fee=50

        assert isinstance(gazebo, ZoneValidationOK)
        assert isinstance(courtyard, ZoneValidationOK)
        assert gazebo.delivery_fee == 50
        assert courtyard.delivery_fee == 50

    def test_hostel_fee_is_100_or_more(self, mem_db):
        """BR-004: Hostel Non-Reading Hubs must charge KES 100 or more."""
        from backend.services.zone_validator import validate_drop_zone, ZoneValidationOK
        from backend.config import Config

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            hostel_n = validate_drop_zone(6)  # Student Hostel North — fee=100
            hostel_s = validate_drop_zone(7)  # Student Hostel South — fee=120

        assert isinstance(hostel_n, ZoneValidationOK)
        assert isinstance(hostel_s, ZoneValidationOK)
        assert hostel_n.delivery_fee >= Config.DELIVERY_FEE_HOSTEL
        assert hostel_s.delivery_fee >= Config.DELIVERY_FEE_HOSTEL

    def test_is_reading_hub_false_for_hubs(self, mem_db):
        """is_reading_hub() must return False for non_reading_hub zones."""
        from backend.services.zone_validator import is_reading_hub

        with patch("backend.services.zone_validator.get_zone_by_id",
                   side_effect=_make_zone_getter(mem_db)):
            assert is_reading_hub(4) is False   # Gazebo A
            assert is_reading_hub(5) is False   # Main Courtyard
            assert is_reading_hub(6) is False   # Hostel North

    def test_valid_drop_zones_excludes_reading_hubs(self, mem_db):
        """get_valid_drop_zones_with_fees() must only return non_reading_hub zones."""
        from backend.services.zone_validator import get_valid_drop_zones_with_fees

        # get_non_reading_hubs is imported inside the function body, so patch at source
        with patch(
            "backend.models.delivery_model.get_non_reading_hubs",
            side_effect=_make_hub_getter(mem_db),
        ):
            zones = get_valid_drop_zones_with_fees()

        names = [z["name"] for z in zones]
        # Must include all hubs
        assert "Gazebo A" in names
        assert "Main Courtyard" in names
        assert "Student Hostel North" in names
        # Must exclude all reading hubs
        assert "STMB Library" not in names
        assert "Cubicle Block A" not in names
        assert "Computer Lab 3" not in names
        # Every entry must have a positive fee
        for z in zones:
            assert z["delivery_fee_kes"] > 0, (
                f"Zone '{z['name']}' has zero/negative fee: {z['delivery_fee_kes']}"
            )


# ===========================================================================
# fee_calculator unit tests
# ===========================================================================

class TestFeeCalculator:
    """Direct unit tests for fee_calculator.calculate_delivery_fee()."""

    def _make_zone(self, zone_type: str, delivery_fee: int, name: str = "Test Zone"):
        from backend.models.delivery_model import Zone
        return Zone(
            zone_id=1, name=name, zone_type=zone_type,
            delivery_fee=delivery_fee, latitude=None, longitude=None, description=None
        )

    def test_reading_hub_raises_value_error(self):
        """fee_calculator must raise ValueError for reading_hub zones."""
        from backend.services.fee_calculator import calculate_delivery_fee
        zone = self._make_zone("reading_hub", 0, "STMB Library")
        with pytest.raises(ValueError, match="Silent Reading Zone"):
            calculate_delivery_fee(zone)

    def test_internal_hub_returns_stored_fee(self):
        """Non-reading hub returns its stored delivery_fee if > 0."""
        from backend.services.fee_calculator import calculate_delivery_fee
        zone = self._make_zone("non_reading_hub", 50, "Gazebo A")
        assert calculate_delivery_fee(zone) == 50

    def test_hostel_returns_stored_fee(self):
        from backend.services.fee_calculator import calculate_delivery_fee
        zone = self._make_zone("non_reading_hub", 120, "Student Hostel South")
        assert calculate_delivery_fee(zone) == 120

    def test_zero_stored_fee_falls_back_to_config_internal(self):
        """If stored fee is 0, falls back to Config.DELIVERY_FEE_INTERNAL."""
        from backend.services.fee_calculator import calculate_delivery_fee
        from backend.config import Config
        zone = self._make_zone("non_reading_hub", 0, "Gazebo B")
        assert calculate_delivery_fee(zone) == Config.DELIVERY_FEE_INTERNAL

    def test_zero_stored_fee_hostel_name_falls_back_to_hostel_rate(self):
        """If stored fee is 0 and name contains 'hostel', returns DELIVERY_FEE_HOSTEL."""
        from backend.services.fee_calculator import calculate_delivery_fee
        from backend.config import Config
        zone = self._make_zone("non_reading_hub", 0, "East Hostel")
        assert calculate_delivery_fee(zone) == Config.DELIVERY_FEE_HOSTEL

    def test_fee_breakdown_includes_tier(self):
        from backend.services.fee_calculator import fee_breakdown
        zone = self._make_zone("non_reading_hub", 50, "Gazebo A")
        result = fee_breakdown(zone)
        assert result["fee_tier"] == "internal"
        assert result["delivery_fee_kes"] == 50

    def test_fee_breakdown_hostel_tier(self):
        from backend.services.fee_calculator import fee_breakdown
        zone = self._make_zone("non_reading_hub", 100, "North Hostel")
        result = fee_breakdown(zone)
        assert result["fee_tier"] == "hostel"
        assert result["delivery_fee_kes"] == 100
