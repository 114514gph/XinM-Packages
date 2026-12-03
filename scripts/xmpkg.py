#!/usr/bin/env python3
"""XinM package format (.xmpkg) build / verify / inspect / diff tool.

A package is a ZIP with:
  manifest.json        canonical metadata + file hashes
  payload/             self-contained application files
  install.json         declarative desktop registration
  signature.ed25519    base64 Ed25519 signature over canonical manifest.json
  README.txt
"""

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

CHUNK = 65536
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,127}$")
SAFE_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")


def die(msg):
    print("xmpkg: " + msg, file=sys.stderr)
    sys.exit(1)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def chunks_for(path):
    out = []
    with open(path, "rb") as f:
        off = 0
        while True:
            data = f.read(CHUNK)
            if not data:
                break
            out.append({"off": off, "len": len(data), "sha256": sha256_bytes(data)})
            off += len(data)
    return out


def safe_rel(path):
    p = Path(path)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        die("unsafe path: %s" % path)
    return p.as_posix()


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as e:
        die("cannot read JSON %s: %s" % (path, e))


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def keygen(args):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()
    Path(args.private).parent.mkdir(parents=True, exist_ok=True)
    Path(args.private).write_bytes(priv.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    Path(args.public).write_bytes(pub.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(args.private, 0o600)
    print("private:", args.private)
    print("public :", args.public)


def collect_files(source):
    source = Path(source)
    if not source.is_dir():
        die("source is not a directory: %s" % source)
    files = []
    for p in sorted(source.rglob("*")):
        if p.is_symlink():
            die("symlink not allowed: %s" % p)
        if not p.is_file():
            continue
        rel = safe_rel(p.relative_to(source).as_posix())
        files.append((rel, p))
    if not files:
        die("source has no files")
    return files


def build(args):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    if not SAFE_ID.match(args.id):
        die("bad app id")
    if not SAFE_VERSION.match(args.version):
        die("bad version")
    arches = [a.strip() for a in args.arch.split(",") if a.strip()]
    if not arches:
        die("no arch")

    source = Path(args.source)
    files = collect_files(source)
    manifest_files = []
    for rel, src in files:
        st = src.stat()
        manifest_files.append({
            "path": rel,
            "size": st.st_size,
            "sha256": sha256_file(src),
            "mode": stat.S_IMODE(st.st_mode),
            "chunks": chunks_for(src),
        })

    created = args.created or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    manifest = {
        "schema": 1,
        "id": args.id,
        "name": args.name,
        "version": args.version,
        "arch": arches,
        "entry": args.entry or "",
        "summary": args.summary or "",
        "description": args.description or "",
        "homepage": args.homepage or "",
        "license": args.license or "",
        "created_at": created,
        "files": manifest_files,
    }
    if args.install:
        install = load_json(args.install)
    else:
        install = {
            "desktop": {
                "name": args.name,
                "exec": args.entry or "",
                "icon": "",
                "categories": [],
            },
            "icons": [],
        }
    install.setdefault("schema", 1)
    install.setdefault("id", args.id)

    tmp = Path(tempfile.mkdtemp(prefix="xmpkg-"))
    try:
        manifest_bytes = canonical(manifest)
        (tmp / "manifest.json").write_bytes(manifest_bytes)
        write_json(tmp / "install.json", install)
        (tmp / "README.txt").write_text(
            "%s %s\n\nXinM package. Open with any ZIP tool.\n"
            "Verify before install; install.json is declarative and must not be treated as shell.\n"
            % (args.name, args.version), encoding="utf-8")

        for rel, src in files:
            dst = tmp / "payload" / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        if not args.private_key:
            die("--private-key is required; unsigned packages are rejected")
        pem = Path(args.private_key).read_bytes()
        priv = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(priv, ed25519.Ed25519PrivateKey):
            die("private key is not Ed25519")
        sig = priv.sign(manifest_bytes)
        (tmp / "signature.ed25519").write_text(base64.b64encode(sig).decode("ascii") + "\n", encoding="ascii")

        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for name in ["README.txt", "manifest.json", "install.json", "signature.ed25519"]:
                z.write(tmp / name, name)
            for rel, src in files:
                z.write(tmp / "payload" / rel, "payload/" + rel)
        print("built:", out)
        print("id/version:", args.id, args.version)
        print("files:", len(files), "bytes:", sum(f["size"] for f in manifest_files))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_package(path):
    try:
        z = zipfile.ZipFile(path)
    except Exception as e:
        die("not a zip: %s" % e)
    names = z.namelist()
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            die("unsafe archive path: %s" % n)
    for required in ["manifest.json", "install.json", "signature.ed25519"]:
        if required not in names:
            die("missing %s" % required)
    manifest = json.loads(z.read("manifest.json"))
    install = json.loads(z.read("install.json"))
    return z, manifest, install


def verify_signature(manifest, sig_text, public_key):
    from cryptography.hazmat.primitives import serialization
    from cryptography.exceptions import InvalidSignature
    pub = serialization.load_pem_public_key(Path(public_key).read_bytes())
    try:
        sig = base64.b64decode(sig_text.strip(), validate=True)
        pub.verify(sig, canonical(manifest))
    except (InvalidSignature, ValueError) as e:
        die("signature invalid: %s" % e)


def verify(args):
    z, manifest, install = read_package(args.package)
    if args.public_key:
        verify_signature(manifest, z.read("signature.ed25519").decode("ascii"), args.public_key)
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        die("manifest.files missing")
    listed = set()
    for f in files:
        rel = safe_rel(f.get("path", ""))
        if rel in listed:
            die("duplicate manifest path: %s" % rel)
        listed.add(rel)
        arc = "payload/" + rel
        if arc not in z.namelist():
            die("missing payload: %s" % arc)
        data = z.read(arc)
        if len(data) != f.get("size"):
            die("size mismatch: %s" % rel)
        if sha256_bytes(data) != f.get("sha256"):
            die("sha256 mismatch: %s" % rel)
    payload_names = {n[len("payload/"):] for n in z.namelist()
                     if n.startswith("payload/") and not n.endswith("/")}
    extra = payload_names - listed
    if extra:
        die("payload file not in manifest: %s" % sorted(extra)[0])
    print("verified:", manifest["id"], manifest["version"])
    print("files:", len(files), "signature:", "yes" if args.public_key else "not checked")


def inspect(args):
    z, manifest, _ = read_package(args.package)
    print(json.dumps({k: manifest.get(k) for k in
                      ["schema", "id", "name", "version", "arch", "entry", "summary", "created_at"]},
                     ensure_ascii=False, indent=2))
    print("files:", len(manifest.get("files", [])),
          "payload bytes:", sum(f.get("size", 0) for f in manifest.get("files", [])),
          "archive bytes:", os.path.getsize(args.package))


def load_manifest_from_pkg(path):
    z, m, _ = read_package(path)
    return m


def diff(args):
    old = load_manifest_from_pkg(args.old)
    new = load_manifest_from_pkg(args.new)
    old_map = {f["path"]: f for f in old.get("files", [])}
    new_map = {f["path"]: f for f in new.get("files", [])}
    added = sorted(set(new_map) - set(old_map))
    removed = sorted(set(old_map) - set(new_map))
    changed = []
    unchanged = []
    for p in sorted(set(old_map) & set(new_map)):
        if old_map[p]["sha256"] == new_map[p]["sha256"]:
            unchanged.append(p)
        else:
            old_hashes = {c["sha256"] for c in old_map[p].get("chunks", [])}
            new_chunks = new_map[p].get("chunks", [])
            reused = sum(c["len"] for c in new_chunks if c["sha256"] in old_hashes)
            changed.append({
                "path": p,
                "old_size": old_map[p]["size"],
                "new_size": new_map[p]["size"],
                "reused_bytes": reused,
                "download_bytes": new_map[p]["size"] - reused,
            })
    report = {
        "old": {"id": old.get("id"), "version": old.get("version")},
        "new": {"id": new.get("id"), "version": new.get("version")},
        "added": added, "removed": removed,
        "changed": changed, "unchanged": unchanged,
        "download_bytes": sum(c["download_bytes"] for c in changed) +
                          sum(new_map[p]["size"] for p in added),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(prog="xmpkg")
    sub = ap.add_subparsers(dest="cmd", required=True)

    k = sub.add_parser("keygen")
    k.add_argument("--private", required=True)
    k.add_argument("--public", required=True)
    k.set_defaults(func=keygen)

    b = sub.add_parser("build")
    b.add_argument("--source", required=True)
    b.add_argument("--id", required=True)
    b.add_argument("--name", required=True)
    b.add_argument("--version", required=True)
    b.add_argument("--arch", default="x86_64")
    b.add_argument("--entry", default="")
    b.add_argument("--summary", default="")
    b.add_argument("--description", default="")
    b.add_argument("--homepage", default="")
    b.add_argument("--license", default="")
    b.add_argument("--install", default="")
    b.add_argument("--private-key", required=True)
    b.add_argument("--created", default="")
    b.add_argument("--out", required=True)
    b.set_defaults(func=build)

    v = sub.add_parser("verify")
    v.add_argument("package")
    v.add_argument("--public-key", default="")
    v.set_defaults(func=verify)

    i = sub.add_parser("inspect")
    i.add_argument("package")
    i.set_defaults(func=inspect)

    d = sub.add_parser("diff")
    d.add_argument("old")
    d.add_argument("new")
    d.set_defaults(func=diff)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
