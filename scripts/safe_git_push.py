#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Resilient Git Commit & Push helper for CI/CD:
Automatically handles concurrent remote commits without line-based merge conflicts
by cleanly merging JSON catalog entries on top of the latest origin/main.
"""

import os
import sys
import json
import time
import subprocess
from typing import List, Dict, Any, Optional

import storage_config

BASE_DIR = storage_config.REPO_ROOT
STORAGE_ROOT = storage_config.get_storage_root()
STORAGE_BRANCH = storage_config.get_storage_branch()
CATALOG_PATH = storage_config.get_catalog_path()
README_PATH = os.path.join(BASE_DIR, "README.md")


def run(cmd: str, check: bool = True, cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    """Run a shell command in the requested repository directory."""
    target_cwd = cwd or STORAGE_ROOT
    print(f"[Git ({os.path.basename(target_cwd)})] $ {cmd}")
    res = subprocess.run(cmd, shell=True, cwd=target_cwd, text=True, capture_output=True)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr and res.returncode != 0:
        print(f"[Git Error] {res.stderr.strip()}", file=sys.stderr)
    if check and res.returncode != 0:
        raise subprocess.CalledProcessError(res.returncode, cmd, res.stdout, res.stderr)
    return res


def extract_new_issue_items(issue_number: str) -> List[Dict[str, Any]]:
    """Find catalog items belonging to the given issue."""
    if not os.path.exists(CATALOG_PATH):
        return []
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            cat = json.load(f)
        prefix = f"wp_i{issue_number}_"
        return [w for w in cat.get("wallpapers", []) if w.get("id", "").startswith(prefix)]
    except Exception as e:
        print(f"[Git] Error reading local catalog: {e}")
        return []


def merge_items_into_catalog(new_items: List[Dict[str, Any]]) -> bool:
    """Inserts new items at the top of catalog.json without duplicates."""
    if not os.path.exists(CATALOG_PATH):
        return False
    try:
        with open(CATALOG_PATH, "r", encoding="utf-8") as f:
            cat = json.load(f)

        wallpapers = cat.get("wallpapers", [])
        existing_ids = {w["id"] for w in wallpapers}

        added = 0
        for it in reversed(new_items):
            item_id = it.get("id")
            if item_id and item_id not in existing_ids:
                wallpapers.insert(0, it)
                existing_ids.add(item_id)
                added += 1

        cat["wallpapers"] = wallpapers
        with open(CATALOG_PATH, "w", encoding="utf-8") as f:
            json.dump(cat, f, indent=2, ensure_ascii=False)
            f.write("\n")

        print(f"[Git] Merged {added} issue items into catalog.json.")
        return True
    except Exception as e:
        print(f"[Git] Error merging into catalog: {e}")
        return False


def push_readme_update(issue_number: str):
    """Pushes updated README.md stats in the main wallpapers-foss repository when using external storage."""
    if not storage_config.is_external_storage():
        return
    target_branch = os.environ.get("GITHUB_REF_NAME", "main").strip() or "main"
    run('git config user.name "github-actions[bot]"', cwd=BASE_DIR)
    run('git config user.email "41898282+github-actions[bot]@users.noreply.github.com"', cwd=BASE_DIR)
    status = run("git status --porcelain README.md", cwd=BASE_DIR).stdout.strip()
    if not status:
        return
    run("git add README.md", cwd=BASE_DIR)
    run(f'git commit -m "docs(stats): update README after issue #{issue_number} [skip ci]"', cwd=BASE_DIR, check=False)
    run(f"git pull --rebase --autostash origin {target_branch}", cwd=BASE_DIR, check=False)
    run(f"git push origin {target_branch}", cwd=BASE_DIR, check=False)


def main():
    issue_number = os.environ.get("ISSUE_NUM", "").strip() or os.environ.get("ISSUE_NUMBER", "").strip()
    if not issue_number:
        print("[Git] Missing ISSUE_NUM or ISSUE_NUMBER environment variable.")
        sys.exit(1)

    max_retries = int(os.environ.get("MAX_RETRIES", "5"))
    external_storage = storage_config.is_external_storage()

    # Configure bot identity on storage repository
    run('git config user.name "github-actions[bot]"')
    run('git config user.email "41898282+github-actions[bot]@users.noreply.github.com"')

    new_items = extract_new_issue_items(issue_number)
    print(f"[Git] Found {len(new_items)} items for Issue #{issue_number} in {storage_config.get_storage_repo_slug()}.")

    stage_paths = "wallpapers/" if external_storage else "wallpapers/ README.md"

    for attempt in range(1, max_retries + 1):
        print(f"\n--- Commit & Push Attempt {attempt}/{max_retries} ({storage_config.get_storage_repo_slug()}) ---")
        try:
            # 1. Fetch remote origin
            run(f"git fetch origin {STORAGE_BRANCH}")

            # 2. Check if remote origin has advanced
            remote_rev = run(f"git rev-parse origin/{STORAGE_BRANCH}").stdout.strip()
            head_rev = run("git rev-parse HEAD").stdout.strip()

            if remote_rev != head_rev:
                print(f"[Git] Remote is ahead ({remote_rev[:7]} vs {head_rev[:7]}). Harmonizing catalog with remote...")
                checkout_files = "wallpapers/catalog.json wallpapers/notification.json"
                if not external_storage:
                    checkout_files += " README.md"
                run(f"git checkout origin/{STORAGE_BRANCH} -- {checkout_files}", check=False)
                merge_items_into_catalog(new_items)
                run("python scripts/wallpaper_stats.py", cwd=BASE_DIR, check=False)

            # 3. Check if there are changes to commit
            status = run(f"git status --porcelain {stage_paths}").stdout.strip()
            if not status:
                print("[Git] No changes detected to commit. Everything is already up to date.")
                push_readme_update(issue_number)
                sys.exit(0)

            # 4. Stage and commit
            run(f"git add {stage_paths}")
            commit_msg = f"feat(wallpapers): add wallpapers from issue #{issue_number} [skip ci]"
            run(f'git commit -m "{commit_msg}"')

            # 5. Push
            push_res = run(f"git push origin {STORAGE_BRANCH}", check=False)
            if push_res.returncode == 0:
                print(f"🎉 Successfully committed and pushed wallpapers from issue #{issue_number}!")
                push_readme_update(issue_number)
                sys.exit(0)

            print(f"[Git] Push rejected on attempt {attempt}. Retrying in 2 seconds...")
            run("git reset --soft HEAD~1", check=False)
            time.sleep(2.0)

        except Exception as e:
            print(f"[Git Attempt Error] {e}")
            time.sleep(2.0)

    print(f"[Git] Error: Failed to push changes after {max_retries} attempts.")
    sys.exit(1)


if __name__ == "__main__":
    main()
