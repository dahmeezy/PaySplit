from app.kyc import dojah


def get_kyc_status(conn, user_id) -> str:
    return conn.execute("SELECT kyc_status FROM users WHERE id = %s", (user_id,)).fetchone()[0]


def record_kyc_result(conn, user_id, id_type, id_number, result, reason):
    """Saves the attempt (last 4 digits only) and updates the user's status.
    A provider error is recorded but does not change the status."""
    conn.execute(
        "INSERT INTO kyc_checks (user_id, provider, id_type, id_last4, result, reason) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (user_id, dojah.PROVIDER, id_type, id_number[-4:], result, reason),
    )
    if result != "error":
        conn.execute("UPDATE users SET kyc_status = %s WHERE id = %s", (result, user_id))
