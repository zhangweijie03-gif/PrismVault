# -*- coding: utf-8 -*-
"""
Optional Offline AI Similarity Engine for PrismVault.
- Right-click "Find Similar" works via cosine similarity over CLIP embeddings (if available)
  OR instant color-palette + visual-histogram similarity fallback (zero models required!).
"""
import os
import json
import sqlite3
import numpy as np


def _hex_to_rgb(hx):
    hx = (hx or "").lstrip("#")
    if len(hx) != 6:
        return (128, 128, 128)
    try:
        return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
    except Exception:
        return (128, 128, 128)


def _palette_vec(palette_json):
    try:
        cols = json.loads(palette_json or "[]")
    except Exception:
        cols = []
    if not cols:
        return None
    arr = np.array([_hex_to_rgb(c) for c in cols[:5]], dtype=np.float32).flatten()
    if arr.size < 15:
        arr = np.pad(arr, (0, 15 - arr.size), mode="edge")
    n = np.linalg.norm(arr)
    return arr / (n + 1e-9)


def find_similar_items(db_path, item_id, limit=24):
    """
    Find visually similar assets:
      1. Uses CLIP embeddings from item_embeddings if present for this item.
      2. Gracefully falls back to dominant-color + aspect-ratio + media-type similarity
         so "Find Similar" works out-of-the-box with ZERO AI model downloads!
    """
    conn = sqlite3.connect(db_path, timeout=20)
    conn.row_factory = sqlite3.Row

    # Try CLIP embedding match first
    row = conn.execute("SELECT emb, model FROM item_embeddings WHERE item_id=?", (item_id,)).fetchone()
    if row and row["emb"]:
        qv = np.frombuffer(row["emb"], dtype=np.float32)
        scored = []
        for r in conn.execute(
            "SELECT item_id, emb FROM item_embeddings WHERE model=? AND item_id != ?",
            (row["model"], item_id),
        ):
            v = np.frombuffer(r["emb"], dtype=np.float32)
            if v.size == qv.size:
                scored.append((float(np.dot(qv, v)), int(r["item_id"])))
        scored.sort(reverse=True)
        conn.close()
        return [i for _, i in scored[:limit]], "clip"

    # Zero-model fallback: color palette + media kind + aspect ratio similarity
    src = conn.execute(
        "SELECT id, media, width, height, palette, color_tags FROM items WHERE id=?",
        (item_id,),
    ).fetchone()
    if not src:
        conn.close()
        return [], "none"

    qvec = _palette_vec(src["palette"])
    qtags = set((src["color_tags"] or "").split(",")) - {""}
    qratio = (src["width"] / src["height"]) if (src["width"] and src["height"]) else 1.77

    scored = []
    for r in conn.execute(
        "SELECT id, media, width, height, palette, color_tags FROM items WHERE id != ? AND palette != '[]'",
        (item_id,),
    ):
        v = _palette_vec(r["palette"])
        if v is None or qvec is None:
            continue
        sim = float(np.dot(qvec, v))
        if r["media"] == src["media"]:
            sim += 0.12
        rtags = set((r["color_tags"] or "").split(",")) - {""}
        if qtags and rtags:
            sim += 0.08 * (len(qtags & rtags) / max(1, len(qtags | rtags)))
        if r["width"] and r["height"]:
            rr = r["width"] / r["height"]
            sim -= min(0.1, abs(rr - qratio) * 0.05)
        scored.append((sim, int(r["id"])))

    scored.sort(reverse=True)
    conn.close()
    return [i for _, i in scored[:limit]], "palette"
