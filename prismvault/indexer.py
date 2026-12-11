# -*- coding: utf-8 -*-
"""
Zero-Copy Incremental Indexer for PrismVault.
- Universal "Directory-as-Category" taxonomy (works for ANY industry, personal photo album, or SFX library).
- Never moves, copies, or modifies original files.
- Generates WebP thumbnails, 5-color palettes, audio waveforms, and fast 16KB content hashes.
"""
import os
import re
import json
import time
import hashlib
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import media_parser as mp
from .vault_manager import TEMPLATES

SKIP_DIRS = {
    "node_modules", ".git", "$RECYCLE.BIN", "System Volume Information",
    "__pycache__", "__MACOSX", ".Trash", "Thumbs", ".thumbnails",
}

FINAL_HINT = re.compile(r"成片|定版|终版|final|export|render|master|output", re.I)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE,
  root TEXT NOT NULL,
  rel TEXT NOT NULL,
  name TEXT NOT NULL,
  ext TEXT NOT NULL,
  media TEXT NOT NULL,
  size INTEGER DEFAULT 0,
  mtime REAL DEFAULT 0,
  duration REAL DEFAULT 0,
  width INTEGER DEFAULT 0,
  height INTEGER DEFAULT 0,
  codec TEXT DEFAULT '',
  fps REAL DEFAULT 0,
  shot_day TEXT DEFAULT '',
  shot_at TEXT DEFAULT '',
  category TEXT DEFAULT '',
  session TEXT DEFAULT '',
  role TEXT DEFAULT '',
  thumb TEXT DEFAULT '',
  palette TEXT DEFAULT '[]',
  color_tags TEXT DEFAULT '',
  waveform TEXT DEFAULT '[]',
  user_tags TEXT DEFAULT '',
  note TEXT DEFAULT '',
  star INTEGER DEFAULT 0,
  color_label TEXT DEFAULT '',
  content_hash TEXT DEFAULT '',
  indexed_at REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_items_media ON items(media);
CREATE INDEX IF NOT EXISTS idx_items_cat ON items(category);
CREATE INDEX IF NOT EXISTS idx_items_day ON items(shot_day);
CREATE INDEX IF NOT EXISTS idx_items_session ON items(session);
CREATE INDEX IF NOT EXISTS idx_items_hash ON items(content_hash);

