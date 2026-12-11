# -*- coding: utf-8 -*-
"""
Pluggable Media Parser for PrismVault.
Supports: Video, Photo (+EXIF), Design (PSD/PDF/AI/SVG/Fonts), Audio (SFX/BGM + 64-bar waveform),
and 5-color dominant palette extraction — all lightweight, local-first, zero cloud calls.
"""
import os
import json
import math
import struct
import subprocess
import numpy as np

LOW_PRIO = (0x08000000 | 0x00004000) if os.name == "nt" else 0

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".mxf", ".m4v", ".mts", ".mpg", ".wmv", ".flv", ".webm", ".3gp", ".ts"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
PSD_EXT = {".psd", ".psb"}
PDF_EXT = {".pdf", ".ai"}
SVG_EXT = {".svg"}
FONT_EXT = {".ttf", ".otf", ".woff2"}
MODEL3D_EXT = {".glb", ".gltf", ".obj", ".stl"}
AUDIO_EXT = {".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".aiff", ".wma"}

DESIGN_EXT = PSD_EXT | PDF_EXT | SVG_EXT | FONT_EXT
ALL_MEDIA_EXT = VIDEO_EXT | PHOTO_EXT | DESIGN_EXT | MODEL3D_EXT | AUDIO_EXT
MIN_IMAGE_BYTES = 10 * 1024


def media_kind(path_or_ext):
    ext = os.path.splitext(str(path_or_ext))[1].lower() if ("." in str(path_or_ext) and not str(path_or_ext).startswith(".")) else str(path_or_ext).lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in PHOTO_EXT:
        return "photo"
    if ext in DESIGN_EXT:
        return "design"
    if ext in MODEL3D_EXT:
        return "model3d"
    if ext in AUDIO_EXT:
        return "audio"
    return "other"


def _save_webp_unicode(bgr, out_path, max_w=480, quality=78):
    import cv2
    if bgr is None or bgr.size == 0:
        return False
    h, w = bgr.shape[:2]
    if w <= 0 or h <= 0:
        return False
    if w > max_w:
        nh = max(2, int(round(h * max_w / w)))
        bgr = cv2.resize(bgr, (max_w, nh), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".webp", bgr, [int(cv2.IMWRITE_WEBP_QUALITY), quality])
    if not ok:
        return False
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp.webp"
    with open(tmp, "wb") as f:
        f.write(buf.tobytes())
    os.replace(tmp, out_path)
    return os.path.getsize(out_path) > 200


def extract_palette(bgr, k=5):
    """Extract 5 dominant hex colors + coarse hue family tags from a BGR thumbnail."""
    try:
        import cv2
        small = cv2.resize(bgr, (48, 48), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).reshape(-1, 3).astype(np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 2.0)
        _, labels, centers = cv2.kmeans(rgb, min(k, len(rgb)), None, criteria, 2, cv2.KMEANS_PP_CENTERS)
        counts = np.bincount(labels.flatten())
        order = np.argsort(-counts)
        hexes = []
        families = []
        for idx in order:
            r, g, b = [int(np.clip(round(v), 0, 255)) for v in centers[idx]]
            hexes.append("#%02x%02x%02x" % (r, g, b))
            fam = _color_family(r, g, b)
            if fam not in families:
                families.append(fam)
        return hexes, families
    except Exception:
        return [], []


def _color_family(r, g, b):
    mx, mn = max(r, g, b), min(r, g, b)
    v = mx / 255.0
    s = 0.0 if mx == 0 else (mx - mn) / float(mx)
    if v < 0.18:
        return "black"
    if s < 0.14:
        return "white" if v > 0.82 else "gray"
    if mx == r:
        h = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        h = 60 * ((b - r) / (mx - mn)) + 120
    else:
        h = 60 * ((r - g) / (mx - mn)) + 240
    if h < 18 or h >= 340:
        return "red"
    if h < 42:
        return "orange"
    if h < 70:
        return "yellow"
    if h < 165:
        return "green"
    if h < 205:
        return "cyan"
    if h < 260:
        return "blue"
    return "purple"


def read_exif_date(path):
    """Read EXIF DateTimeOriginal from JPEG/PNG/WebP photos when Pillow is available."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            exif = im.getexif()
            if exif:
                for tag_id in (36867, 36868, 306):  # DateTimeOriginal, DateTimeDigitized, DateTime
                    val = exif.get(tag_id)
                    if val and len(str(val)) >= 10:
                        d = str(val)[:10].replace(":", "-")
                        if d[:4].isdigit() and 1990 <= int(d[:4]) <= 2035:
                            return d, str(val).replace(":", "-", 2)
    except Exception:
        pass
    return None, None


def probe_media(path, ffprobe_bin="ffprobe"):
    cmd = [
        ffprobe_bin, "-v", "error",
        "-show_entries", "format=duration,bit_rate:format_tags=creation_time",
        "-show_entries", "stream=codec_type,width,height,codec_name,avg_frame_rate,sample_rate",
        "-of", "json", path,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=35, creationflags=LOW_PRIO)
        if r.returncode == 0:
            return json.loads(r.stdout.decode("utf-8", "replace"))
    except Exception:
        pass
    return None


def parse_fps(fr):
    try:
        if not fr or "/" not in fr:
            return float(fr) if fr else 0.0
        a, b = fr.split("/")
        return round(float(a) / float(b), 2) if float(b) else 0.0
    except Exception:
        return 0.0


def extract_audio_waveform(path, ffmpeg_bin="ffmpeg", bars=64):
    """Extract compact 64-bar normalized amplitude waveform using FFmpeg (returns list of 0..100 ints)."""
    cmd = [
        ffmpeg_bin, "-v", "quiet", "-i", path,
        "-ac", "1", "-ar", "4000", "-f", "s16le", "-t", "180", "pipe:1",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=25, creationflags=LOW_PRIO)
        if r.returncode != 0 or len(r.stdout) < 128:
            return []
        samples = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
        n = len(samples)
        step = max(1, n // bars)
        peaks = []
        for i in range(bars):
            seg = samples[i * step:(i + 1) * step]
            if seg.size == 0:
                peaks.append(5)
            else:
                peaks.append(float(np.sqrt(np.mean(seg * seg))))
        mx = max(peaks) or 1.0
        return [max(6, min(100, int(round(v / mx * 100)))) for v in peaks]
    except Exception:
        return []


def extract_video_thumb(path, out_path, duration=0.0, ffmpeg_bin="ffmpeg"):
    import cv2
    dur = float(duration or 0.0)
    cands = [min(dur * 0.15, 6.0)] if dur > 20 else []
    cands += [0.5, 1.0, 0.0]
    for ss in cands:
        cmd = [
            ffmpeg_bin, "-v", "quiet", "-ss", f"{ss:.2f}", "-i", path,
            "-frames:v", "1", "-vf", "scale='min(480,iw)':-2",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1",
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=30, creationflags=LOW_PRIO)
            if r.returncode == 0 and len(r.stdout) > 500:
                bgr = cv2.imdecode(np.frombuffer(r.stdout, dtype=np.uint8), cv2.IMREAD_COLOR)
                if bgr is not None and _save_webp_unicode(bgr, out_path, max_w=480):
                    return bgr
        except Exception:
            continue
    return None


def extract_photo_thumb(path, out_path):
    import cv2
    try:
        bgr = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            return None, 0, 0
        h, w = bgr.shape[:2]
        _save_webp_unicode(bgr, out_path, max_w=480)
        return bgr, int(w), int(h)
    except Exception:
        return None, 0, 0


def extract_psd_thumb(path, out_path):
    """Extract PSD composite preview without Photoshop using psd-tools (MIT)."""
    try:
        import cv2
        from psd_tools import PSDImage
        psd = PSDImage.open(path)
        pil_img = psd.composite()
        if pil_img is None:
            return None, int(psd.width), int(psd.height)
        rgb = np.array(pil_img.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        _save_webp_unicode(bgr, out_path, max_w=480)
        return bgr, int(psd.width), int(psd.height)
    except Exception:
        return None, 0, 0


def extract_pdf_thumb(path, out_path):
    """Render PDF / Illustrator .ai page 1 using pypdfium2 (Apache-2.0)."""
    try:
        import cv2
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(path)
        if len(doc) == 0:
            return None, 0, 0
        page = doc[0]
        bmp = page.render(scale=1.2)
        pil_img = bmp.to_pil()
        w, h = pil_img.size
        rgb = np.array(pil_img.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        _save_webp_unicode(bgr, out_path, max_w=480)
        doc.close()
        return bgr, int(w), int(h)
    except Exception:
        return None, 0, 0


def extract_sprite_sheet(path, out_path, duration=0.0, ffmpeg_bin="ffmpeg"):
    """Generate 12-frame WebP hover-scrubbing sprite sheet for videos."""
    dur = float(duration or 0.0)
    tmp = out_path + ".tmp.webp"
    if dur <= 10.0:
        fps = 12.0 / max(dur, 1.0)
        cmd = [
            ffmpeg_bin, "-v", "quiet", "-i", path,
            "-vf", f"fps={fps:.4f},scale=160:90:force_original_aspect_ratio=increase,crop=160:90,tile=12x1",
            "-frames:v", "1", "-c:v", "libwebp", "-quality", "68", "-y", tmp,
        ]
    else:
        ts = [dur * (i + 0.5) / 12.0 for i in range(12)]
        inputs = []
        fc = []
        for idx, t in enumerate(ts):
            inputs += ["-ss", f"{t:.2f}", "-i", path]
            fc.append(f"[{idx}:v]trim=end_frame=1,setpts=PTS-STARTPTS,scale=160:90:force_original_aspect_ratio=increase,crop=160:90[v{idx}]")
        fc.append("".join(f"[v{i}]" for i in range(12)) + "hstack=inputs=12[out]")
        cmd = [ffmpeg_bin, "-v", "quiet"] + inputs + [
            "-filter_complex", ";".join(fc), "-map", "[out]",
            "-frames:v", "1", "-c:v", "libwebp", "-quality", "68", "-y", tmp,
        ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=45, creationflags=LOW_PRIO)
        if os.path.isfile(tmp) and os.path.getsize(tmp) > 800:
            os.replace(tmp, out_path)
            return True
    except Exception:
        pass
    if os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
    return False
