"""Integration tests for the user management system."""

import sys
import db
import auth
import routes
import utils


def setup():
    """Reset DB state before each test run."""
    db.reset_pool()
    utils._time_snapshot = None


def test_register_and_login():
    """Basic registration and login should work."""
    setup()
    reg = auth.register_user("alice", "password123", "alice@example.com")
    assert "error" not in reg, f"Registration failed: {reg}"
    assert reg["username"] == "alice"

    login_result = auth.login("alice", "password123")
    assert "error" not in login_result, f"Login failed: {login_result}"
    assert "token" in login_result
    print("  [PASS] test_register_and_login")


def test_token_verification_after_batch():
    """
    Scenario: a user logs in, then a batch-user lookup happens,
    and the token should still be verifiable.

    This simulates a realistic sequence: a user logs in, an admin
    fetches a user list, then the original user's token is checked.
    """
    setup()

    # --- Step 1: create users and log one in ---
    auth.register_user("bob", "pass1")
    auth.register_user("carol", "pass2")
    login_result = auth.login("bob", "pass1")
    assert "error" not in login_result, f"Login failed: {login_result}"
    token = login_result["token"]

    # --- Step 2: admin does a batch lookup ---
    batch_resp = routes.handle_batch_users({"user_ids": [1, 2]})
    assert batch_resp["status"] == 200, f"Batch lookup failed: {batch_resp}"

    # --- Step 3: verify the existing token ---
    uid = auth.verify_token(token)
    assert uid is not None, (
        f"verify_token returned None for a freshly issued token! "
        f"token={token}, login_result={login_result}"
    )
    assert uid == 1, f"Expected user_id=1, got {uid}"
    print("  [PASS] test_token_verification_after_batch")


def test_profile_update_after_batch():
    """
    Similar scenario: login, then batch lookup, then profile update
    should succeed.
    """
    setup()

    auth.register_user("eve", "pass4")
    login_result = auth.login("eve", "pass4")
    token = login_result["token"]

    # batch lookup happens in between
    routes.handle_batch_users({"user_ids": [1]})

    # now update profile — this also goes through verify_token
    update_resp = routes.handle_update_profile({
        "token": token,
        "display_name": "Eve E.",
        "bio": "Hello world",
    })
    assert update_resp["status"] == 200, f"Update failed: {update_resp}"

    # verify profile was actually saved
    conn = db.get_connection("default")
    profile = conn.query_one(
        "SELECT * FROM user_profiles WHERE user_id = ?", (1,)
    )
    assert profile is not None, "Profile was not persisted!"
    assert profile["display_name"] == "Eve E."
    print("  [PASS] test_profile_update_after_batch")


if __name__ == "__main__":
    passed = 0
    failed = 0
    tests = [
        test_register_and_login,
        test_token_verification_after_batch,
        test_profile_update_after_batch,
    ]
    for t in tests:
        try:
            t()
            passed += 1
        except AssertionError as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            failed += 1
        except Exception as e:
            print(f"  [ERROR] {t.__name__}: {type(e).__name__}: {e}")
            failed += 1

    print(f"\nResults: {passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)
