# backend/routes/zones.py
"""
CampusBite Zones API Endpoints.

SRS Traceability:
  FR-012 (Permitted Non-Reading Delivery Hubs)
  FR-013 (Academic Quiet Zone Delivery Prohibition)
  FR-014 (Dynamic Delivery Fee Engine)
  TC-ZONE-01 & TC-ZONE-02
"""

from flask import Blueprint, jsonify, request
from backend.models.delivery_model import get_all_zones, get_zone_by_id
from backend.services.zone_validator import (
    CAMPUS_HUB_RADIUS_M,
    QUIET_ZONE_RADIUS_M,
    ZoneValidationError,
    get_valid_drop_zones_with_fees,
    validate_drop_zone,
    validate_pin_coordinates,
)

zones_bp = Blueprint("zones", __name__)


@zones_bp.get("")
def list_zones():
    """
    FR-012: List all campus zones with geofence radius metadata for Leaflet.js map rendering.
    Allows query parameter ?type=non_reading_hub or ?type=reading_hub.
    """
    zone_type_filter = request.args.get("type", "").strip().lower()
    zones = get_all_zones()

    if zone_type_filter:
        zones = [z for z in zones if z.zone_type == zone_type_filter]

    return jsonify([
        {
            "zone_id": z.zone_id,
            "name": z.name,
            "zone_type": z.zone_type,
            "is_reading_hub": z.is_reading_hub,
            "delivery_fee": z.delivery_fee,
            "latitude": z.latitude,
            "longitude": z.longitude,
            "geofence_radius_m": QUIET_ZONE_RADIUS_M if z.is_reading_hub else 50.0,
            "max_hub_snap_m": CAMPUS_HUB_RADIUS_M if z.is_non_reading_hub else None,
            "description": z.description,
        }
        for z in zones
    ]), 200


@zones_bp.get("/valid")
def list_valid_drop_zones():
    """
    FR-012 / FR-014: Return only valid Non-Reading Hubs with calculated fees.
    Directly used by frontend order checkout drop-down.
    """
    valid_zones = get_valid_drop_zones_with_fees()
    return jsonify(valid_zones), 200


@zones_bp.get("/<int:zone_id>")
def get_zone_detail(zone_id: int):
    """Fetch details and delivery eligibility for a specific zone."""
    zone = get_zone_by_id(zone_id)
    if not zone:
        return jsonify({"error": f"Zone {zone_id} not found"}), 404

    validation = validate_drop_zone(zone_id)
    is_eligible = not isinstance(validation, ZoneValidationError)

    return jsonify({
        "zone_id": zone.zone_id,
        "name": zone.name,
        "zone_type": zone.zone_type,
        "is_eligible_for_delivery": is_eligible,
        "delivery_fee": zone.delivery_fee,
        "latitude": zone.latitude,
        "longitude": zone.longitude,
        "description": zone.description,
    }), 200


@zones_bp.post("/validate")
def validate_zone_selection():
    """
    FR-012 / FR-013 / TC-ZONE-01:
    Validates either a discrete zone_id OR an arbitrary map pindrop (lat, lng).
    Returns HTTP 422 Unprocessable Entity when a Silent Reading Zone or out-of-bounds
    coordinate is picked, or HTTP 200 with resolved hub & delivery fee when valid.
    """
    data = request.get_json(silent=True) or {}
    zone_id = data.get("zone_id")
    lat = data.get("lat")
    lng = data.get("lng")

    if zone_id is not None:
        result = validate_drop_zone(int(zone_id))
    elif lat is not None and lng is not None:
        try:
            result = validate_pin_coordinates(float(lat), float(lng))
        except (TypeError, ValueError):
            return jsonify({"error": "lat and lng must be valid numbers"}), 400
    else:
        return jsonify({"error": "zone_id or (lat, lng) coordinates are required"}), 400

    if isinstance(result, ZoneValidationError):
        return jsonify({
            "valid": False,
            "zone_id": result.zone.zone_id if result.zone else zone_id,
            "zone_name": result.zone.name if result.zone else None,
            "zone_type": result.zone.zone_type if result.zone else None,
            "error": result.reason,
        }), result.http_status

    return jsonify({
        "valid": True,
        "zone_id": result.zone.zone_id,
        "name": result.zone.name,
        "zone_type": result.zone.zone_type,
        "delivery_fee": result.delivery_fee,
        "latitude": result.zone.latitude,
        "longitude": result.zone.longitude,
    }), 200
