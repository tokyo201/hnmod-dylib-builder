#!/usr/bin/env python3
"""Batch pre-compiler for Horizon mirror mods into iOS arm64 wire_guest .dylibs."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile

INDEX_URL = "https://horizon-mirror.nikitagrimm.de/mods/index.json"
MIN_REAL_DYLIB_BYTES = 500_000  # Real wire_guest dylibs are >4 MB; stubs are ~319 KB


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Metallic/2.5"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def existing_real_mods():
    """Returns set of mod IDs already present as real (>500 KB) .dylibs in compiled-mods."""
    res = subprocess.run(
        ["gh", "release", "view", "compiled-mods", "--json", "assets"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return set()
    data = json.loads(res.stdout)
    done = set()
    for a in data.get("assets", []):
        name = a.get("name", "")
        size = a.get("size", 0)
        if name.endswith(".dylib") and size >= MIN_REAL_DYLIB_BYTES:
            done.add(name[:-len(".dylib")].lower())
    return done


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=25, help="Max mods to attempt per run")
    parser.add_argument("--offset", type=int, default=0, help="Start offset in remaining mods list")
    parser.add_argument("--only-native", action="store_true", help="Only compile kind=native-mod")
    parser.add_argument("--force", action="store_true", help="Recompile mods even if already in compiled-mods")
    args = parser.parse_args()

    index = fetch_json(INDEX_URL)
    mirror_base = index.get("mirror_base", "https://horizon-mirror.nikitagrimm.de/mods").rstrip("/")
    # A mixin mod's mixins can't go into a dylib, so new ones are left out. Those that already
    # have a dylib in the release are still renewed, or they would stay on an old Horizon.
    released = existing_real_mods()
    all_mods = [
        m for m in index.get("mods", [])
        if m.get("kind") in (("native-mod",) if args.only_native else ("native-mod", "mod"))
        and m.get("file")
        and (not m.get("uses_mixins", False) or m.get("id", "").lower() in released)
    ]

    done = set() if args.force else released
    pending = [m for m in all_mods if m.get("id", "").lower() not in done]
    print(f"[*] Mirror mods: {len(all_mods)} total, {len(done)} already real wire_guest, {len(pending)} pending.")

    batch = pending[args.offset : args.offset + args.limit]
    print(f"[*] Processing batch of {len(batch)} mod(s) (offset={args.offset}, limit={args.limit})...")

    os.makedirs("_mirror_dl", exist_ok=True)
    os.makedirs("artifacts", exist_ok=True)
    subprocess.run(
        ["gh", "release", "create", "compiled-mods", "--title", "Compiled Mods Cache",
         "--notes", "Automated precompiled iOS arm64 dylib mod binaries for Horizon Rust."],
        capture_output=True,
    )

    ok_mods = []
    skipped_mods = []

    for m in batch:
        mod_id = m["id"]
        fname = m["file"]
        dl_url = f"{mirror_base}/files/{urllib.parse.quote(fname)}"
        local_hmod = os.path.join("_mirror_dl", fname)
        print(f"\n=== [{mod_id}] Downloading {dl_url} ===")
        try:
            req = urllib.request.Request(dl_url, headers={"User-Agent": "Metallic/2.5"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(local_hmod, "wb") as out:
                out.write(resp.read())
        except Exception as e:
            print(f"[!] Download failed for {mod_id}: {e}")
            skipped_mods.append((mod_id, "download_failed"))
            continue

        sha256 = hashlib.sha256(open(local_hmod, "rb").read()).hexdigest()
        dylib_path = os.path.join("artifacts", f"{mod_id}.dylib")
        if os.path.exists(dylib_path):
            os.remove(dylib_path)

        res = subprocess.run(
            [sys.executable, "scripts/convert_hnmod.py", "--real-only", "--input", local_hmod, "--output", "artifacts"],
            check=False,
        )
        if res.returncode == 0 and os.path.exists(dylib_path) and os.path.getsize(dylib_path) >= MIN_REAL_DYLIB_BYTES:
            id_zip = os.path.join("artifacts", f"{mod_id}.zip")
            hash_zip = os.path.join("artifacts", f"{sha256}.zip")
            for zp in (id_zip, hash_zip):
                with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.write(dylib_path, arcname=os.path.basename(dylib_path))
            up = subprocess.run(
                ["gh", "release", "upload", "compiled-mods", dylib_path, id_zip, hash_zip, "--clobber"],
                check=False,
            )
            if up.returncode == 0:
                print(f"[✓] Uploaded real wire_guest {mod_id}.dylib ({os.path.getsize(dylib_path) / 1024:.1f} KB)")
                ok_mods.append(mod_id)
            else:
                skipped_mods.append((mod_id, "upload_failed"))
        else:
            sz = os.path.getsize(dylib_path) if os.path.exists(dylib_path) else 0
            print(f"[!] Skipped uploading {mod_id} (did not produce real wire_guest dylib; size={sz})")
            skipped_mods.append((mod_id, f"stub_or_failed({sz})"))

        try:
            os.remove(local_hmod)
        except OSError:
            pass

    print(f"\n=== BATCH SUMMARY: {len(ok_mods)} uploaded, {len(skipped_mods)} skipped ===")
    print("Uploaded:", ok_mods)
    if skipped_mods:
        print("Skipped:", skipped_mods)


if __name__ == "__main__":
    main()
