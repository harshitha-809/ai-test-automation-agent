# samples/buggy_calculator.py
# -------------------------------------------------------
# Sample input file — intentionally contains multiple bugs
# across different severity levels for demo purposes.
# Run: python main.py --file samples/buggy_calculator.py
# -------------------------------------------------------


def calculate_average(numbers):
    # BUG: ZeroDivisionError when numbers is empty
    total = 0
    for n in numbers:
        total += n
    return total / len(numbers)


def find_user(users, user_id):
    # BUG: No return value when user not found (returns None implicitly)
    # BUG: No validation of user_id type — SQL injection risk if used in query
    for user in users:
        if user['id'] == user_id:
            return user


def read_config(filename):
    # BUG: File handle is never closed — resource leak
    f = open(filename)
    return f.read()


def parse_age(value):
    # BUG: No exception handling — crashes on non-numeric input
    return int(value)


def get_discount(price, user_type):
    # BUG: Logic error — "premium" users get no discount, "guest" gets 20%
    if user_type == "guest":
        discount = 0.20
    elif user_type == "member":
        discount = 0.10
    # Missing: premium case falls through with no discount
    return price * (1 - discount)   # BUG: NameError if user_type not matched


class UserSession:
    def __init__(self, user_id: str, token: str):
        self.user_id = user_id
        self.token = token  # BUG: Token stored in plain attribute, logged in __repr__

    def __repr__(self):
        # BUG: Security — token exposed in logs/print output
        return f"UserSession(user_id={self.user_id}, token={self.token})"

    def is_valid(self):
        # BUG: Always returns True — no actual validation
        return True
