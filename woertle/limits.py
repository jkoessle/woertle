import hmac
from secrets import token_bytes


def allow(db, address, action, minute, limit) -> bool:
    """Count an attempt under the caller's write lock. Keep only one minute."""
    row = db.execute("SELECT key FROM limit_key WHERE minute = ?", (minute,)).fetchone()
    if row:
        key = row[0]
    else:
        key = token_bytes(32)
        db.execute("DELETE FROM limits")
        db.execute("DELETE FROM limit_key")
        db.execute("INSERT INTO limit_key (minute, key) VALUES (?, ?)", (minute, key))

    digest = hmac.digest(key, address.encode(), "sha256")
    result = db.execute(
        """
        INSERT INTO limits (digest, action, attempts) VALUES (?, ?, 1)
        ON CONFLICT (digest, action) DO UPDATE SET attempts = attempts + 1
        WHERE attempts < ?
        """,
        (digest, action, limit),
    )
    return result.rowcount == 1
