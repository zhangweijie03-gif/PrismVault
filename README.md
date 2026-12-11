# 棱镜库 · PrismVault

[![Release](https://img.shields.io/github/v/release/zhangweijie03-gif/PrismVault?label=Download%20EXE&color=0a84ff)](https://github.com/zhangweijie03-gif/PrismVault/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

> **Local-First, Zero-Copy Open-Source Media Asset Vault** for Video Editors, Visual Designers & Personal Photo Archives.
>
> **本地优先、原片零拷贝的轻量级开源媒体资产库** —— 专为影视剪辑师、视觉设计师与个人相册打造（MIT License）。

### ⬇️ 下载独立桌面版 / Download Windows EXE
- 👉 **官方下载页（Releases）**：**[https://github.com/zhangweijie03-gif/PrismVault/releases/latest](https://github.com/zhangweijie03-gif/PrismVault/releases/latest)**
  - 下载 `PrismVault-v1.0.0-win-x64.zip` 解压后直接双击 **`PrismVault.exe`** 即可启动！

---

## Why PrismVault? / 为什么做棱镜库？

| Feature / 特性 | **PrismVault (MIT)** | Eagle | Immich / PhotoPrism |
| :--- | :---: | :---: | :---: |
| **Zero-Copy Original Files（原片零拷贝，不占双倍硬盘）** | **Yes** | No (copies into `.library`) | Optional / Server |
| **Standalone 6MB Desktop Shell（独立桌面端，免装 Docker）** | **Yes (Tauri v2)** | Yes (Electron ~200MB) | Web / Docker only |
| **Multi-Vault Switching（工作库 / 家族相册 / 音效库秒切）** | **Yes** | Yes | Single server |
| **Video + Photo + PSD + SVG + PDF + Fonts + 3D + Audio** | **Yes** | Yes | Photo/Video only |
| **Audio Waveform & Hover Preview（音效/BGM 波形试听）** | **Yes** | Yes | No |
| **16:9 Video Grid ↔ Masonry（原比例瀑布流一键切换）** | **Yes** | Yes | Masonry only |
| **One-Click Project Export（硬链接 0 空间 / 完整拷贝 / ZIP）** | **Yes** | Partial | Download only |
| **Dominant Color Filter + Find Similar（主色调筛图 + 找相似）** | **Yes** | Yes | CLIP only |
| **Offline Local AI & Privacy（100% 离线，零云端上传）** | **Yes** | Yes | Self-hosted |

---

## Core Highlights / 核心能力

1. **Zero-Copy & Multi-Vault（原片零拷贝 + 多库隔离）**
   - Never moves, renames, or duplicates your 2TB+ local drives.
   - Switch between **Creative Design Vault**, **Video Footage Vault**, and **Family Photo Vault** in one click, with 3 built-in onboarding templates.
2. **All-in-One Creative Formats（全媒体格式轻量化预览）**
   - **Video**: 480p WebP thumbnails, 12-frame hover scrubbing, HTTP 206 streaming, external player launch (PotPlayer / VLC).
   - **Photo**: EXIF capture date timeline, crisp original preview.
   - **Design**: `.psd` / `.psb` via `psd-tools` (no Photoshop needed), `.pdf` / `.ai` via `pypdfium2`, native `.svg`, and live `.ttf/.otf/.woff2` `FontFace` specimen preview.
   - **Audio**: Auto-splits **SFX (≤15s)** vs **BGM (>15s)** with 64-bar waveform cards and instant hover preview.
3. **One-Click Export Engine（项目 / 选中素材一键导出）**
   - Export selected items, an entire project folder, or a collection via:
     - **Hardlink** (0 extra disk space, instant for Premiere / Jianying / Figma)
     - **Standalone Copy** (for USB drives & colleagues)
     - **ZIP Package** (for client delivery)
   - Supports both flat export and preserve-folder-tree export.
4. **Designer Ergonomics（设计师效率细节）**
   - Toggle **16:9 Video Grid ↔ Original-Ratio Masonry** without cropping posters or tall UI screenshots.
   - **5-Color Dominant Palette Extraction** & 10-hue quick filter swatches.
   - **Smart Folders** + **Collections (精选夹)** + **Find Similar** + **Light / Dark macOS Sequoia Theme**.
   - Included **Chrome / Edge Manifest V3 Web Clipper** (`browser_extension/`).

---

## Quick Start / 快速开始

```bash
git clone https://github.com/zhangweijie03-gif/PrismVault.git
cd PrismVault
pip install -r requirements.txt
python -m prismvault.server --port 8788
```

Open `http://127.0.0.1:8788/` (or run `start_prismvault.bat` on Windows). On first launch, follow the 30-second onboarding wizard to pick your folders and template!

### Optional: Build Standalone Tauri v2 Desktop EXE (~6 MB)
```bash
cd desktop_tauri
cargo build --release
```

### Optional: Install Browser Web Clipper
1. Open `chrome://extensions` or `edge://extensions` and enable **Developer Mode**.
2. Click **Load unpacked** and select `PrismVault/browser_extension/`.
3. Right-click any image on Pinterest / Behance / Huaban → **保存到 棱镜库 (PrismVault)**.

---

## Roadmap / 演进路线
- [x] Multi-vault architecture & 30s onboarding wizard
- [x] Video / Photo / PSD / PDF / SVG / Font / Audio (SFX + BGM) unified engine
- [x] 16:9 Grid ↔ Masonry toggle + 5-color palette filter + Find Similar
- [x] One-click Export Engine (Hardlink / Copy / ZIP)
- [x] Chrome / Edge Manifest V3 Web Clipper + Tauri v2 thin shell (Always-on-Top + Alt+Space)
- [ ] Native OS drag-out (`tauri-plugin-drag`) directly into Premiere / Jianying / Figma
- [ ] Optional one-click ONNX CLIP model downloader inside Settings UI
- [ ] macOS `.dmg` & Linux `.AppImage` GitHub Actions release pipeline

## License
[MIT](./LICENSE)
