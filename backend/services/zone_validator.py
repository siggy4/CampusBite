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

import math
from dataclasses import dataclass
from typing import Optional

from backend.models.delivery_model import Zone, get_all_zones, get_zone_by_id
from backend.services.fee_calculator import calculate_delivery_fee


QUIET_ZONE_RADIUS_M = 40.0
CAMPUS_HUB_RADIUS_M = 250.0


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two (lat, lng) points in meters."""
    earth_radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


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


def validate_pin_coordinates(lat: float, lng: float) -> ZoneValidationResult:
    """
    FR-012 / FR-013 / TC-ZONE-01:
    Resolve a map pindrop (lat, lng) against campus geofences.

    1. Check all Silent Reading Zones first (strict 40m quiet-zone geofence).
       If the pin lands inside any reading_hub geofence, reject with HTTP 422.
    2. Find the nearest Non-Reading Hub within CAMPUS_HUB_RADIUS_M (250m).
       If found, approve with that hub's delivery fee.
    3. Otherwise reject with HTTP 422 (outside delivery campus boundaries).
    """
    zones = [z for z in get_all_zones() if z.latitude is not None and z.longitude is not None]
    if not zones:
        return ZoneValidationError(
            zone=None,
            reason="No campus zones with coordinates are configured.",
            http_status=404,
        )

    # 1. Strict Quiet Zone Geofence Check (BR-003)
    nearest_quiet: Optional[tuple[float, Zone]] = None
    for z in zones:
        if z.is_reading_hub:
            dist = _haversine_meters(lat, lng, z.latitude, z.longitude)
            if dist <= QUIET_ZONE_RADIUS_M:
                if nearest_quiet is None or dist < nearest_quiet[0]:
                    nearest_quiet = (dist, z)

    if nearest_quiet is not None:
        dist, quiet_zone = nearest_quiet
        return ZoneValidationError(
            zone=quiet_zone,
            reason=(
                f"Pin dropped inside Silent Reading Zone '{quiet_zone.name}' "
                f"({int(round(dist))}m from center). Deliveries to libraries, cubicles, "
                "and labs are prohibited. Drop your pin on a Gazebo, Courtyard, or Hostel."
            ),
            http_status=422,
        )

    # 2. Snap to Nearest Valid Non-Reading Hub
    nearest_hub: Optional[tuple[float, Zone]] = None
    for z in zones:
        if z.is_non_reading_hub:
            dist = _haversine_meters(lat, lng, z.latitude, z.longitude)
            if nearest_hub is None or dist < nearest_hub[0]:
                nearest_hub = (dist, z)

    if nearest_hub is not None and nearest_hub[0] <= CAMPUS_HUB_RADIUS_M:
        _, hub = nearest_hub
        return ZoneValidationOK(zone=hub, delivery_fee=calculate_delivery_fee(hub))

    dist_msg = f" ({int(round(nearest_hub[0]))}m from nearest hub)" if nearest_hub else ""
    return ZoneValidationError(
        zone=None,
        reason=(
            f"Pin dropped outside CampusBite delivery boundaries{dist_msg}. "
            "Move the pin closer to Strathmore campus or a Madaraka Hostel."
        ),
        http_status=422,
    )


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
