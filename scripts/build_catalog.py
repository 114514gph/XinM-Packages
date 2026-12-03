#!/usr/bin/env python3
"""Build catalog.json from apps/*/app.json and releases/*/manifest.json."""
import argparse
import datetime as dt
import json
from pathlib import Path


def read(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--base-url", default="https://github.com/114514gph/XinM-Packages/releases/download")
    ap.add_argument("--out", default="catalog.json")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    apps = []
    for app_json in sorted((root / "apps").glob("*/app.json")):
        app = read(app_json)
        app_dir = app_json.parent
        releases = []
        for mf in sorted((app_dir / "releases").glob("*/manifest.json")):
            m = read(mf)
            ver = m["version"]
            arch = m["arch"]
            tag = f"{m['id']}-{ver}"
            assets = []
            for a in arch:
                name = f"{m['id']}-{ver}-{a}.xmpkg"
                assets.append({
                    "arch": a,
                    "url": f"{args.base_url}/{tag}/{name}",
                    "size": None,
                    "sha256": None,
                })
            releases.append({
                "version": ver,
                "manifest": mf.relative_to(root).as_posix(),
                "assets": assets,
                "published_at": m.get("created_at", ""),
            })
        releases.sort(key=lambda r: r["version"])
        entry = {
            "id": app["id"],
            "name": app["name"],
            "summary": app.get("summary", ""),
            "description": app.get("description", ""),
            "homepage": app.get("homepage", ""),
            "license": app.get("license", ""),
            "categories": app.get("categories", []),
            "icon": app.get("icon", ""),
            "screenshots": app.get("screenshots", []),
            "latest": releases[-1]["version"] if releases else "",
            "releases": releases,
        }
        apps.append(entry)
    catalog = {
        "schema": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "repository": "https://github.com/114514gph/XinM-Packages",
        "apps": apps,
    }
    Path(args.out).write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"catalog: {len(apps)} apps, -> {args.out}")


if __name__ == "__main__":
    main()
