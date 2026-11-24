users = {}
next_id = 1

def register_user(email, password):
    global next_id
    if email in users:
        raise ValueError('User already exists')
    user = {'id': next_id, 'email': email, 'password': password}
    users[email] = user
    next_id += 1
    return user

def login_user(email, password):
    user = users.get(email)
    if not user or user['password'] != password:
        raise ValueError('Invalid credentials')
    # dummy token
    return f'token-{user["id"]}'
