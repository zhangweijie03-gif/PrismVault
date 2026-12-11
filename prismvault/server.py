# -*- coding: utf-8 -*-
"""
PrismVault Local HTTP Server — Pure Python stdlib, multi-vault, cross-platform.
"""
import os
import sys
import re
import json
import time
import shutil
import sqlite3
import hashlib
import threading
import subprocess
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__
from .vault_manager import VaultManager, TEMPLATES
from .indexer import VaultIndexer, init_db
from .exporter import export_items
from . import media_parser as mp
from . import ai_engine

HERE = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(HERE, "web")

MIME_MAP = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".pdf": "application/pdf",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".woff2": "font/woff2",
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".obj": "text/plain; charset=utf-8",
    ".stl": "model/stl",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
}

VM = VaultManager()
_INDEXERS = {}
_IDX_LOCK = threading.Lock()


def _first(q, k, default=""):
    v = q.get(k)
    if not v:
        return default
    return v[0] if isinstance(v, list) else str(v)


def _like_esc(s):
    return (s or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_active_paths():
    v = VM.active_vault()
    if not v:
        return None, None
    paths = VM.vault_paths(v["id"])
    init_db(paths["db"], v.get("template", "creative"))
    return v, paths


def get_indexer(vid, paths):
    with _IDX_LOCK:
        ix = _INDEXERS.get(vid)
        if ix is None:
            ix = VaultIndexer(paths, VM.global_config())
            _INDEXERS[vid] = ix
        return ix


def open_db(db_path):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def reveal_in_os(path):
    p = os.path.normpath(path)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
            ole32 = ctypes.windll.ole32
            shell32 = ctypes.windll.shell32
            shell32.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
            shell32.ILCreateFromPathW.restype = ctypes.c_void_p
            shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
            shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
            shell32.ILFree.argtypes = [ctypes.c_void_p]
            hr_i = ole32.CoInitialize(None)
            try:
                pidl = shell32.ILCreateFromPathW(p)
                if pidl:
                    try:
                        if shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0) == 0:
                            return
                    finally:
                        shell32.ILFree(pidl)
            finally:
                if hr_i in (0, 1):
                    ole32.CoUninitialize()
        except Exception:
            pass
        subprocess.Popen(f'explorer.exe /select,"{p}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", p])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(p)])


def open_external_file(path, player_path=""):
    p = os.path.normpath(path)
    kind = mp.media_kind(p)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)
        except Exception:
            pass
        if kind == "video" and player_path and os.path.isfile(player_path):
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 1
            subprocess.Popen([player_path, p], startupinfo=si, close_fds=True)
            return "player"
        os.startfile(p)
        return "default"
    elif sys.platform == "darwin":
        subprocess.Popen(["open", p])
    else:
        subprocess.Popen(["xdg-open", p])
    return "default"


def build_where(q, conn=None):
    where, args = [], []
    smart_id = _first(q, "smart")
    if smart_id and smart_id.isdigit() and conn is not None:
        r = conn.execute("SELECT rules FROM smart_folders WHERE id=?", (int(smart_id),)).fetchone()
        if r and r["rules"]:
            try:
                rules = json.loads(r["rules"])
                q = dict(q)
                for rk, rv in rules.items():
                    if rk not in q and rv:
                        q[rk] = [str(rv)]
            except Exception:
                pass

    kw = _first(q, "q").strip()
    if kw:
        for term in kw.split():
            pat = "%" + _like_esc(term) + "%"
            where.append("(name LIKE ? ESCAPE '\\' OR session LIKE ? ESCAPE '\\' OR category LIKE ? ESCAPE '\\' OR user_tags LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\')")
            args += [pat, pat, pat, pat, pat]

    for k, col in (("media", "media"), ("category", "category"), ("session", "session"), ("role", "role"), ("color_label", "color_label")):
        v = _first(q, k)
        if v:
            where.append(f"{col} = ?")
            args.append(v)

    ctag = _first(q, "color_tag")
    if ctag:
        where.append("(',' || color_tags || ',') LIKE ?")
        args.append(f"%,{ctag},%")

    if _first(q, "star") == "1":
        where.append("star = 1")

    res = _first(q, "res")
    if res == "4k":
        where.append("MAX(width, height) >= 3800")
    elif res == "1080p":
        where.append("MAX(width, height) >= 1800 AND MAX(width, height) < 3800")

    orient = _first(q, "orient")
    if orient == "port":
        where.append("height > width AND width > 0")
    elif orient == "land":
        where.append("width >= height AND width > 0")

    fps_min = _first(q, "fps_min")
    if fps_min:
        try:
            where.append("fps >= ?")
            args.append(float(fps_min))
        except Exception:
            pass

    dur = _first(q, "dur")
    if dur == "sfx":
        where.append("duration > 0 AND duration <= 15")
    elif dur == "bgm":
        where.append("duration > 15")
    elif dur == "short":
        where.append("duration > 0 AND duration <= 10")
    elif dur == "mid":
        where.append("duration > 10 AND duration <= 60")
    elif dur == "long":
        where.append("duration > 60")

    col_id = _first(q, "collection")
    if col_id and col_id.isdigit():
        where.append("id IN (SELECT item_id FROM collection_items WHERE collection_id = ?)")
        args.append(int(col_id))

    return ("WHERE " + " AND ".join(where)) if where else "", args


