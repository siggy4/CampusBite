# backend/routes/vendors.py
"""
CampusBite Vendor Storefront & Menu API Endpoints.

SRS Traceability:
  FR-004 (Multi-Vendor Catalogs): Strathmore Cafeteria, Pate, Spring Olive, Upesi
  FR-005 (Dietary Filtering): Tagging vegetarian, vegan, lactose-free
"""

from flask import Blueprint, jsonify, request
from backend.services.vendor_service import get_all_vendors, get_vendor_by_id, get_vendor_menu

vendors_bp = Blueprint("vendors", __name__)


@vendors_bp.route("", methods=["GET"])
def list_vendors():
    """FR-004: List all available food vendors."""
    return jsonify(get_all_vendors()), 200


@vendors_bp.route("/<int:vendor_id>", methods=["GET"])
def get_vendor(vendor_id: int):
    """Fetch details of a single vendor."""
    vendor = get_vendor_by_id(vendor_id)
    if not vendor:
        return jsonify({"error": f"Vendor {vendor_id} not found"}), 404
    return jsonify(vendor), 200


@vendors_bp.route("/<int:vendor_id>/menu", methods=["GET"])
def list_menu_items(vendor_id: int):
    """FR-004 / FR-005: List menu items for a vendor, with optional dietary filter."""
    dietary = request.args.get("dietary")
    items = get_vendor_menu(vendor_id, dietary=dietary)
    return jsonify(items), 200
