from flask import Blueprint, request, jsonify
from backend.services.slot_service import create_slot, allocate_slot

slots_bp = Blueprint('slots', __name__)

@slots_bp.route('', methods=['POST'])
def add_slot():
    data = request.get_json()
    slot = create_slot(data['slot_id'], data['capacity'])
    return jsonify(slot), 201

@slots_bp.route('/allocate', methods=['POST'])
def allocate():
    data = request.get_json()
    allocation = allocate_slot(data['user_id'], data['slot_id'], data['amount'])
    return jsonify(allocation), 201
