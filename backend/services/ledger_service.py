ledger = []
next_entry = 1

def create_ledger_entry(user_id, slot_id=None, amount=0):
    global next_entry
    entry = {
        'entry_id': next_entry,
        'user_id': user_id,
        'slot_id': slot_id,
        'amount': amount,
        'entry_type': 'TOPUP' if amount > 0 else 'DEBIT_ESCROW',
    }
    ledger.append(entry)
    next_entry += 1
    return entry
