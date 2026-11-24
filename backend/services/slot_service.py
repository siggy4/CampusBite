slots = {}

def create_slot(slot_id, capacity):
    slots[slot_id] = {'slot_id': slot_id, 'capacity': capacity}
    return slots[slot_id]

def allocate_slot(user_id, slot_id, amount):
    if slot_id not in slots:
        raise ValueError('Slot does not exist')
    # Very naive – just echo back
    return {'user_id': user_id, 'slot_id': slot_id, 'amount': amount}
