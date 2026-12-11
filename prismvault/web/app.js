/* PrismVault Universal Frontend */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s || '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));

const PALETTE_SWATCHES = [
  ['red', '#ff453a', '红'], ['orange', '#ff9f0a', '橙'], ['yellow', '#ffd60a', '黄'],
  ['green', '#30d158', '绿'], ['cyan', '#64d2ff', '青'], ['blue', '#0a84ff', '蓝'],
  ['purple', '#bf5af2', '紫'], ['white', '#f5f5f7', '白'], ['gray', '#8e8e93', '灰'], ['black', '#1c1c1e', '黑'],
];

const S = {
  vault: null, vaults: [], items: [], total: 0, offset: 0,
  selected: new Set(), curItem: null,
  layout: localStorage.getItem('pv_layout') || 'grid169',
  theme: localStorage.getItem('pv_theme') || 'dark',
  filters: { q: '', media: '', category: '', role: '', color_tag: '', res: '', orient: '', fps_min: '', dur: '', star: '', collection: '', smart: '' },
};
let AUDIO_PREVIEW = null;

function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, 2600);
}
async function api(url) { return (await fetch(url)).json(); }
async function apiPost(url, body) {
  return (await fetch(url, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body || {}) })).json();
}
function fmtDur(s) {
  s = Math.round(Number(s || 0));
  if (!s) return '';
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
}
function fmtSize(b) {
  b = Number(b || 0);
  if (b >= 1e9) return (b / 1e9).toFixed(2) + ' GB';
  if (b >= 1e6) return (b / 1e6).toFixed(1) + ' MB';
  return Math.max(1, Math.round(b / 1e3)) + ' KB';
}

function applyTheme(t) {
  S.theme = t === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = S.theme;
  localStorage.setItem('pv_theme', S.theme);
}
function applyLayout(l) {
  S.layout = l === 'masonry' ? 'masonry' : 'grid169';
  localStorage.setItem('pv_layout', S.layout);
  $('#grid').className = 'grid ' + S.layout;
  $$('#layoutSeg button').forEach(b => b.classList.toggle('on', b.dataset.l === S.layout));
}

function renderSwatches() {
  $('#paletteBar').innerHTML = PALETTE_SWATCHES.map(([k, hex, nm]) =>
    `<button class="swatch${S.filters.color_tag === k ? ' on' : ''}" data-c="${k}" title="主色：${nm}" style="background:${hex}"></button>`
  ).join('');
  $('#clearColorBtn').hidden = !S.filters.color_tag;
  $$('#paletteBar .swatch').forEach(b => {
    b.onclick = () => {
      S.filters.color_tag = S.filters.color_tag === b.dataset.c ? '' : b.dataset.c;
      renderSwatches();
      loadItems(true);
    };
  });
}

async function loadVaults() {
  const d = await api('/api/vaults');
  S.vaults = d.vaults || [];
  S.vault = d.active;
  const sel = $('#vaultSelect');
  sel.innerHTML = S.vaults.map(v => `<option value="${esc(v.id)}"${S.vault && v.id === S.vault.id ? ' selected' : ''}>${esc(v.name)}</option>`).join('') || '<option value="">未创建库</option>';
  if (d.needs_onboarding) {
    $('#onboardModal').hidden = false;
    return false;
  }
  renderPresets();
  await loadFacets();
  await loadItems(true);
  return true;
}

function renderPresets() {
  const list = (S.vault && S.vault.presets) || [];
  $('#presetPills').innerHTML = list.map((p, i) => `<button class="pill" data-idx="${i}">${esc(p.label)}</button>`).join('');
  $$('#presetPills .pill').forEach(b => {
    b.onclick = () => {
      const p = list[Number(b.dataset.idx)];
      const wasOn = b.classList.contains('on');
      Object.assign(S.filters, { media:'', role:'', res:'', orient:'', fps_min:'', dur:'', star:'', collection:'', smart:'' });
      if (!wasOn) {
        for (const k of ['media','role','res','orient','fps_min','dur','star']) if (p[k]) S.filters[k] = p[k];
      }
      $$('#presetPills .pill').forEach(x => x.classList.toggle('on', !wasOn && x === b));
      loadItems(true);
    };
  });
}

