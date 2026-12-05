def format_duration(seconds):
    """Render whole seconds as hours, minutes and seconds, dropping zero leading units.

    3725 -> "1h 2m 5s", 125 -> "2m 5s", 59 -> "59s", 0 -> "0s".
    """
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(seconds, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)
