from flask import Blueprint, request, jsonify
from backend.services.ledger_service import create_ledger_entry

ledger_bp = Blueprint('ledger', __name__)

@ledger_bp.route('', methods=['POST'])
def add_ledger():
    data = request.get_json()
    entry = create_ledger_entry(
        user_id=data['user_id'],
        slot_id=data.get('slot_id'),
        amount=data['amount']
    )
    return jsonify(entry), 201
