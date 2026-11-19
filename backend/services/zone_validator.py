# backend/services/zone_validator.py
"""
FR-012 – FR-014 / TC-ZONE-01, TC-ZONE-02 — Zone validation service.

Business rules:
  TC-ZONE-01: Delivery to a Silent Reading Zone (zone_type='reading_hub')
              MUST be rejected with HTTP 422 Unprocessable Entity.
              Covered zones: STMB Library, all cubicles, labs, reading rooms.

  TC-ZONE-02: Valid drop-off zones MUST be Non-Reading Hubs
              (zone_type='non_reading_hub'): Gazebos, Hostels, Courtyards.
              Fee is zone-specific (KES 50 internal / KES 100+ hostels).

This module is a pure service layer — it never imports Flask directly.
HTTP status code semantics are enforced at the controller layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from backend.models.delivery_model import Zone, get_zone_by_id
from backend.services.fee_calculator import calculate_delivery_fee


# ---------------------------------------------------------------------------
# Result types — keep controller code declarative
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ZoneValidationOK:
    """Returned when a zone is valid for delivery."""
    zone: Zone
    delivery_fee: int               # KES


@dataclass(frozen=True)
class ZoneValidationError:
    """Returned when delivery to this zone is not permitted."""
    zone: Optional[Zone]            # None if zone_id not found
    reason: str
    http_status: int                # 404 (not found) | 422 (reading hub)


ZoneValidationResult = ZoneValidationOK | ZoneValidationError


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_drop_zone(zone_id: int) -> ZoneValidationResult:
    """
    FR-012 / TC-ZONE-01 / TC-ZONE-02:
    Validate that a drop-off zone_id is eligible to receive a delivery.

    Returns:
        ZoneValidationOK  — zone is a non_reading_hub; delivery_fee included.
        ZoneValidationError — zone is a reading_hub (http_status=422)
                               or zone_id not found (http_status=404).

    Usage in controller:
        result = validate_drop_zone(zone_id)
        if isinstance(result, ZoneValidationError):
            return jsonify({"error": result.reason}), result.http_status
        fee = result.delivery_fee
    """
    zone = get_zone_by_id(zone_id)

    # --- TC-ZONE-01: zone not found ---
    if zone is None:
        return ZoneValidationError(
            zone=None,
            reason=f"Zone ID {zone_id} does not exist.",
            http_status=404,
        )

    # --- TC-ZONE-01: Silent Reading Zone rejection → HTTP 422 ---
    if zone.is_reading_hub:
        return ZoneValidationError(
            zone=zone,
            reason=(
                f"'{zone.name}' is a Silent Reading Zone. "
                "Deliveries to libraries, cubicles, and labs are not permitted. "
                "Please choose a Gazebo, Hostel, or Courtyard."
            ),
            http_status=422,
        )

    # --- TC-ZONE-02: Non-Reading Hub — calculate fee and approve ---
    fee = calculate_delivery_fee(zone)
    return ZoneValidationOK(zone=zone, delivery_fee=fee)


def is_reading_hub(zone_id: int) -> bool:
    """
    Quick boolean check used by order placement to gate zone selection.
    Returns True if the zone is a Silent Reading Zone.
    Returns True (conservative fail-safe) if zone_id is not found.
    """
    zone = get_zone_by_id(zone_id)
    if zone is None:
        return True     # unknown zone → treat as restricted
    return zone.is_reading_hub


def get_valid_drop_zones_with_fees() -> list[dict]:
    """
    Return all non_reading_hub zones with their delivery fees.
    Used by the order placement UI to populate the drop-off picker.
    """
    from backend.models.delivery_model import get_non_reading_hubs
    hubs = get_non_reading_hubs()
    return [
        {
            "zone_id": z.zone_id,
            "name": z.name,
            "delivery_fee_kes": calculate_delivery_fee(z),
            "latitude": z.latitude,
            "longitude": z.longitude,
        }
        for z in hubs
    ]