async function loadFacets() {
  const d = await api('/api/facets');
  if (d.error) return;
  $('#cntAll').textContent = d.total || 0;
  $('#cntVideo').textContent = (d.medias && d.medias.video) || 0;
  $('#cntPhoto').textContent = (d.medias && d.medias.photo) || 0;
  $('#cntDesign').textContent = (d.medias && d.medias.design) || 0;
  $('#cntModel3d').textContent = (d.medias && d.medias.model3d) || 0;
  $('#cntAudio').textContent = (d.medias && d.medias.audio) || 0;

  $('#smartList').innerHTML = (d.smart_folders || []).map(sf =>
    `<button class="nav-item${String(S.filters.smart) === String(sf.id) ? ' on' : ''}" data-smart="${sf.id}"><span>⚡ ${esc(sf.name)}</span></button>`
  ).join('');
  $$('#smartList .nav-item').forEach(b => {
    b.onclick = () => {
      S.filters.smart = S.filters.smart === b.dataset.smart ? '' : b.dataset.smart;
      S.filters.collection = ''; S.filters.category = '';
      loadFacets(); loadItems(true);
    };
  });

  $('#colList').innerHTML = (d.collections || []).map(c =>
    `<button class="nav-item${String(S.filters.collection) === String(c.id) ? ' on' : ''}" data-col="${c.id}"><span>★ ${esc(c.name)}</span><span class="cnt">${c.n}</span></button>`
  ).join('');
  $$('#colList .nav-item').forEach(b => {
    b.onclick = () => {
      S.filters.collection = S.filters.collection === b.dataset.col ? '' : b.dataset.col;
      S.filters.smart = ''; S.filters.category = '';
      loadFacets(); loadItems(true);
    };
  });

  $('#catList').innerHTML = (d.categories || []).slice(0, 40).map(c =>
    `<button class="nav-item${S.filters.category === c.name ? ' on' : ''}" data-cat="${esc(c.name)}"><span>${esc(c.name)}</span><span class="cnt">${c.n}</span></button>`
  ).join('');
  $$('#catList .nav-item').forEach(b => {
    b.onclick = () => {
      S.filters.category = S.filters.category === b.dataset.cat ? '' : b.dataset.cat;
      S.filters.collection = ''; S.filters.smart = '';
      loadFacets(); loadItems(true);
    };
  });
}

function cardHTML(it) {
  const sel = S.selected.has(it.id) ? ' selected' : '';
  const dots = (it.palette || []).slice(0, 4).map(c => `<i style="background:${c}"></i>`).join('');
  let visual = '';
  if (it.media === 'audio') {
    const bars = (it.waveform && it.waveform.length ? it.waveform : Array(32).fill(35)).slice(0, 40);
    visual = `<div class="audio-box"><div class="wave-bars">${bars.map(v => `<span style="height:${Math.max(12, v)}%"></span>`).join('')}</div><div style="font-size:11px;color:var(--text2)">▶ 点击/悬停试听 · ${esc(it.role)} ${fmtDur(it.duration)}</div></div>`;
  } else if (it.media === 'model3d') {
    visual = `<div class="model3d-box"><svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12 2l9 5v10l-9 5-9-5V7l9-5z"/><path d="M12 22V12M21 7l-9 5-9-5"/></svg><span class="m3d-tag">3D · ${esc((it.role || it.ext || '3D').toUpperCase())}</span></div>`;
  } else if (it.media === 'design' && /\.(ttf|otf|woff2)$/i.test(it.ext || '')) {
    visual = `<div class="font-box" data-font-id="${it.id}">Aa 棱镜字体</div>`;
  } else if (it.media === 'design' && it.ext === '.svg') {
    visual = `<div class="thumb-box"><img loading="lazy" src="/media/${it.id}" alt=""><span class="badge">SVG</span></div>`;
  } else {
    const src = it.thumb ? `/thumb/${esc(it.thumb)}` : `/media/${it.id}`;
    const resTag = Math.max(it.width || 0, it.height || 0) >= 3800 ? '4K' : (it.fps >= 50 ? `${Math.round(it.fps)}fps` : '');
    const rightBadge = it.media === 'video' ? fmtDur(it.duration) : (it.role || it.ext.toUpperCase().slice(1));
    visual = `<div class="thumb-box"><img loading="lazy" src="${src}" alt="">${resTag ? `<span class="badge-left">${resTag}</span>` : ''}${rightBadge ? `<span class="badge">${esc(rightBadge)}</span>` : ''}</div>`;
  }
  return `<div class="card${sel}" data-id="${it.id}">
    ${visual}
    <div class="card-meta">
      <div class="card-nm" title="${esc(it.path)}">${esc(it.name)}</div>
      <div class="card-sub"><span>${esc(it.shot_day)} · ${fmtSize(it.size)}</span><span class="card-dots">${dots}</span></div>
    </div>
  </div>`;
}

