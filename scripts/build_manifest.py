#!/usr/bin/env python3
"""
生成轻量级发布清单 data/dist/manifest.json（< 1KB）

记录 12 个顶层 JSON 的 md5[:12] 摘要及核心实体统计数，
供小程序端进行轻量级缓存一致性校验与首页动态数量展示。
"""

from datetime import datetime, timezone
import hashlib
import json
import os


_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_DIR = os.path.dirname(_SCRIPT_DIR)
DEFAULT_DIST_DIR = os.path.join(_PROJECT_DIR, "data", "dist")

TOP_LEVEL_FILES = [
    "characters_lite.json",
    "characters_top.json",
    "factions.json",
    "graph_layout.json",
    "items.json",
    "items_lite.json",
    "locations.json",
    "quotes.json",
    "quotes_top.json",
    "relations.json",
    "search_index.json",
    "timeline.json",
]

STAT_SOURCES = {
    "characters": "characters_lite.json",
    "factions": "factions.json",
    "items": "items_lite.json",
    "locations": "locations.json",
    "quotes": "quotes.json",
    "relations": "relations.json",
    "timeline": "timeline.json",
}


def _file_md5_prefix(path: str, length: int = 12) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def build_manifest(dist_dir: str = DEFAULT_DIST_DIR) -> dict:
    """扫描 dist_dir 下 12 个顶层 JSON 并写入 manifest.json。"""
    now = datetime.now(timezone.utc)
    files_hashes = {}
    parsed_cache = {}

    for fname in TOP_LEVEL_FILES:
        fpath = os.path.join(dist_dir, fname)
        if not os.path.isfile(fpath):
            continue
        files_hashes[fname] = _file_md5_prefix(fpath, 12)

    for stat_key, fname in STAT_SOURCES.items():
        fpath = os.path.join(dist_dir, fname)
        if not os.path.isfile(fpath):
            continue
        with open(fpath, "r", encoding="utf-8") as f:
            parsed_cache[stat_key] = len(json.load(f))

    manifest = {
        "version": now.strftime("%Y%m%dT%H%M%SZ"),
        "updated_at": now.isoformat().replace("+00:00", "Z"),
        "stats": parsed_cache,
        "files": files_hashes,
    }

    out_path = os.path.join(dist_dir, "manifest.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, separators=(",", ":"))

    size_b = os.path.getsize(out_path)
    print(f"Generated {out_path} ({size_b} B, {len(files_hashes)} files)")
    return manifest


if __name__ == "__main__":
    build_manifest()