def row_dict(r):
    d = dict(r)
    for jf in ("palette", "waveform"):
        try:
            d[jf] = json.loads(d.get(jf) or "[]")
        except Exception:
            d[jf] = []
    return d


class PrismHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _json(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, raw, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _serve_file(self, path, ctype=None, cache=None):
        if not path or not os.path.isfile(path):
            return self._send(404, b"not found")
        ext = os.path.splitext(path)[1].lower()
        ct = ctype or MIME_MAP.get(ext, "application/octet-stream")
        sz = os.path.getsize(path)
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            part = rng[6:].split(",")[0].strip()
            s, e = part.split("-", 1)
            start = int(s) if s else max(0, sz - int(e))
            end = int(e) if e else sz - 1
            start = max(0, min(start, sz - 1))
            end = max(start, min(end, sz - 1))
            length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", ct)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{sz}")
            self.send_header("Content-Length", str(length))
            if cache:
                self.send_header("Cache-Control", cache)
            self.end_headers()
            if self.command != "HEAD":
                with open(path, "rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(65536, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
            return
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(sz))
        if cache:
            self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            with open(path, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 65536)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if path in ("/", "/index.html"):
                return self._serve_file(os.path.join(WEB_DIR, "index.html"), "text/html; charset=utf-8", "no-store")
            if path.startswith("/web/"):
                rel = os.path.normpath(path[5:]).lstrip("\\/")
                fp = os.path.join(WEB_DIR, rel)
                if not os.path.abspath(fp).startswith(os.path.abspath(WEB_DIR)):
                    return self._send(403, b"forbidden")
                return self._serve_file(fp)
            if path == "/api/vaults":
                return self._json({
                    "version": __version__,
                    "active": VM.active_vault(),
                    "vaults": VM.list_vaults(),
                    "needs_onboarding": VM.needs_onboarding(),
                    "templates": list(TEMPLATES.values()),
                })

            v, paths = get_active_paths()
            if path == "/api/sync/status":
                if not v:
                    return self._json({"running": False})
                return self._json(get_indexer(v["id"], paths).status())
            if not v:
                return self._json({"error": "no active vault", "needs_onboarding": True}, 400)

            if path.startswith("/thumb/"):
                nm = os.path.basename(path[7:])
                return self._serve_file(os.path.join(paths["thumbs"], nm), "image/webp", "public, max-age=86400")
            if path.startswith("/media/"):
                iid = int(path[7:])
                conn = open_db(paths["db"])
                r = conn.execute("SELECT path FROM items WHERE id=?", (iid,)).fetchone()
                conn.close()
                if not r:
                    return self._send(404, b"not found")
                return self._serve_file(r["path"])
            if path.startswith("/api/sprite/"):
                iid = int(path[12:])
                conn = open_db(paths["db"])
                r = conn.execute("SELECT path, duration, media FROM items WHERE id=?", (iid,)).fetchone()
                conn.close()
                if not r or r["media"] != "video":
                    return self._send(404, b"no sprite")
                sp = os.path.join(paths["sprites"], hashlib.md5(r["path"].encode("utf-8")).hexdigest() + ".webp")
                if os.path.isfile(sp) and os.path.getsize(sp) > 800:
                    return self._serve_file(sp, "image/webp", "public, max-age=604800")
                if mp.extract_sprite_sheet(r["path"], sp, r["duration"], VM.global_config()["ffmpeg"]):
                    return self._serve_file(sp, "image/webp", "public, max-age=604800")
                return self._send(404, b"sprite failed")
            if path == "/api/items":
                conn = open_db(paths["db"])
                sql_w, args = build_where(q, conn)
                sort = _first(q, "sort", "day_desc")
                order = {
                    "day_desc": "shot_day DESC, shot_at DESC, id DESC",
                    "day_asc": "shot_day ASC, shot_at ASC, id ASC",
                    "size_desc": "size DESC",
                    "dur_desc": "duration DESC",
                    "name_asc": "name ASC",
                }.get(sort, "shot_day DESC, shot_at DESC, id DESC")
                limit = min(int(_first(q, "limit", "120")), 600)
                offset = int(_first(q, "offset", "0"))
                total = conn.execute("SELECT COUNT(*) FROM items " + sql_w, args).fetchone()[0]
                rows = conn.execute(
                    f"SELECT * FROM items {sql_w} ORDER BY {order} LIMIT ? OFFSET ?",
                    args + [limit, offset],
                ).fetchall()
                conn.close()
                return self._json({"total": total, "items": [row_dict(r) for r in rows], "offset": offset, "limit": limit})
            if path == "/api/facets":
                conn = open_db(paths["db"])
                total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
                cats = [{"name": r[0], "n": r[1]} for r in conn.execute("SELECT category, COUNT(*) n FROM items GROUP BY category ORDER BY n DESC")]
                medias = {r[0]: r[1] for r in conn.execute("SELECT media, COUNT(*) FROM items GROUP BY media")}
                cols = [{"id": r[0], "name": r[1], "n": r[2]} for r in conn.execute(
                    "SELECT c.id, c.name, COUNT(ci.item_id) FROM collections c LEFT JOIN collection_items ci ON ci.collection_id=c.id GROUP BY c.id ORDER BY c.created_at ASC"
                )]
                smarts = [{"id": r[0], "name": r[1], "rules": json.loads(r[2] or "{}")} for r in conn.execute(
                    "SELECT id, name, rules FROM smart_folders ORDER BY created_at ASC"
                )]
                conn.close()
                return self._json({"total": total, "categories": cats, "medias": medias, "collections": cols, "smart_folders": smarts})
            if path == "/api/similar":
                iid = int(_first(q, "id", "0") or 0)
                sim_ids, method = ai_engine.find_similar_items(paths["db"], iid, limit=24)
                if not sim_ids:
                    return self._json({"items": [], "method": method})
                conn = open_db(paths["db"])
                ph = ",".join("?" for _ in sim_ids)
                by_id = {int(r["id"]): row_dict(r) for r in conn.execute(f"SELECT * FROM items WHERE id IN ({ph})", sim_ids)}
                conn.close()
                return self._json({"items": [by_id[i] for i in sim_ids if i in by_id], "method": method})
            if path == "/api/reveal":
                iid = int(_first(q, "id", "0") or 0)
                conn = open_db(paths["db"])
                r = conn.execute("SELECT path FROM items WHERE id=?", (iid,)).fetchone()
                conn.close()
                if not r or not os.path.exists(r["path"]):
                    return self._json({"error": "文件不存在"}, 404)
                reveal_in_os(r["path"])
                return self._json({"ok": True, "path": r["path"]})
            if path == "/api/open":
                iid = int(_first(q, "id", "0") or 0)
                conn = open_db(paths["db"])
                r = conn.execute("SELECT path FROM items WHERE id=?", (iid,)).fetchone()
                conn.close()
                if not r or not os.path.exists(r["path"]):
                    return self._json({"error": "文件不存在"}, 404)
                how = open_external_file(r["path"], VM.global_config()["player"])
                return self._json({"ok": True, "how": how})
            return self._send(404, b"not found")
        except Exception as ex:
            return self._json({"error": str(ex)}, 500)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}
        try:
            if path == "/api/vaults/create":
                entry = VM.create_vault(body.get("name"), body.get("template", "creative"), body.get("roots") or [])
                paths = VM.vault_paths(entry["id"])
                init_db(paths["db"], entry["template"])
                if entry["roots"]:
                    get_indexer(entry["id"], paths).start_sync(entry["roots"])
                return self._json({"ok": True, "vault": entry})
            if path == "/api/vaults/switch":
                entry = VM.switch_vault(body.get("id"))
                if not entry:
                    return self._json({"error": "vault not found"}, 404)
                paths = VM.vault_paths(entry["id"])
                init_db(paths["db"], entry["template"])
                return self._json({"ok": True, "vault": entry})
            if path == "/api/vaults/update":
                entry = VM.update_vault(body.get("id") or VM.active_id(), body.get("name"), body.get("roots"), body.get("presets"))
                if not entry:
                    return self._json({"error": "vault not found"}, 404)
                return self._json({"ok": True, "vault": entry})

            v, paths = get_active_paths()
            if not v:
                return self._json({"error": "no active vault"}, 400)

            if path == "/api/sync":
                started = get_indexer(v["id"], paths).start_sync(v.get("roots") or [], body.get("target") or "")
                return self._json({"ok": True, "started": started})
            if path == "/api/star":
                conn = open_db(paths["db"])
                conn.execute("UPDATE items SET star=? WHERE id=?", (1 if body.get("star") else 0, int(body.get("id") or 0)))
                conn.commit()
                conn.close()
                return self._json({"ok": True})
            if path == "/api/collections":
                nm = (body.get("name") or "").strip()[:40]
                if not nm:
                    return self._json({"error": "名称不能为空"}, 400)
                conn = open_db(paths["db"])
                conn.execute("INSERT OR IGNORE INTO collections (name, created_at) VALUES (?, ?)", (nm, time.time()))
                row = conn.execute("SELECT id, name FROM collections WHERE name=?", (nm,)).fetchone()
                conn.commit()
                conn.close()
                return self._json({"ok": True, "id": row["id"], "name": row["name"]})
            if path == "/api/collections/items":
                cid = int(body.get("collection_id") or 0)
                ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()]
                action = body.get("action", "add")
                conn = open_db(paths["db"])
                if action == "remove":
                    conn.executemany("DELETE FROM collection_items WHERE collection_id=? AND item_id=?", [(cid, i) for i in ids])
                else:
                    now = time.time()
                    conn.executemany("INSERT OR IGNORE INTO collection_items (collection_id, item_id, added_at) VALUES (?, ?, ?)", [(cid, i, now) for i in ids])
                conn.commit()
                conn.close()
                return self._json({"ok": True, "count": len(ids)})
            if path == "/api/export":
                conn = open_db(paths["db"])
                ids = [int(x) for x in (body.get("ids") or []) if str(x).isdigit()]
                if ids:
                    ph = ",".join("?" for _ in ids)
                    rows = conn.execute(f"SELECT path, name, rel FROM items WHERE id IN ({ph})", ids).fetchall()
                elif body.get("collection_id"):
                    rows = conn.execute(
                        "SELECT i.path, i.name, i.rel FROM items i JOIN collection_items ci ON ci.item_id=i.id WHERE ci.collection_id=?",
                        (int(body["collection_id"]),),
                    ).fetchall()
                elif body.get("category"):
                    rows = conn.execute("SELECT path, name, rel FROM items WHERE category=?", (body["category"],)).fetchall()
                elif body.get("session"):
                    rows = conn.execute("SELECT path, name, rel FROM items WHERE session=?", (body["session"],)).fetchall()
                else:
                    rows = []
                conn.close()
                res = export_items(
                    [dict(r) for r in rows],
                    mode=body.get("mode", "hardlink"),
                    dest_root=(body.get("dest_root") or "").strip(),
                    folder_name=(body.get("folder_name") or "").strip(),
                    preserve_tree=bool(body.get("preserve_tree")),
                )
                if res.get("ok") and body.get("open_after", True):
                    try:
                        reveal_in_os(res["path"])
                    except Exception:
                        pass
                return self._json(res)
            if path == "/api/clip":
                url = (body.get("url") or "").strip()
                if not url:
                    return self._json({"error": "missing url"}, 400)
                req = urllib.request.Request(url, headers={"User-Agent": "PrismVault/1.0"})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = resp.read()
                    ct = resp.headers.get("Content-Type", "")
                ext = ".jpg"
                if "png" in ct:
                    ext = ".png"
                elif "webp" in ct:
                    ext = ".webp"
                elif "svg" in ct:
                    ext = ".svg"
                fname = "clip_" + time.strftime("%Y%m%d_%H%M%S") + "_" + hashlib.md5(url.encode()).hexdigest()[:6] + ext
                dst = os.path.join(paths["inbox"], fname)
                with open(dst, "wb") as f:
                    f.write(data)
                if paths["inbox"] not in (v.get("roots") or []):
                    VM.update_vault(v["id"], roots=(v.get("roots") or []) + [paths["inbox"]])
                get_indexer(v["id"], paths).start_sync(VM.active_vault()["roots"], paths["inbox"])
                return self._json({"ok": True, "saved": dst})
            return self._send(404, b"not found")
        except Exception as ex:
            return self._json({"error": str(ex)}, 500)


def run_server(port=None):
    cfg = VM.global_config()
    p = int(port or cfg["port"] or 8788)
    host = "0.0.0.0" if cfg["lan"] else "127.0.0.1"
    srv = ThreadingHTTPServer((host, p), PrismHandler)
    srv.daemon_threads = True
    print(f"PrismVault v{__version__} running at http://127.0.0.1:{p}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    args = ap.parse_args()
    run_server(args.port or None)