async function loadItems(reset) {
  if (reset) S.offset = 0;
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(S.filters)) if (v) p.set(k, v);
  p.set('sort', $('#sortSel').value);
  p.set('limit', '120');
  p.set('offset', String(S.offset));
  const d = await api('/api/items?' + p.toString());
  if (d.error) return;
  S.total = d.total || 0;
  if (reset) S.items = d.items || [];
  else S.items = S.items.concat(d.items || []);

  const title = S.filters.category || (S.filters.q ? `搜索「${S.filters.q}」` : '全部素材');
  $('#viewTitle').textContent = title;
  $('#viewSub').textContent = `${S.total.toLocaleString()} 项`;

  const grid = $('#grid');
  grid.innerHTML = S.items.length ? S.items.map(cardHTML).join('') : '<div class="empty">暂无匹配素材（可调整筛选或点右上角「同步」）</div>';
  S.offset = S.items.length;
  $('#moreBtn').hidden = S.offset >= S.total;

  // Bind cards
  $$('#grid .card').forEach(el => {
    const id = Number(el.dataset.id);
    const it = S.items.find(x => x.id === id);
    el.onclick = ev => {
      if (ev.ctrlKey || ev.metaKey) {
        if (S.selected.has(id)) S.selected.delete(id); else S.selected.add(id);
        el.classList.toggle('selected', S.selected.has(id));
        syncSelBar();
        return;
      }
      openQuickLook(it);
    };
    if (it && it.media === 'audio') {
      el.onmouseenter = () => {
        stopAudioPreview();
        AUDIO_PREVIEW = new Audio('/media/' + id);
        AUDIO_PREVIEW.volume = 0.6;
        AUDIO_PREVIEW.play().catch(() => {});
      };
      el.onmouseleave = stopAudioPreview;
    }
  });

  // Live FontFace specimen loading
  $$('.font-box[data-font-id]').forEach(async box => {
    const fid = box.dataset.fontId;
    const fam = 'PVFont_' + fid;
    try {
      const ff = new FontFace(fam, `url(/media/${fid})`);
      await ff.load();
      document.fonts.add(ff);
      box.style.fontFamily = fam;
    } catch {}
  });
}

function stopAudioPreview() {
  if (AUDIO_PREVIEW) { AUDIO_PREVIEW.pause(); AUDIO_PREVIEW = null; }
}

function syncSelBar() {
  const n = S.selected.size;
  $('#selBar').hidden = n === 0;
  $('#selCount').textContent = String(n);
}

let MV_LOADED = false;
function ensureModelViewer() {
  if (MV_LOADED) return;
  MV_LOADED = true;
  const s = document.createElement('script');
  s.type = 'module';
  s.src = 'https://unpkg.com/@google/model-viewer@3.5.0/dist/model-viewer.min.js';
  document.head.appendChild(s);
}

