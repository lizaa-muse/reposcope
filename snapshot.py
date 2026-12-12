#!/usr/bin/env python3
"""Build a reproducible text snapshot of a pinned repository checkout.

Usage: python3 snapshot.py <repo_dir> <out_dir>

Reads files as plain text only. Never executes, imports, or builds anything
from the repo. Output: manifest.json + snapshot.txt with explicit file
markers and original line numbers, ordered per the GPT critique:
docs -> manifests -> config/deployment -> source -> tests.
"""
import hashlib
import json
import os
import sys

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "."
OUT_DIR = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else "."

SKIP_DIRS = {".git", "node_modules", ".next", "dist", "build", "coverage",
             ".turbo", "out", "__pycache__"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg",
              ".woff", ".woff2", ".ttf", ".eot", ".pdf", ".zip", ".gz",
              ".mp4", ".mov", ".lockb"}
MAX_FILE_BYTES = 512 * 1024


def categorize(rel: str) -> str:
    low = rel.lower()
    base = os.path.basename(low)
    if base in ("package.json", "go.mod", "go.sum") or base.endswith("lock.yaml") \
            or base in ("yarn.lock", "pnpm-lock.yaml", "package-lock.json"):
        return "manifests"
    if base.startswith("dockerfile") or "docker-compose" in base \
            or base.endswith((".yml", ".yaml")) and ".github" in low \
            or base in ("nginx.conf", ".env.example", "turbo.json"):
        return "config"
    if low.endswith(".md") or "/docs/" in low or low.startswith("docs/"):
        return "docs"
    if "/test" in low or low.endswith((".test.ts", ".test.tsx", ".spec.ts")):
        return "tests"
    return "source"


def main() -> None:
    entries = []
    skipped = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, ROOT)
            ext = os.path.splitext(name)[1].lower()
            size = os.path.getsize(full)
            if ext in BINARY_EXT or size > MAX_FILE_BYTES:
                skipped.append({"path": rel, "bytes": size, "reason": "binary-or-large"})
                continue
            if "/locales/" in rel:
                skipped.append({"path": rel, "bytes": size, "reason": "noise-excluded"})
                continue
            with open(full, "rb") as f:
                raw = f.read()
            if b"\x00" in raw[:8192]:
                skipped.append({"path": rel, "bytes": size, "reason": "binary-content"})
                continue
            entries.append({
                "path": rel,
                "bytes": size,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "category": categorize(rel),
                "text": raw.decode("utf-8", errors="replace"),
            })

    order = {"docs": 0, "manifests": 1, "config": 2, "source": 3, "tests": 4}
    entries.sort(key=lambda e: (order[e["category"]], e["path"]))

    manifest = {
        "repo_dir": os.path.basename(ROOT),
        "files_included": len(entries),
        "files_skipped": len(skipped),
        "total_bytes_included": sum(e["bytes"] for e in entries),
        "by_category": {c: sum(1 for e in entries if e["category"] == c)
                        for c in order},
        "files": [{k: e[k] for k in ("path", "bytes", "sha256", "category")}
                  for e in entries],
        "skipped": skipped,
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)

    parts = []
    for e in entries:
        parts.append(f"\n===== FILE: {e['path']} =====\n")
        for i, line in enumerate(e["text"].splitlines(), 1):
            parts.append(f"{i}| {line}\n")
        parts.append(f"===== END FILE: {e['path']} =====\n")
    snapshot = "".join(parts)
    with open(os.path.join(OUT_DIR, "snapshot.txt"), "w") as f:
        f.write(snapshot)

    print(f"files included: {len(entries)}  skipped: {len(skipped)}")
    print("by category:", manifest["by_category"])
    print(f"source bytes: {manifest['total_bytes_included']:,}")
    print(f"snapshot chars: {len(snapshot):,}  rough tokens (chars/4): {len(snapshot)//4:,}")
    big = sorted(entries, key=lambda e: -e["bytes"])[:8]
    print("largest included:")
    for e in big:
        print(f"  {e['bytes']:>9,}  {e['path']}")


if __name__ == "__main__":
    main()
