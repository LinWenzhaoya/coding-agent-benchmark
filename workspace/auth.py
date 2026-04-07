# Authentication module

import db
import utils


def register_user(username, password, email=None):
    """Create a new user account. Returns user dict or error string."""
    valid, msg = utils.validate_username(username)
    if not valid:
        return {"error": msg}
    valid, msg = utils.validate_email(email)
    if not valid:
        return {"error": msg}

    conn = db.get_connection("default")
    existing = conn.query_one(
        "SELECT id FROM users WHERE username = ?", (username,)
    )
    if existing:
        return {"error": "Username already taken"}

    pw_hash = utils.hash_password(password)
    conn.execute(
        "INSERT INTO users (username, password_hash, email) VALUES (?, ?, ?)",
        (username, pw_hash, email),
    )
    user = conn.query_one("SELECT * FROM users WHERE username = ?", (username,))
    return utils.format_user(user)


def login(username, password):
    """Authenticate and create a session. Returns session dict or error."""
    conn = db.get_connection("default")
    user = conn.query_one("SELECT * FROM users WHERE username = ?", (username,))
    if not user:
        return {"error": "User not found"}
    if not utils.verify_password(password, user["password_hash"]):
        return {"error": "Invalid password"}

    token = utils.generate_token()
    expires = utils.token_expiry_timestamp()
    conn.execute(
        "INSERT INTO sessions (user_id, token, expires_at) VALUES (?, ?, ?)",
        (user["id"], token, expires),
    )
    return {"token": token, "user_id": user["id"], "expires_at": expires}


def verify_token(token):
    """Check if a token is valid. Returns user_id or None."""
    conn = db.get_connection("default")
    session = conn.query_one(
        "SELECT user_id, expires_at FROM sessions WHERE token = ?", (token,)
    )
    if session is None:
        return None
    now = utils.current_timestamp()
    if session["expires_at"] < now:
        return None
    return session["user_id"]


def logout(token):
    conn = db.get_connection("default")
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"status": "ok"}
