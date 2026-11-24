from flask import Blueprint, jsonify
from backend.services.vendor_service import get_all_vendors

vendors_bp = Blueprint('vendors', __name__)

@vendors_bp.route('', methods=['GET'])
def list_vendors():
    return jsonify(get_all_vendors()), 200
