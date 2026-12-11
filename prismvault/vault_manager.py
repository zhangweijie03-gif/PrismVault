# -*- coding: utf-8 -*-
"""
Multi-Vault Manager for PrismVault.
Manages isolated vaults (e.g., Creative Library, Video Footage, Family Album),
preset templates, smart folders, and portable zero-hardcoded-path configuration.
"""
import os
import re
import json
import time
import shutil

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAULTS_ROOT = os.path.join(APP_ROOT, "vaults")
REGISTRY_FILE = os.path.join(VAULTS_ROOT, "vaults.json")

TEMPLATES = {
    "creative": {
        "id": "creative",
        "name": "通用创意 / 设计师库",
        "desc": "目录即分类，支持视频、图片、PSD、SVG、PDF、字体与音效，适合平面/UI/视觉设计师。",
        "layout": "masonry",
        "presets": [
            {"label": "全部视频", "media": "video"},
            {"label": "全部图片", "media": "photo"},
            {"label": "设计源文件", "media": "design"},
            {"label": "音效 / 音乐", "media": "audio"},
            {"label": "星标精选", "star": "1"},
        ],
        "collections": ["灵感参考", "常用纹理与素材", "精选作品集"],
        "smart_folders": [
            {"name": "4K 高清素材", "rules": {"res": "4k"}},
            {"name": "竖屏素材", "rules": {"orient": "port"}},
            {"name": "短音效 (≤15s)", "rules": {"media": "audio", "dur": "sfx"}},
            {"name": "背景音乐 BGM", "rules": {"media": "audio", "dur": "bgm"}},
        ],
    },
    "video": {
        "id": "video",
        "name": "影视剪辑 / 拍摄片库",
        "desc": "16:9 网格 + 悬停刷播 + 外部播放器直连 + 一键导出硬链接工程目录。",
        "layout": "grid169",
        "presets": [
            {"label": "成片", "role": "成片", "media": "video"},
            {"label": "拍摄素材", "role": "拍摄素材", "media": "video"},
            {"label": "4K 原片", "res": "4k", "media": "video"},
            {"label": "60fps 升格", "fps_min": "50", "media": "video"},
            {"label": "音效 / BGM", "media": "audio"},
        ],
        "collections": ["通用空镜库", "高频口播 / 金句", "年度精选成片"],
        "smart_folders": [
            {"name": "4K 横屏空镜", "rules": {"media": "video", "res": "4k", "orient": "land"}},
            {"name": "竖屏短视频", "rules": {"media": "video", "orient": "port"}},
            {"name": "升格慢动作 (≥50fps)", "rules": {"media": "video", "fps_min": "50"}},
        ],
    },
    "family": {
        "id": "family",
        "name": "私人相册 / 家族影像库",
        "desc": "按 EXIF 拍摄时间线与人物整理家庭照片与视频，原片留在本地硬盘绝不拷贝。",
        "layout": "masonry",
        "presets": [
            {"label": "照片", "media": "photo"},
            {"label": "家庭视频", "media": "video"},
            {"label": "星标回忆", "star": "1"},
        ],
        "collections": ["年度旅行", "家庭合影", "精彩瞬间"],
        "smart_folders": [
            {"name": "4K 家庭录像", "rules": {"media": "video", "res": "4k"}},
            {"name": "星标照片", "rules": {"media": "photo", "star": "1"}},
        ],
    },
}


def _slug(name):
    s = re.sub(r"[^a-zA-Z0-9_\u4e00-\u9fff-]+", "_", (name or "").strip()).strip("_")
    return s[:36] or ("vault_" + str(int(time.time())))


def find_ffmpeg_bin(tool="ffmpeg", configured_dir=""):
    exe = tool + (".exe" if os.name == "nt" else "")
    if configured_dir:
        cand = os.path.join(configured_dir, exe)
        if os.path.isfile(cand):
            return cand
    bundled = os.path.join(APP_ROOT, "bin", exe)
    if os.path.isfile(bundled):
        return bundled
    found = shutil.which(tool)
    if found:
        return found
    return tool


def find_external_player(configured_path=""):
    if configured_path and os.path.isfile(configured_path):
        return configured_path
    if os.name == "nt":
        for c in (
            r"C:\Program Files\DAUM\PotPlayer\PotPlayerMini64.exe",
            r"C:\Program Files\DAUM\PotPlayer\PotPlayer64.exe",
            r"C:\Program Files (x86)\DAUM\PotPlayer\PotPlayerMini.exe",
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
        ):
            if os.path.isfile(c):
                return c
    return ""


