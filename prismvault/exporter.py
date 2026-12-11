# -*- coding: utf-8 -*-
"""
One-Click Export Engine for PrismVault.
Exports selected assets, entire projects/folders, collections, or smart folders via:
  - hardlink: Zero-extra-space NTFS/APFS hardlinks (auto-fallback to copy cross-drive)
  - copy:     Real standalone file copies (for USB drives / colleagues / archiving)
  - zip:      Single compressed .zip package (for clients / cloud / chat delivery)
Supports both flat export and preserve-directory-tree export.
"""
import os
import re
import time
import shutil
import zipfile


def _safe_name(name):
    s = re.sub(r'[<>:"/\\|?*]+', "_", (name or "").strip()).strip(". ")
    return s[:80] or ("PrismVault_Export_" + time.strftime("%Y%m%d_%H%M%S"))


def _unique_path(dest_dir, filename):
    cand = os.path.join(dest_dir, filename)
    if not os.path.exists(cand):
        return cand
    stem, ext = os.path.splitext(filename)
    n = 2
    while True:
        cand = os.path.join(dest_dir, f"{stem}_{n}{ext}")
        if not os.path.exists(cand):
            return cand
        n += 1


def export_items(items, mode="hardlink", dest_root="", folder_name="", preserve_tree=False):
    """
    items: list of dicts with keys ('path', 'name', 'rel')
    mode: 'hardlink' | 'copy' | 'zip'
    """
    valid = [x for x in items if x.get("path") and os.path.isfile(x["path"])]
    if not valid:
        return {"error": "没有可导出的有效本地文件"}

    folder = _safe_name(folder_name or ("导出_" + time.strftime("%Y%m%d_%H%M%S")))
    if not dest_root:
        # Default to "<drive>:\PrismVault_Exports" on the same drive as the first file for instant hardlinks
        drive = os.path.splitdrive(valid[0]["path"])[0]
        dest_root = os.path.join(drive + os.sep, "PrismVault_Exports") if drive else os.path.expanduser("~/Desktop/PrismVault_Exports")
    os.makedirs(dest_root, exist_ok=True)

    if mode == "zip":
        zip_path = _unique_path(dest_root, folder + ".zip")
        packed = 0
        failed = []
        used_arc = set()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED) as zf:
            for it in valid:
                src = it["path"]
                arc = (it.get("rel") or it["name"]).replace("\\", "/").lstrip("/") if preserve_tree else it["name"]
                if arc in used_arc:
                    stem, ext = os.path.splitext(arc)
                    k = 2
                    while f"{stem}_{k}{ext}" in used_arc:
                        k += 1
                    arc = f"{stem}_{k}{ext}"
                used_arc.add(arc)
                try:
                    zf.write(src, arcname=arc)
                    packed += 1
                except Exception as ex:
                    failed.append({"name": it["name"], "error": str(ex)})
        return {
            "ok": True, "mode": "zip", "path": zip_path, "dir": dest_root,
            "exported": packed, "linked": 0, "copied": packed, "failed": failed,
        }

    out_dir = _unique_path(dest_root, folder)
    os.makedirs(out_dir, exist_ok=True)
    linked = 0
    copied = 0
    failed = []

    for it in valid:
        src = it["path"]
        if preserve_tree and it.get("rel"):
            rel_dir = os.path.dirname(it["rel"].replace("/", os.sep))
            target_dir = os.path.join(out_dir, rel_dir) if rel_dir else out_dir
            os.makedirs(target_dir, exist_ok=True)
        else:
            target_dir = out_dir
        dst = _unique_path(target_dir, os.path.basename(src))
        try:
            if mode == "hardlink":
                try:
                    os.link(src, dst)
                    linked += 1
                except OSError:
                    # Cross-drive fallback to copy
                    shutil.copy2(src, dst)
                    copied += 1
            else:
                shutil.copy2(src, dst)
                copied += 1
        except Exception as ex:
            failed.append({"name": it["name"], "error": str(ex)})

    return {
        "ok": True, "mode": mode, "path": out_dir, "dir": out_dir,
        "exported": linked + copied, "linked": linked, "copied": copied, "failed": failed,
    }
