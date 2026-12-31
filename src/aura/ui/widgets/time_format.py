"""Shared relative-time formatting for session lists."""
from __future__ import annotations

import time


def relative_time(timestamp: float) -> str:
    if timestamp <= 0:
        return ""
    diff = time.time() - timestamp
    if diff < 60:
        return "just now"
    minutes = int(diff // 60)
    if minutes < 60:
        return f"{minutes} min ago"
    hours = int(minutes // 60)
    if hours < 24:
        return f"{hours} hour{('s' if hours != 1 else '')} ago"
    days = int(hours // 24)
    if days < 30:
        return f"{days} day{('s' if days != 1 else '')} ago"
    months = int(days // 30)
    return f"{months} month{('s' if months != 1 else '')} ago"