class VaultManager:
    """Manages multiple isolated vaults and active vault switching."""

    def __init__(self, vaults_root=VAULTS_ROOT):
        self.vaults_root = vaults_root
        self.registry_file = os.path.join(vaults_root, "vaults.json")
        os.makedirs(self.vaults_root, exist_ok=True)
        self._reg = self._load_registry()

    def _load_registry(self):
        if os.path.isfile(self.registry_file):
            try:
                with open(self.registry_file, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict) and isinstance(d.get("vaults"), list):
                    return d
            except Exception:
                pass
        return {"active": "", "port": 8788, "lan": False, "ffmpeg_dir": "", "player_path": "", "vaults": []}

    def _save_registry(self):
        os.makedirs(self.vaults_root, exist_ok=True)
        tmp = self.registry_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._reg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.registry_file)

    def list_vaults(self):
        return list(self._reg.get("vaults") or [])

    def active_id(self):
        return self._reg.get("active") or ""

    def active_vault(self):
        aid = self.active_id()
        for v in self.list_vaults():
            if v.get("id") == aid:
                return v
        vs = self.list_vaults()
        if vs:
            self._reg["active"] = vs[0]["id"]
            self._save_registry()
            return vs[0]
        return None

    def needs_onboarding(self):
        v = self.active_vault()
        return (v is None) or (not v.get("roots"))

    def vault_dir(self, vid=None):
        vid = vid or self.active_id()
        if not vid:
            return os.path.join(self.vaults_root, "_default")
        return os.path.join(self.vaults_root, vid)

    def vault_paths(self, vid=None):
        vd = self.vault_dir(vid)
        paths = {
            "dir": vd,
            "db": os.path.join(vd, "prismvault.db"),
            "thumbs": os.path.join(vd, "thumbs"),
            "hd": os.path.join(vd, "thumbs_hd"),
            "sprites": os.path.join(vd, "sprites"),
            "scenes": os.path.join(vd, "scenes"),
            "inbox": os.path.join(vd, "web_clips"),
            "exports": os.path.join(vd, "exports"),
        }
        for k in ("dir", "thumbs", "hd", "sprites", "scenes", "inbox"):
            os.makedirs(paths[k], exist_ok=True)
        return paths

    def create_vault(self, name, template="creative", roots=None):
        tpl = TEMPLATES.get(template) or TEMPLATES["creative"]
        base_id = _slug(name)
        existing = {v["id"] for v in self.list_vaults()}
        vid = base_id
        n = 2
        while vid in existing:
            vid = f"{base_id}_{n}"
            n += 1
        clean_roots = []
        for r in (roots or []):
            r = os.path.normpath(str(r).strip())
            if r and r not in clean_roots:
                clean_roots.append(r)
        entry = {
            "id": vid,
            "name": (name or tpl["name"]).strip()[:48],
            "template": tpl["id"],
            "roots": clean_roots,
            "presets": list(tpl["presets"]),
            "layout": tpl["layout"],
            "created_at": time.time(),
        }
        self._reg.setdefault("vaults", []).append(entry)
        self._reg["active"] = vid
        self._save_registry()
        self.vault_paths(vid)
        return entry

    def switch_vault(self, vid):
        for v in self.list_vaults():
            if v["id"] == vid:
                self._reg["active"] = vid
                self._save_registry()
                self.vault_paths(vid)
                return v
        return None

    def update_vault(self, vid, name=None, roots=None, presets=None):
        for v in self._reg.get("vaults") or []:
            if v["id"] == vid:
                if name is not None and name.strip():
                    v["name"] = name.strip()[:48]
                if roots is not None:
                    clean = []
                    for r in roots:
                        r = os.path.normpath(str(r).strip())
                        if r and r not in clean:
                            clean.append(r)
                    v["roots"] = clean
                if presets is not None:
                    v["presets"] = presets
                self._save_registry()
                return v
        return None

    def delete_vault(self, vid):
        vs = self._reg.get("vaults") or []
        new_vs = [v for v in vs if v["id"] != vid]
        if len(new_vs) == len(vs):
            return False
        self._reg["vaults"] = new_vs
        if self._reg.get("active") == vid:
            self._reg["active"] = new_vs[0]["id"] if new_vs else ""
        self._save_registry()
        return True

    def global_config(self):
        return {
            "port": int(self._reg.get("port") or 8788),
            "lan": bool(self._reg.get("lan")),
            "ffmpeg": find_ffmpeg_bin("ffmpeg", self._reg.get("ffmpeg_dir") or ""),
            "ffprobe": find_ffmpeg_bin("ffprobe", self._reg.get("ffmpeg_dir") or ""),
            "player": find_external_player(self._reg.get("player_path") or ""),
        }