CREATE TABLE IF NOT EXISTS collections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS collection_items (
  collection_id INTEGER NOT NULL,
  item_id INTEGER NOT NULL,
  added_at REAL NOT NULL,
  PRIMARY KEY (collection_id, item_id)
);
CREATE TABLE IF NOT EXISTS smart_folders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  rules TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS item_embeddings (
  item_id INTEGER PRIMARY KEY,
  emb BLOB NOT NULL,
  model TEXT NOT NULL,
  updated REAL NOT NULL
);
"""


def init_db(db_path, template="creative"):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA_SQL)
    tpl = TEMPLATES.get(template) or TEMPLATES["creative"]
    now = time.time()
    if conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0] == 0:
        for idx, nm in enumerate(tpl.get("collections") or []):
            conn.execute("INSERT OR IGNORE INTO collections (name, created_at) VALUES (?, ?)", (nm, now + idx))
    if conn.execute("SELECT COUNT(*) FROM smart_folders").fetchone()[0] == 0:
        for idx, sf in enumerate(tpl.get("smart_folders") or []):
            conn.execute(
                "INSERT OR IGNORE INTO smart_folders (name, rules, created_at) VALUES (?, ?, ?)",
                (sf["name"], json.dumps(sf["rules"], ensure_ascii=False), now + idx),
            )
    conn.commit()
    conn.close()


def fast_content_hash(path, size):
    """16KB head + mid + tail SHA256 for near-instant duplicate detection."""
    try:
        h = hashlib.sha256()
        h.update(str(size).encode("ascii"))
        chunk = 16384
        with open(path, "rb") as f:
            h.update(f.read(chunk))
            if size > chunk * 3:
                f.seek(size // 2)
                h.update(f.read(chunk))
            if size > chunk:
                f.seek(max(0, size - chunk))
                h.update(f.read(chunk))
        return h.hexdigest()[:24]
    except Exception:
        return ""


def _resolve_category(root, rel):
    """Directory-as-Category: top-level subfolder under root (or root basename if file is at root)."""
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    if len(parts) >= 2:
        return parts[0]
    return os.path.basename(root.rstrip("\\/")) or "根目录"


def _resolve_role(media, session, name, duration):
    if media == "photo":
        return "照片"
    if media in ("design", "model3d"):
        return os.path.splitext(name)[1].upper().lstrip(".")
    if media == "audio":
        return "短音效" if (duration and duration <= 15.0) else "音乐 BGM"
    if FINAL_HINT.search(session + "/" + name):
        return "成片"
    return "拍摄素材"


class VaultIndexer:
    def __init__(self, vault_paths, global_cfg):
        self.paths = vault_paths
        self.cfg = global_cfg
        self._lock = threading.Lock()
        self.state = {
            "running": False, "scanned": 0, "added": 0, "updated": 0,
            "removed": 0, "skipped": 0, "lastSync": 0.0, "lastError": "",
        }

    def status(self):
        with self._lock:
            return dict(self.state)

    def start_sync(self, roots, target_dir=""):
        with self._lock:
            if self.state["running"]:
                return False
            self.state["running"] = True
            self.state["lastError"] = ""
        t = threading.Thread(target=self._run, args=(list(roots or []), target_dir), daemon=True)
        t.start()
        return True

    def _walk(self, scan_dir, root):
        found = []
        stack = [scan_dir]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            if e.is_symlink():
                                continue
                            if e.is_dir(follow_symlinks=False):
                                if e.name in SKIP_DIRS or e.name.startswith((".", "~$")):
                                    continue
                                stack.append(e.path)
                            else:
                                ext = os.path.splitext(e.name)[1].lower()
                                if ext not in mp.ALL_MEDIA_EXT or e.name.startswith((".", "~$")):
                                    continue
                                st = e.stat(follow_symlinks=False)
                                if ext in mp.PHOTO_EXT and st.st_size < mp.MIN_IMAGE_BYTES:
                                    continue
                                rel = os.path.relpath(e.path, root).replace("\\", "/")
                                found.append((root, e.path, rel, st.st_size, st.st_mtime))
                        except Exception:
                            continue
            except Exception:
                continue
        return found

    def _process_one(self, item):
        root, path, rel, sz, mt = item
        name = os.path.basename(path)
        ext = os.path.splitext(name)[1].lower()
        media = mp.media_kind(ext)
        rel_dir = os.path.dirname(rel).replace("\\", "/")
        session = rel_dir or os.path.basename(root.rstrip("\\/")) or "根目录"
        cat = _resolve_category(root, rel)

        dur = 0.0
        w = h = 0
        codec = ""
        fps = 0.0
        shot_day = time.strftime("%Y-%m-%d", time.localtime(mt))
        shot_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mt))
        palette = []
        color_tags = []
        waveform = []

        hname = hashlib.md5(path.encode("utf-8")).hexdigest() + ".webp"
        tp = os.path.join(self.paths["thumbs"], hname)
        thumb = ""
        bgr = None

        if media == "video":
            j = mp.probe_media(path, self.cfg["ffprobe"])
            if j:
                fmt = j.get("format") or {}
                try:
                    dur = float(fmt.get("duration") or 0.0)
                except Exception:
                    dur = 0.0
                ct = (fmt.get("tags") or {}).get("creation_time")
                if ct and len(str(ct)) >= 10 and str(ct)[:4].isdigit() and 2000 <= int(str(ct)[:4]) <= 2035:
                    shot_day = str(ct)[:10]
                    shot_at = str(ct)[:19].replace("T", " ")
                for s in j.get("streams") or []:
                    if s.get("width"):
                        w, h = int(s["width"]), int(s.get("height") or 0)
                        codec = s.get("codec_name") or ""
                        fps = mp.parse_fps(s.get("avg_frame_rate"))
                        break
            bgr = mp.extract_video_thumb(path, tp, dur, self.cfg["ffmpeg"])
            if bgr is not None:
                thumb = hname
        elif media == "photo":
            ex_d, ex_at = mp.read_exif_date(path)
            if ex_d:
                shot_day, shot_at = ex_d, ex_at
            bgr, w, h = mp.extract_photo_thumb(path, tp)
            codec = "image"
            if bgr is not None:
                thumb = hname
        elif media == "design":
            codec = ext.lstrip(".")
            if ext in mp.PSD_EXT:
                bgr, w, h = mp.extract_psd_thumb(path, tp)
                if bgr is not None:
                    thumb = hname
            elif ext in mp.PDF_EXT:
                bgr, w, h = mp.extract_pdf_thumb(path, tp)
                if bgr is not None:
                    thumb = hname
        elif media == "model3d":
            codec = ext.lstrip(".")
        elif media == "audio":
            j = mp.probe_media(path, self.cfg["ffprobe"])
            if j:
                fmt = j.get("format") or {}
                try:
                    dur = float(fmt.get("duration") or 0.0)
                except Exception:
                    dur = 0.0
                for s in j.get("streams") or []:
                    if s.get("codec_type") == "audio":
                        codec = s.get("codec_name") or ext.lstrip(".")
                        break
            waveform = mp.extract_audio_waveform(path, self.cfg["ffmpeg"], bars=64)

        if bgr is not None:
            palette, color_tags = mp.extract_palette(bgr, k=5)

        role = _resolve_role(media, session, name, dur)
        chash = fast_content_hash(path, sz)
        return {
            "path": path, "root": root, "rel": rel, "name": name, "ext": ext, "media": media,
            "size": sz, "mtime": mt, "duration": round(dur, 2), "width": w, "height": h,
            "codec": codec, "fps": fps, "shot_day": shot_day, "shot_at": shot_at,
            "category": cat, "session": session, "role": role, "thumb": thumb,
            "palette": json.dumps(palette), "color_tags": ",".join(color_tags),
            "waveform": json.dumps(waveform), "content_hash": chash, "indexed_at": time.time(),
        }

    def _run(self, roots, target_dir):
        try:
            all_files = []
            jobs = [(r, target_dir if target_dir else r) for r in roots if os.path.isdir(target_dir if target_dir else r)]
            if target_dir:
                jobs = jobs[:1]
            for root, scan_dir in jobs:
                all_files.extend(self._walk(scan_dir, root))

            conn = sqlite3.connect(self.paths["db"], timeout=60)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=60000")

            existing = {r["path"]: dict(r) for r in conn.execute("SELECT id, path, size, mtime FROM items").fetchall()}
            seen = set()
            todo = []
            skipped = 0
            for item in all_files:
                _, p, _, sz, mt = item
                seen.add(p)
                old = existing.get(p)
                if old and old["size"] == sz and abs((old["mtime"] or 0.0) - mt) < 1.5:
                    skipped += 1
                    continue
                todo.append(item)

            missing = [p for p in existing if p not in seen and (not target_dir or p.startswith(target_dir))]
            if len(missing) > 200 and len(missing) > 0.3 * max(1, len(existing)):
                missing = []  # Offline drive fuse

            added = updated = removed = 0
            with ThreadPoolExecutor(max_workers=4) as ex:
                futs = [ex.submit(self._process_one, it) for it in todo]
                for fut in as_completed(futs):
                    try:
                        rec = fut.result()
                    except Exception:
                        continue
                    is_new = rec["path"] not in existing
                    conn.execute(
                        """INSERT INTO items (
                             path, root, rel, name, ext, media, size, mtime, duration, width, height,
                             codec, fps, shot_day, shot_at, category, session, role, thumb,
                             palette, color_tags, waveform, content_hash, indexed_at
                           ) VALUES (
                             :path,:root,:rel,:name,:ext,:media,:size,:mtime,:duration,:width,:height,
                             :codec,:fps,:shot_day,:shot_at,:category,:session,:role,:thumb,
                             :palette,:color_tags,:waveform,:content_hash,:indexed_at
                           )
                           ON CONFLICT(path) DO UPDATE SET
                             size=excluded.size, mtime=excluded.mtime, duration=excluded.duration,
                             width=excluded.width, height=excluded.height, codec=excluded.codec,
                             fps=excluded.fps, shot_day=excluded.shot_day, shot_at=excluded.shot_at,
                             category=excluded.category, session=excluded.session, role=excluded.role,
                             thumb=CASE WHEN excluded.thumb!='' THEN excluded.thumb ELSE items.thumb END,
                             palette=excluded.palette, color_tags=excluded.color_tags,
                             waveform=excluded.waveform, content_hash=excluded.content_hash,
                             indexed_at=excluded.indexed_at""",
                        rec,
                    )
                    if is_new:
                        added += 1
                    else:
                        updated += 1
                    if (added + updated) % 40 == 0:
                        conn.commit()

            for p in missing:
                conn.execute("DELETE FROM items WHERE path=?", (p,))
                removed += 1
            conn.commit()
            conn.close()

            with self._lock:
                self.state.update({
                    "running": False, "scanned": len(all_files), "added": added,
                    "updated": updated, "removed": removed, "skipped": skipped,
                    "lastSync": time.time(), "lastError": "",
                })
        except Exception as ex:
            with self._lock:
                self.state["running"] = False
                self.state["lastError"] = str(ex)
