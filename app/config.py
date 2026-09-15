"""Runtime settings, all overridable by environment variable.

On Fly these are set in `fly.toml` under `[env]` (or with `fly secrets set` for
anything sensitive).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _csv(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.getenv(name, default).split(",") if v.strip()]


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # Origins allowed to call the API from a browser. The Astro site's origin
    # must be listed here or the fetch fails CORS in the browser.
    cors_origins: list[str] = field(
        default_factory=lambda: _csv("CORS_ORIGINS", "http://localhost:4321"))
    # Also allow any *.netlify.app preview deploy when set (regex, not a list).
    cors_origin_regex: str | None = field(
        default_factory=lambda: os.getenv("CORS_ORIGIN_REGEX") or None)

    max_upload_bytes: int = field(
        default_factory=lambda: _int("MAX_UPLOAD_BYTES", 25 * 1024 * 1024))
    max_pages: int = field(default_factory=lambda: _int("MAX_PAGES", 80))
    verify_timeout_s: int = field(default_factory=lambda: _int("VERIFY_TIMEOUT_S", 120))


settings = Settings()
