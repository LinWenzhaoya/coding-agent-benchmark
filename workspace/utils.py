# Utility helpers

import hashlib
import uuid
import time
import config

_time_snapshot = None


def current_timestamp():
    if _time_snapshot is not None:
        return _time_snapshot
    return int(time.time())


def token_expiry_timestamp():
    return current_timestamp() + config.TOKEN_EXPIRY_SECONDS


def hash_password(password):
    """Return a simple SHA-256 hex digest (NOT production-grade)."""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password, password_hash):
    return hash_password(password) == password_hash


def generate_token():
    """Generate a unique session token string."""
    return uuid.uuid4().hex


def format_user(row):
    """Format a DB row into a user dict."""
    if row is None:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "email": row["email"],
        "created_at": row["created_at"],
    }


def format_session(row):
    if row is None:
        return None
    return {
        "token": row["token"],
        "user_id": row["user_id"],
        "expires_at": row["expires_at"],
    }


def validate_username(username):
    if not username or len(username) < 3:
        return False, "Username must be at least 3 characters"
    if len(username) > 32:
        return False, "Username must be at most 32 characters"
    if not username.isalnum():
        return False, "Username must be alphanumeric"
    return True, ""


def validate_email(email):
    if email and "@" not in email:
        return False, "Invalid email format"
    return True, ""