function openQuickLook(it) {
  if (!it) return;
  stopAudioPreview();
  S.curItem = it;
  $('#qlTitle').textContent = it.name;
  const st = $('#qlStage');
  if (it.media === 'video') st.innerHTML = `<video src="/media/${it.id}" controls autoplay playsinline></video>`;
  else if (it.media === 'audio') st.innerHTML = `<audio src="/media/${it.id}" controls autoplay></audio>`;
  else if (it.media === 'model3d' && /\.(glb|gltf)$/i.test(it.ext || '')) {
    ensureModelViewer();
    st.innerHTML = `<model-viewer src="/media/${it.id}" camera-controls auto-rotate shadow-intensity="1" style="width:100%;height:100%;background:#111216"></model-viewer>`;
  } else if (it.media === 'model3d') {
    st.innerHTML = `<div style="text-align:center;color:#9ea2ac;padding:32px"><div style="font-size:16px;color:#fff;margin-bottom:8px">3D 模型 (${esc((it.ext || '').toUpperCase())})</div><div>GLB / GLTF 支持窗口内 360° 交互预览；OBJ / STL 可点击右上角「外部打开」调用本机 3D 软件查看</div></div>`;
  } else if (it.media === 'design' && it.ext === '.pdf') st.innerHTML = `<iframe src="/media/${it.id}" style="width:100%;height:100%"></iframe>`;
  else if (it.media === 'design' && /\.(ttf|otf|woff2)$/i.test(it.ext || '')) st.innerHTML = `<div style="font-size:36px;padding:24px;text-align:center;font-family:PVFont_${it.id}">PrismVault 棱镜库<br>ABCDEFGHIJKLMNOPQRSTUVWXYZ<br>0123456789 永和九年岁在癸丑</div>`;
  else if (it.media === 'design' && it.thumb) st.innerHTML = `<img src="/thumb/${esc(it.thumb)}" alt="">`;
  else st.innerHTML = `<img src="/media/${it.id}" alt="">`;
  $('#qlMeta').textContent = `${it.path}  ·  ${it.width || 0}×${it.height || 0}  ·  ${fmtSize(it.size)}  ·  ${it.shot_day}`;
  $('#qlModal').hidden = false;
}

function openExportModal(scope) {
  $('#exportModal').dataset.scope = JSON.stringify(scope);
  $('#exportScopeText').textContent = scope.label;
  $('#exportName').value = scope.defaultName || 'PrismVault_导出';
  $('#exportModal').hidden = false;
}

// Event bindings
$('#themeBtn').onclick = () => applyTheme(S.theme === 'dark' ? 'light' : 'dark');
$$('#layoutSeg button').forEach(b => { b.onclick = () => applyLayout(b.dataset.l); });
$$('#mediaNav .nav-item').forEach(b => {
  b.onclick = () => {
    S.filters.media = b.dataset.media;
    $$('#mediaNav .nav-item').forEach(x => x.classList.toggle('on', x === b));
    loadItems(true);
  };
});
$('#sortSel').onchange = () => loadItems(true);
$('#moreBtn').onclick = () => loadItems(false);
$('#clearColorBtn').onclick = () => { S.filters.color_tag = ''; renderSwatches(); loadItems(true); };
$('#qInput').onkeydown = e => { if (e.key === 'Enter') { S.filters.q = e.target.value.trim(); $('#qClear').hidden = !S.filters.q; loadItems(true); } };
$('#qClear').onclick = () => { $('#qInput').value = ''; S.filters.q = ''; $('#qClear').hidden = true; loadItems(true); };

$('#vaultSelect').onchange = async e => {
  if (!e.target.value) return;
  await apiPost('/api/vaults/switch', { id: e.target.value });
  S.selected.clear(); syncSelBar();
  await loadVaults();
};
$('#newVaultBtn').onclick = () => { $('#onboardModal').hidden = false; };
$('#onboardClose').onclick = () => { $('#onboardModal').hidden = true; };
$('#obSubmit').onclick = async () => {
  const roots = $('#obRoots').value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  if (!roots.length) { toast('请至少填写一个本地文件夹路径'); return; }
  const r = await apiPost('/api/vaults/create', { name: $('#obName').value.trim(), template: $('#obTemplate').value, roots });
  if (r.error) { toast(r.error); return; }
  $('#onboardModal').hidden = true;
  toast('已创建库并开始后台增量扫描');
  await loadVaults();
};

