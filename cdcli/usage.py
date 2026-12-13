"""Plan usage limits, from the same endpoint Claude Code's /usage reads.

GET https://api.anthropic.com/api/oauth/usage with the claude.ai OAuth bearer
token from ~/.claude/.credentials.json. The token is only ever placed in the
Authorization header of this one first-party request; it is never logged,
displayed, stored elsewhere, or refreshed (refreshing would rotate Claude
Code's own credentials).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime

from .sources import CREDS

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"


@dataclass
class Limit:
    key: str
    label: str
    percent: float | None
    resets_at: datetime | None
    active: bool = False


@dataclass
class Usage:
    limits: list[Limit] = field(default_factory=list)
    breakdown: list[tuple[str, float, float]] = field(default_factory=list)  # name, % of usage, % of limit
    extra_enabled: bool | None = None
    extra_used: str | None = None
    fetched_at: float = 0.0
    error: str | None = None


LABELS = {
    "five_hour": "Current session",
    "seven_day": "Weekly · all models",
    "seven_day_opus": "Weekly · Opus",
    "seven_day_sonnet": "Weekly · Sonnet",
    "seven_day_oauth_apps": "Weekly · OAuth apps",
    "seven_day_cowork": "Weekly · Cowork",
}


def _dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone()
    except Exception:
        return None


def _demo() -> Usage:
    from datetime import timedelta
    now = datetime.now().astimezone()
    u = Usage(fetched_at=time.time(), extra_enabled=False)
    u.limits = [Limit("five_hour", "Current session", 38.0, now + timedelta(hours=2, minutes=14), True),
                Limit("seven_day", "Weekly · all models", 61.0, now + timedelta(days=3, hours=5)),
                Limit("seven_day_opus", "Weekly · Opus", 22.0, now + timedelta(days=3, hours=5))]
    u.breakdown = [("Claude Code", 71.0, 43.0), ("claude.ai", 24.0, 15.0), ("Desktop", 5.0, 3.0)]
    return u


def fetch_usage(timeout: float = 15.0) -> Usage:
    import os
    if os.environ.get("CDCLI_DEMO"):
        return _demo()
    try:
        with open(CREDS, "r", encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth") or {}
    except Exception:
        return Usage(error="credentials file unreadable")
    token = oauth.get("accessToken")
    if not token:
        return Usage(error="no claude.ai OAuth token (log in with Claude Code)")
    exp = oauth.get("expiresAt")
    if exp and exp < time.time() * 1000:
        return Usage(error="OAuth token expired; open Claude Code once to refresh it")
    req = urllib.request.Request(USAGE_URL, headers={
        "Authorization": "Bearer " + token,
        "anthropic-beta": "oauth-2025-04-20",
        "Content-Type": "application/json",
        "User-Agent": "claude-desktop-cli/0.1",
    })
    del token
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        reason = {401: "unauthorized (token rejected)", 403: "forbidden", 429: "rate limited"}.get(e.code, f"HTTP {e.code}")
        return Usage(error=f"usage API: {reason}")
    except Exception as e:
        return Usage(error=f"usage API unreachable ({type(e).__name__})")
    finally:
        req.headers.clear()

    u = Usage(fetched_at=time.time())
    for key, label in LABELS.items():
        v = data.get(key)
        if isinstance(v, dict) and v.get("utilization") is not None:
            u.limits.append(Limit(key, label, float(v["utilization"]), _dt(v.get("resets_at"))))
    active = {l.get("kind") for l in (data.get("limits") or []) if l.get("is_active")}
    for l in u.limits:
        l.active = (l.key == "five_hour" and "session" in active) or (l.key == "seven_day" and "weekly_all" in active)
    bd = data.get("seven_day_breakdown") or {}
    for row in bd.get("rows") or []:
        u.breakdown.append((row.get("display_name", row.get("key", "?")),
                            float(row.get("percent") or 0), float(row.get("percent_of_limit") or 0)))
    ex = data.get("extra_usage") or {}
    u.extra_enabled = ex.get("is_enabled")
    if ex.get("is_enabled") and ex.get("used_credits") is not None:
        u.extra_used = f"{ex.get('used_credits')} / {ex.get('monthly_limit')} {ex.get('currency') or ''}".strip()
    if not u.limits:
        u.error = "usage API returned no limits for this plan"
    return u
