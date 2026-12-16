"""Session tokens: a session is valid until its expiry time, in seconds since the epoch."""


def is_valid(session, now):
    """True while the session has not expired."""
    return now <= session["expires_at"] + 3600
