# backend/services/fee_calculator.py
"""
FR-015 — Delivery fee calculator.

Fee schedule (from SRS §3.4 / config.py):
  Non-Reading Hub (internal) : KES 50   — Gazebos, Courtyards
  Non-Reading Hub (hostel)   : KES 100+ — Hostels

The fee is stored directly on the Zone record (Zone.delivery_fee).
This service centralises all fee logic so callers never hard-code amounts.
"""

from __future__ import annotations

from backend.models.delivery_model import Zone
from backend.config import Config


# Hostel zone keywords — zones whose names contain these words charge the hostel rate
_HOSTEL_KEYWORDS: frozenset[str] = frozenset({"hostel", "hall", "residence", "dorm"})


def calculate_delivery_fee(zone: Zone) -> int:
    """
    FR-015: Return the delivery fee (KES) for a given drop-off zone.

    Args:
        zone: A Zone dataclass instance (must be non_reading_hub).

    Returns:
        Delivery fee in KES.

    Raises:
        ValueError: If zone is a reading_hub (should have been caught by
                    zone_validator before reaching here).
    """
    if zone.is_reading_hub:
        raise ValueError(
            f"Zone '{zone.name}' is a Silent Reading Zone — delivery not permitted. "
            "This should have been rejected by zone_validator before fee calculation."
        )

    # Prefer the fee already stored on the zone record (set by admin at seed time)
    # but fall back to config defaults for safety.
    if zone.delivery_fee and zone.delivery_fee > 0:
        return zone.delivery_fee

    # Fallback: infer from zone name
    name_lower = zone.name.lower()
    if any(kw in name_lower for kw in _HOSTEL_KEYWORDS):
        return Config.DELIVERY_FEE_HOSTEL
    return Config.DELIVERY_FEE_INTERNAL


def fee_breakdown(zone: Zone) -> dict:
    """
    Return a human-readable fee breakdown dict for API responses.

    Example:
        {
            "zone_id": 3,
            "zone_name": "Gazebo A",
            "zone_type": "non_reading_hub",
            "delivery_fee_kes": 50,
            "fee_tier": "internal"
        }
    """
    fee = calculate_delivery_fee(zone)
    tier = "hostel" if fee >= Config.DELIVERY_FEE_HOSTEL else "internal"
    return {
        "zone_id": zone.zone_id,
        "zone_name": zone.name,
        "zone_type": zone.zone_type,
        "delivery_fee_kes": fee,
        "fee_tier": tier,
    }