$('#syncBtn').onclick = async () => {
  await apiPost('/api/sync', {});
  toast('已启动增量扫描…');
  setTimeout(async () => { await loadFacets(); await loadItems(true); }, 1800);
};
$('#newColBtn').onclick = async () => {
  const nm = prompt('新建精选夹名称：');
  if (!nm || !nm.trim()) return;
  await apiPost('/api/collections', { name: nm.trim() });
  await loadFacets();
};

$('#qlClose').onclick = () => { $('#qlStage').innerHTML = ''; $('#qlModal').hidden = true; };
$('#qlRevealBtn').onclick = async () => { if (S.curItem) { await api('/api/reveal?id=' + S.curItem.id); toast('已在资源管理器中定位'); } };
$('#qlOpenBtn').onclick = async () => { if (S.curItem) await api('/api/open?id=' + S.curItem.id); };
$('#qlExportBtn').onclick = () => { if (S.curItem) openExportModal({ ids: [S.curItem.id], label: `单条素材：${S.curItem.name}`, defaultName: S.curItem.name.replace(/\.[^.]+$/, '') }); };
$('#qlSimilarBtn').onclick = async () => {
  if (!S.curItem) return;
  const d = await api('/api/similar?id=' + S.curItem.id);
  $('#qlModal').hidden = true;
  S.items = d.items || [];
  S.total = S.items.length;
  $('#viewTitle').textContent = `与「${S.curItem.name}」相似 (${d.method})`;
  $('#viewSub').textContent = `${S.total} 项`;
  $('#grid').innerHTML = S.items.length ? S.items.map(cardHTML).join('') : '<div class="empty">暂无相似素材</div>';
};

$('#exportHeaderBtn').onclick = () => {
  if (S.selected.size > 0) openExportModal({ ids: Array.from(S.selected), label: `已选 ${S.selected.size} 项素材`, defaultName: '选中素材导出' });
  else if (S.filters.collection) openExportModal({ collection_id: Number(S.filters.collection), label: '当前整个精选夹', defaultName: '精选夹导出' });
  else if (S.filters.category) openExportModal({ category: S.filters.category, label: `整个项目/分类：${S.filters.category}`, defaultName: S.filters.category });
  else toast('请先 Ctrl+点击选择素材，或选中左侧某个项目分类 / 精选夹');
};
$('#selExportBtn').onclick = () => openExportModal({ ids: Array.from(S.selected), label: `已选 ${S.selected.size} 项素材`, defaultName: '选中素材导出' });
$('#selColBtn').onclick = async () => {
  const nm = prompt('输入要加入的精选夹名称（不存在将自动创建）：');
  if (!nm || !nm.trim()) return;
  const c = await apiPost('/api/collections', { name: nm.trim() });
  if (c.id) {
    await apiPost('/api/collections/items', { collection_id: c.id, ids: Array.from(S.selected), action: 'add' });
    toast(`已加入「${nm.trim()}」`);
    await loadFacets();
  }
};
$('#selClearBtn').onclick = () => { S.selected.clear(); syncSelBar(); $$('#grid .card.selected').forEach(x => x.classList.remove('selected')); };

$('#exportClose').onclick = () => { $('#exportModal').hidden = true; };
$('#exportCancel').onclick = () => { $('#exportModal').hidden = true; };
$('#exportSubmit').onclick = async () => {
  const scope = JSON.parse($('#exportModal').dataset.scope || '{}');
  const res = await apiPost('/api/export', {
    ...scope,
    mode: $('#exportMode').value,
    folder_name: $('#exportName').value.trim(),
    dest_root: $('#exportDest').value.trim(),
    preserve_tree: $('#exportTree').checked,
    open_after: true,
  });
  $('#exportModal').hidden = true;
  if (res.error) toast('导出失败：' + res.error);
  else toast(`导出成功 ${res.exported} 项（${res.mode}）→ ${res.path}`);
};

document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('#qInput').focus(); }
  if (e.key === 'Escape') { $('#qlStage').innerHTML = ''; $('#qlModal').hidden = true; $('#exportModal').hidden = true; }
});

applyTheme(S.theme);
applyLayout(S.layout);
renderSwatches();
loadVaults();
