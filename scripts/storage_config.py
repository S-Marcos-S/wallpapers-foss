#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Shared multi-repository storage configuration for Wallpaper Foss scripts.

Allows workflows hosted in `S-Marcos-S/wallpapers-foss` to write newly ingested
wallpapers, thumbnails, catalog.json, and notification.json into an overflow
storage repository (e.g. `S-Marcos-S/Wallpapers-`) checked out at STORAGE_REPO_DIR
while still deduplicating against the legacy catalog in `wallpapers-foss`.
"""

import json
import os
from typing import Any, Dict, List, Optional

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LEGACY_REPO_SLUG = "S-Marcos-S/wallpapers-foss"
DEFAULT_OVERFLOW_REPO_SLUG = "S-Marcos-S/Wallpapers-"


def _resolve_dir(raw_path: str) -> str:
    if os.path.isabs(raw_path):
        return os.path.normpath(raw_path)
    return os.path.normpath(os.path.join(REPO_ROOT, raw_path))


def get_storage_root() -> str:
    """Returns the git repository root where new wallpaper binaries and catalog updates are written."""
    configured = os.environ.get("STORAGE_REPO_DIR", "").strip()
    if configured:
        resolved = _resolve_dir(configured)
        if os.path.isdir(resolved):
            return resolved
    return REPO_ROOT


def is_external_storage() -> bool:
    return os.path.normpath(get_storage_root()) != os.path.normpath(REPO_ROOT)


def get_storage_repo_slug() -> str:
    explicit = os.environ.get("STORAGE_REPO_SLUG", "").strip()
    if explicit:
        return explicit
    return DEFAULT_OVERFLOW_REPO_SLUG if is_external_storage() else DEFAULT_LEGACY_REPO_SLUG


def get_storage_branch() -> str:
    return os.environ.get("STORAGE_REPO_BRANCH", "main").strip() or "main"


def get_wallpapers_dir() -> str:
    return os.path.join(get_storage_root(), "wallpapers")


def get_full_dir() -> str:
    return os.path.join(get_wallpapers_dir(), "full")


def get_thumb_dir() -> str:
    return os.path.join(get_wallpapers_dir(), "thumbnails")


def get_catalog_path() -> str:
    return os.path.join(get_wallpapers_dir(), "catalog.json")


def get_notification_path() -> str:
    return os.path.join(get_wallpapers_dir(), "notification.json")


def get_raw_base_url() -> str:
    explicit = os.environ.get("STORAGE_RAW_BASE_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    slug = get_storage_repo_slug()
    branch = get_storage_branch()
    return f"https://raw.githubusercontent.com/{slug}/{branch}/wallpapers"


def get_legacy_catalog_paths() -> List[str]:
    """Returns read-only legacy catalog paths used for cross-repo deduplication and stats."""
    paths: List[str] = []
    target_catalog = os.path.normpath(get_catalog_path())

    env_paths = os.environ.get("LEGACY_CATALOG_PATHS", "").strip()
    if env_paths:
        for raw in env_paths.split(","):
            cleaned = raw.strip()
            if not cleaned:
                continue
            resolved = _resolve_dir(cleaned)
            if os.path.normpath(resolved) != target_catalog and os.path.exists(resolved):
                paths.append(resolved)

    repo_legacy = os.path.normpath(os.path.join(REPO_ROOT, "wallpapers", "catalog.json"))
    if repo_legacy != target_catalog and os.path.exists(repo_legacy) and repo_legacy not in paths:
        paths.append(repo_legacy)

    return paths


def get_all_catalog_paths() -> List[str]:
    """Returns target catalog first, followed by any legacy catalogs present on disk."""
    result: List[str] = []
    target = os.path.normpath(get_catalog_path())
    if os.path.exists(target):
        result.append(target)
    for p in get_legacy_catalog_paths():
        if p not in result:
            result.append(p)
    return result


def load_legacy_wallpapers() -> List[Dict[str, Any]]:
    """Loads all wallpaper entries from legacy catalogs for cross-repo deduplication."""
    items: List[Dict[str, Any]] = []
    for path in get_legacy_catalog_paths():
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            items.extend(data.get("wallpapers", []))
        except Exception as e:
            print(f"[Storage] Warning: Could not load legacy catalog {path}: {e}")
    return items


def load_legacy_backfill_cursor() -> Optional[int]:
    """Reads backfill_cursor_id from legacy catalog if the overflow catalog has not set one yet."""
    for path in get_legacy_catalog_paths():
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            cursor = data.get("backfill_cursor_id")
            if isinstance(cursor, int) and cursor > 0:
                return cursor
        except Exception:
            continue
    return None
