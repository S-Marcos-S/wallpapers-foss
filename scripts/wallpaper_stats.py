#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Script to calculate and publish daily wallpaper repository statistics:
- Total storage used (GB and MB) for full wallpapers, thumbnails, and total repo.
- Total wallpaper count (images and live videos).
- Description classification breakdown (Google Gemini AI, Simple AI, Manual, and Pending).
- Category distribution.
- Updates README.md and outputs to GITHUB_STEP_SUMMARY.
"""

import json
import os
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Tuple, Optional

import storage_config

BASE_DIR = storage_config.REPO_ROOT
CATALOG_PATH = os.path.join(BASE_DIR, "wallpapers", "catalog.json")
README_PATH = os.path.join(BASE_DIR, "README.md")
FULL_DIR = os.path.join(BASE_DIR, "wallpapers", "full")
THUMB_DIR = os.path.join(BASE_DIR, "wallpapers", "thumbnails")

DEFAULT_REPO = os.environ.get("GITHUB_REPOSITORY", "S-Marcos-S/wallpapers-foss")
DEFAULT_BRANCH = os.environ.get("GITHUB_REF_NAME", "main")
EXTRA_STORAGE_REPOS = [
    r.strip()
    for r in os.environ.get("EXTRA_STORAGE_REPOS", "S-Marcos-S/Wallpapers-").split(",")
    if r.strip() and r.strip().lower() != DEFAULT_REPO.lower()
]
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
WALLPAPERS_REPO_TOKEN = os.environ.get("WALLPAPERS_REPO_TOKEN", "")


def _fetch_remote_catalog_json(repo: str, branch: str = "main") -> Optional[Dict[str, Any]]:
    url = f"https://raw.githubusercontent.com/{repo}/{branch}/wallpapers/catalog.json"
    req = urllib.request.Request(url, headers={"User-Agent": "Wallpapers-FOSS-Stats"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8-sig"))
    except Exception as e:
        print(f"Notice: Could not fetch remote catalog from {repo} ({e}).")
        return None


def load_catalog() -> Dict[str, Any]:
    """Loads and merges wallpapers across the active overflow catalog and legacy catalog."""
    catalog_paths = storage_config.get_all_catalog_paths()
    if not catalog_paths:
        print(f"Error: Catalog not found at {CATALOG_PATH}")
        sys.exit(1)

    merged_wallpapers = []
    seen_ids = set()
    telegram_hd_total = None

    for path in catalog_paths:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if telegram_hd_total is None and data.get("telegram_hd_total"):
            telegram_hd_total = data.get("telegram_hd_total")
        for w in data.get("wallpapers", []):
            wid = w.get("id")
            if wid and wid not in seen_ids:
                seen_ids.add(wid)
                merged_wallpapers.append(w)

    # When running standalone (e.g. daily_stats.yml without storage_repo checked out),
    # also merge items from EXTRA_STORAGE_REPOS over HTTPS.
    if not storage_config.is_external_storage():
        for extra_repo in EXTRA_STORAGE_REPOS:
            remote_data = _fetch_remote_catalog_json(extra_repo, DEFAULT_BRANCH)
            if not remote_data:
                continue
            if telegram_hd_total is None and remote_data.get("telegram_hd_total"):
                telegram_hd_total = remote_data.get("telegram_hd_total")
            for w in remote_data.get("wallpapers", []):
                wid = w.get("id")
                if wid and wid not in seen_ids:
                    seen_ids.add(wid)
                    merged_wallpapers.append(w)

    result: Dict[str, Any] = {"wallpapers": merged_wallpapers}
    if telegram_hd_total is not None:
        result["telegram_hd_total"] = telegram_hd_total
    return result


def calculate_local_dir_size(path: str) -> Tuple[int, int]:
    """Returns (total_bytes, file_count) for a directory on disk, ignoring .git, caches, and build folders."""
    if not os.path.exists(path):
        return 0, 0
    total_bytes = 0
    count = 0
    ignored_dirs = {".git", ".gradle", ".idea", "build", "__pycache__"}
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in ignored_dirs]
        for f in files:
            fp = os.path.join(root, f)
            if not os.path.islink(fp):
                total_bytes += os.path.getsize(fp)
                count += 1
    return total_bytes, count


def fetch_sizes_from_github_api(repo: str, branch: str = "main", token: str = "") -> Dict[str, Any]:
    """
    Fetches exact blob sizes recursively from GitHub Git Trees API in 1 request.
    Works perfectly even with sparse checkout or shallow clones!
    """
    url = f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"
    headers = {
        "User-Agent": "Wallpapers-FOSS-Stats",
        "Accept": "application/vnd.github.v3+json",
    }
    effective_token = token or GITHUB_TOKEN
    if effective_token:
        headers["Authorization"] = f"Bearer {effective_token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"Warning: Could not fetch Git tree from GitHub API ({e}).")
        return {}

    full_bytes = 0
    full_count = 0
    thumb_bytes = 0
    thumb_count = 0
    total_bytes = 0
    total_count = 0

    for item in data.get("tree", []):
        size = item.get("size", 0)
        path = item.get("path", "")
        if item.get("type") == "blob":
            total_bytes += size
            total_count += 1
            if path.startswith("wallpapers/full/"):
                full_bytes += size
                full_count += 1
            elif path.startswith("wallpapers/thumbnails/"):
                thumb_bytes += size
                thumb_count += 1

    return {
        "full_bytes": full_bytes,
        "full_count": full_count,
        "thumb_bytes": thumb_bytes,
        "thumb_count": thumb_count,
        "total_bytes": total_bytes,
        "total_count": total_count,
    }


def get_storage_stats(catalog: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    # 1. Prefer GitHub API for exact repository blob storage across primary + overflow repos
    combined = {
        "full_bytes": 0,
        "full_count": 0,
        "thumb_bytes": 0,
        "thumb_count": 0,
        "total_bytes": 0,
        "total_count": 0,
    }
    repos_to_query = [(DEFAULT_REPO, GITHUB_TOKEN)] + [
        (extra_repo, WALLPAPERS_REPO_TOKEN or GITHUB_TOKEN) for extra_repo in EXTRA_STORAGE_REPOS
    ]
    any_api_success = False
    for repo_slug, token in repos_to_query:
        api_stats = fetch_sizes_from_github_api(repo_slug, DEFAULT_BRANCH, token=token)
        if api_stats and api_stats.get("total_count", 0) > 0:
            any_api_success = True
            for k in combined:
                combined[k] += api_stats.get(k, 0)

    if any_api_success and combined["full_count"] > 0:
        return combined

    # 2. Fallback to local disk calculation (excluding .git and caches)
    for root_dir in {BASE_DIR, storage_config.get_storage_root()}:
        fb, fc = calculate_local_dir_size(os.path.join(root_dir, "wallpapers", "full"))
        tb, tc = calculate_local_dir_size(os.path.join(root_dir, "wallpapers", "thumbnails"))
        ab, ac = calculate_local_dir_size(root_dir)
        combined["full_bytes"] += fb
        combined["full_count"] += fc
        combined["thumb_bytes"] += tb
        combined["thumb_count"] += tc
        combined["total_bytes"] += ab
        combined["total_count"] += ac

    return combined


def bytes_to_human(b: int) -> str:
    gb = b / (1024 ** 3)
    mb = b / (1024 ** 2)
    if gb >= 1.0:
        return f"{gb:.2f} GB ({mb:.1f} MB)"
    return f"{mb:.1f} MB ({gb:.3f} GB)"


def analyze_catalog(catalog: Dict[str, Any]) -> Dict[str, Any]:
    wallpapers = catalog.get("wallpapers", [])
    total_wallpapers = len(wallpapers)

    by_classification = {
        "gemini": 0,
        "simple_ai": 0,
        "manual": 0,
        "sem_descricao": 0,
    }

    by_type = {
        "image": 0,
        "video": 0,
    }

    by_category: Dict[str, int] = {}

    for w in wallpapers:
        # Classification
        cb = w.get("classified_by")
        custom = w.get("custom_classified")
        if custom is True or cb == "manual":
            by_classification["manual"] += 1
        elif cb == "gemini":
            by_classification["gemini"] += 1
        elif cb == "simple_ai":
            by_classification["simple_ai"] += 1
        else:
            by_classification["sem_descricao"] += 1

        # Type
        is_video = w.get("type") == "video" or w.get("is_live", False)
        if is_video:
            by_type["video"] += 1
        else:
            by_type["image"] += 1

        # Category
        cat = w.get("category", "outros")
        by_category[cat] = by_category.get(cat, 0) + 1

    return {
        "total": total_wallpapers,
        "classification": by_classification,
        "types": by_type,
        "categories": by_category,
    }


def get_telegram_hd_total(catalog: Dict[str, Any]) -> Optional[int]:
    """Fetches total high-definition documents in the Telegram channel or reads cached value."""
    api_id = int(os.environ.get("TELEGRAM_API_ID", 0))
    api_hash = os.environ.get("TELEGRAM_API_HASH", "")
    session_str = os.environ.get("TELEGRAM_STRING_SESSION", "")
    channel = os.environ.get("CHANNEL_USERNAME", "amandinhawallpaper")

    if api_id and api_hash and session_str:
        try:
            import asyncio
            from telethon import TelegramClient
            from telethon.sessions import StringSession
            from telethon.tl.types import InputMessagesFilterDocument

            async def _fetch():
                client = TelegramClient(StringSession(session_str), api_id, api_hash)
                await client.start()
                docs = await client.get_messages(channel, 0, filter=InputMessagesFilterDocument)
                total = docs.total
                await client.disconnect()
                return total

            total = asyncio.run(_fetch())
            if total is not None:
                catalog["telegram_hd_total"] = total
                return total
        except Exception as e:
            print(f"Notice: Live Telegram HD count query skipped ({e})")

    return catalog.get("telegram_hd_total")


def generate_stats_markdown(
    storage: Dict[str, Any],
    catalog_stats: Dict[str, Any],
    telegram_hd_total: Optional[int] = None
) -> str:
    tz_brt = timezone(timedelta(hours=-3))
    now_brt = datetime.now(tz_brt).strftime("%d/%m/%Y às %H:%M (Horário de Brasília)")
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    total_wallpapers = catalog_stats["total"]
    classes = catalog_stats["classification"]
    types = catalog_stats["types"]
    cats = catalog_stats["categories"]

    def pct(val: int) -> float:
        return (val / total_wallpapers * 100) if total_wallpapers > 0 else 0.0

    full_gb = storage["full_bytes"] / (1024 ** 3)
    full_mb = storage["full_bytes"] / (1024 ** 2)
    thumb_mb = storage["thumb_bytes"] / (1024 ** 2)
    thumb_gb = storage["thumb_bytes"] / (1024 ** 3)
    repo_gb = storage["total_bytes"] / (1024 ** 3)
    repo_mb = storage["total_bytes"] / (1024 ** 2)

    gemini_pct = pct(classes['gemini'])
    simple_pct = pct(classes['simple_ai'])
    manual_pct = pct(classes['manual'])
    pending_pct = pct(classes['sem_descricao'])

    lines = [
        "<!-- START_WALLPAPER_STATS -->",
        "## Painel de Estatísticas Diárias do Repositório",
        "",
        f"> **Última atualização:** {now_brt} (`{now_utc}`)",
        "",
    ]

    if telegram_hd_total is not None and telegram_hd_total > 0:
        curated_pct = (total_wallpapers / telegram_hd_total * 100) if telegram_hd_total > 0 else 0.0
        bar_filled = int(curated_pct // 5)
        bar_empty = max(0, 20 - bar_filled)
        progress_bar = f"`{'█' * bar_filled}{'░' * bar_empty}`"
        remaining = max(0, telegram_hd_total - total_wallpapers)

        lines.extend([
            "### 📊 Progresso da Curadoria de Wallpapers em Alta Definição",
            "",
            "| Métrica | Quantidade | Detalhes |",
            "| :--- | :---: | :--- |",
            f"| **Wallpapers HD no Canal Oficial** | **{telegram_hd_total}** | Origem: [`@amandinhawallpaper`](https://t.me/amandinhawallpaper) |",
            f"| **Wallpapers Curados no Aplicativo** | **{total_wallpapers}** | **{curated_pct:.1f}%** {progress_bar} |",
            f"| **Restantes para Curadoria** | **{remaining}** | Fila de expansão e curadoria contínua |",
            "",
        ])

    lines.extend([
        "### Armazenamento e Consumo em Disco",
        "",
        "| Diretório / Recurso | Tamanho em Gigabytes | Tamanho em Megabytes | Arquivos |",
        "| :--- | :---: | :---: | :---: |",
        f"| **Wallpapers em Alta Resolução (`wallpapers/full/`)** | **{full_gb:.3f} GB** | {full_mb:.1f} MB | {storage['full_count']} |",
        f"| **Miniaturas Otimizadas (`wallpapers/thumbnails/`)** | **{thumb_gb:.3f} GB** | {thumb_mb:.1f} MB | {storage['thumb_count']} |",
        f"| **Total do Repositório** | **{repo_gb:.3f} GB** | **{repo_mb:.1f} MB** | {storage['total_count']} |",
        "",
        "### Status das Descrições e Classificação por IA",
        "",
        "| Método de Descrição | Quantidade | Porcentagem | Barra de Progresso |",
        "| :--- | :---: | :---: | :--- |",
        f"| **IA Avançada (Google Gemini)** | **{classes['gemini']}** | **{gemini_pct:.1f}%** | `{'█' * int(gemini_pct // 5)}{'░' * (20 - int(gemini_pct // 5))}` |",
        f"| **IA Simples (MobileNetV3 / Local)** | **{classes['simple_ai']}** | **{simple_pct:.1f}%** | `{'█' * int(simple_pct // 5)}{'░' * (20 - int(simple_pct // 5))}` |",
        f"| **Curadoria Manual (Humana)** | **{classes['manual']}** | **{manual_pct:.1f}%** | `{'█' * int(manual_pct // 5)}{'░' * (20 - int(manual_pct // 5))}` |",
        f"| **Pendentes / Sem Descrição** | **{classes['sem_descricao']}** | **{pending_pct:.1f}%** | `{'█' * int(pending_pct // 5)}{'░' * (20 - int(pending_pct // 5))}` |",
        f"| **Total Geral no Catálogo** | **{total_wallpapers}** | **100%** | |",
        "",
        "### Tipos de Papéis de Parede",
        "",
        f"- **Imagens Estáticas (WebP / JPG):** **{types['image']}** ({pct(types['image']):.1f}%)",
        f"- **Live Wallpapers / Vídeos (MP4):** **{types['video']}** ({pct(types['video']):.1f}%)",
        "",
        "### Distribuição por Categorias",
        "",
        "| Categoria | Quantidade | Proporção |",
        "| :--- | :---: | :---: |",
    ])

    for cat_id, count in sorted(cats.items(), key=lambda x: x[1], reverse=True):
        label = cat_id.replace("_", " ").capitalize()
        lines.append(f"| `{label}` | **{count}** | {pct(count):.1f}% |")

    lines.append("")
    lines.append("<!-- END_WALLPAPER_STATS -->")
    return "\n".join(lines)


def update_readme(stats_md: str):
    header = (
        "# Wallpapers FOSS\n\n"
        "Aplicativo e repositório de papéis de parede estáticos e dinâmicos (Live Wallpapers) em alta definição "
        "para celulares Android.\n\n"
        "---\n\n"
    )

    if not os.path.exists(README_PATH):
        content = header + stats_md + "\n"
        with open(README_PATH, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"Created new {README_PATH}")
        return

    with open(README_PATH, "r", encoding="utf-8") as f:
        existing = f.read()

    start_tag = "<!-- START_WALLPAPER_STATS -->"
    end_tag = "<!-- END_WALLPAPER_STATS -->"

    if start_tag in existing and end_tag in existing:
        before = existing.split(start_tag)[0]
        after = existing.split(end_tag)[1]
        new_content = before + stats_md + after
    else:
        new_content = existing.rstrip() + "\n\n" + stats_md + "\n"

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)
    print(f"Updated {README_PATH}")


def write_step_summary(stats_md: str):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(stats_md + "\n")
        print(f"Appended stats to GITHUB_STEP_SUMMARY: {summary_path}")


def main():
    print("=== Generating Daily Wallpaper Repository Statistics ===")
    catalog = load_catalog()
    catalog_stats = analyze_catalog(catalog)
    storage_stats = get_storage_stats(catalog)
    telegram_hd_total = get_telegram_hd_total(catalog)

    stats_md = generate_stats_markdown(storage_stats, catalog_stats, telegram_hd_total)

    update_readme(stats_md)
    write_step_summary(stats_md)

    print("\n--- Summary Preview ---")
    print(f"Total Wallpapers: {catalog_stats['total']}")
    print(f"Storage: {bytes_to_human(storage_stats['total_bytes'])}")
    print(f"Gemini: {catalog_stats['classification']['gemini']}")
    print(f"Simple AI: {catalog_stats['classification']['simple_ai']}")
    print(f"Manual: {catalog_stats['classification']['manual']}")
    print(f"Pending: {catalog_stats['classification']['sem_descricao']}")
    print("-----------------------")


if __name__ == "__main__":
    main()
