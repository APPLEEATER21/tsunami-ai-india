"""Generate a production ADMIN_PASSWORD_HASH.

Usage:
  python scripts/hash_password.py
"""

import getpass
from werkzeug.security import generate_password_hash

password = getpass.getpass("Admin password: ")
confirm = getpass.getpass("Confirm password: ")
if password != confirm:
    raise SystemExit("passwords do not match")
if len(password) < 12:
    raise SystemExit("use at least 12 characters")
print(generate_password_hash(password))
