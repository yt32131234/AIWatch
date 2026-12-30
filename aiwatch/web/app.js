/* AIWatch 2.0 — Quiet Orbit desktop UI (vanilla JS, no external deps) */
(function () {
  'use strict';

  // ------------------------------------------------------------------ icons
  const ICON_PATHS = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    bot: '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 8V4M9 4h6"/><circle cx="9" cy="14" r="1" fill="currentColor" stroke="none"/><circle cx="15" cy="14" r="1" fill="currentColor" stroke="none"/><path d="M9 18h6"/>',
    sparkles: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15z"/><path d="M5 15l.7 1.8L7.5 18l-1.8.7L5 20.5l-.7-1.8L2.5 18l1.8-.7L5 15z"/>',
    bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    sliders: '<path d="M4 6h10M18 6h2M4 12h2M10 12h10M4 18h10M18 18h2"/><circle cx="16" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="16" cy="18" r="2"/>',
    pause: '<rect x="6" y="4" width="4" height="16" rx="1.5" fill="currentColor" stroke="none"/><rect x="14" y="4" width="4" height="16" rx="1.5" fill="currentColor" stroke="none"/>',
    play: '<path d="M7 4.5l12 7.5-12 7.5z" fill="currentColor" stroke="none"/>',
    shield: '<path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9 12l2.2 2.2L15.5 10"/>',
    volume: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19.5 6a9 9 0 0 1 0 12"/>',
    chat: '<path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5z"/>',
    chevronRight: '<path d="M9 6l6 6-6 6"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8M4 4v4h4M4 13a8 8 0 0 0 14.5 4.5L20 16M20 20v-4h-4"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>',
    monitor: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    qr: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M20 17v3h-3M17 20v.01"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
    download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    upload: '<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    alert: '<path d="M12 3l10 18H2L12 3z"/><path d="M12 9v5M12 17v.01"/>',
    minus: '<path d="M5 12h14"/>',
    square: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    power: '<path d="M12 3v8"/><path d="M6.3 7.3a8 8 0 1 0 11.4 0"/>',
    rotate: '<path d="M4 12a8 8 0 0 1 14-5.3L20 8M20 4v4h-4M20 12a8 8 0 0 1-14 5.3L4 16M4 20v-4h4"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    moon: '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
    wifi: '<path d="M2 8.5a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16.5a4.5 4.5 0 0 1 6 0"/><circle cx="12" cy="20" r="1" fill="currentColor" stroke="none"/>',
  };
  function icon(name, size = 18, stroke = 1.7) {
    const p = ICON_PATHS[name] || ICON_PATHS.sparkles;
    return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
  }

  // ------------------------------------------------------------------ helpers
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clone = (o) => JSON.parse(JSON.stringify(o));
  const nowS = () => Date.now() / 1000;
  function fmtClock(ts) {
    if (!ts) return '--:--';
    const d = new Date(ts < 1e12 ? ts * 1000 : ts);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }
  function fmtDateTime(ts) {
    if (!ts) return '—';
    const d = new Date(ts < 1e12 ? ts * 1000 : ts);
    return `${d.getMonth() + 1}/${d.getDate()} ${fmtClock(ts)}`;
  }
  function fmtUptime(sec) {
    sec = Math.max(0, Math.floor(sec || 0));
    if (sec < 60) return `${sec} 秒`;
    if (sec < 3600) return `${Math.floor(sec / 60)} 分 ${sec % 60} 秒`;
    return `${Math.floor(sec / 3600)} 小时 ${Math.floor((sec % 3600) / 60)} 分`;
  }
  function setPath(obj, path, value) {
    const keys = path.split('.');
    let cur = obj;
    for (let i = 0; i < keys.length - 1; i++) cur = cur[keys[i]];
    cur[keys[keys.length - 1]] = value;
  }
  const AVATAR_PALETTE = [
    ['rgba(124,231,194,.15)', '#9bf2da'], ['rgba(141,180,255,.15)', '#b6cbff'],
    ['rgba(183,165,255,.16)', '#cfc2ff'], ['rgba(255,198,109,.14)', '#ffd699'],
    ['rgba(255,140,156,.14)', '#ffb3c0'], ['rgba(126,214,255,.14)', '#aee4ff'],
  ];
  function avatarStyle(id) {
    let h = 0; for (const ch of String(id || '')) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    const [bg, fg] = AVATAR_PALETTE[h % AVATAR_PALETTE.length];
    return `background:${bg};color:${fg}`;
  }
  function initials(name) {
    const s = String(name || '?').trim();
    return s.length <= 2 ? s : s.slice(0, 2).toUpperCase();
  }
  const STATE_META = {
    done: ['已完成', 'mint'], pending: ['待确认', 'amber'], rejected: ['已忽略', 'gray'],
    working: ['执行中', 'blue'], idle: ['空闲', 'gray'], running: ['执行中', 'blue'],
  };
  function stateChip(st) { const [l, c] = STATE_META[st] || [st || '未知', 'gray']; return `<span class="chip ${c}">${esc(l)}</span>`; }

  // ------------------------------------------------------------------ state
  let api = null; let pollTimer = null; let saveTimer = null; let lastWxStamp = ''; let busyWx = false;
  const state = { config: null, snap: null, meta: null, page: 'overview', logs: '', qrDataUrl: '', qrState: null, needVerify: false, picker: null, pending: {}, demo: false };
  const PAGES = [
    { id: 'overview', label: '总览', icon: 'grid' }, { id: 'agents', label: '智能体', icon: 'bot' },
    { id: 'apps', label: '娱乐清单', icon: 'sparkles' }, { id: 'alerts', label: '提醒与微信', icon: 'bell' },
    { id: 'history', label: '记录', icon: 'clock' }, { id: 'settings', label: '设置', icon: 'sliders' },
  ];
  const PAGE_TITLES = Object.fromEntries(PAGES.map((p) => [p.id, p.label]));

  function toast(msg, kind = 'ok', ms = 3400) {
    const root = $('#toast-root'); const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.innerHTML = `<span class="ico">${icon(kind === 'err' ? 'alert' : 'check', 17)}</span><span>${esc(msg)}</span>`;
    root.appendChild(el);
    setTimeout(() => { el.style.transition = 'opacity .25s, transform .25s'; el.style.opacity = '0'; el.style.transform = 'translateY(6px)'; setTimeout(() => el.remove(), 260); }, ms);
  }
  async function call(name, ...args) {
    try { return await api[name](...args); } catch (e) { toast(String((e && e.message) || e), 'err'); return null; }
  }
  function applySnapshot(s) {
    if (!s || typeof s !== 'object') return;
    const prevWx = state.snap && state.snap.wechat ? state.snap.wechat : {};
    state.snap = s;
    updateChrome();
    const typing = document.activeElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName);
    if (state.page === 'overview') renderOverview();
    else if (state.page === 'alerts' && !typing && !$('#modal-root').innerHTML) {
      const w = s.wechat || {};
      const stamp = [w.connected, w.login_status, w.error, state.qrDataUrl ? state.qrDataUrl.length : 0].join('|');
      if (stamp !== lastWxStamp) { lastWxStamp = stamp; renderAlerts(); }
    }
    if (prevWx.connected && !(s.wechat || {}).connected && state.page === 'alerts') { /* handled by stamp */ }
  }
  window.__onState = applySnapshot;

  async function refresh() {
    const res = await call('poll');
    if (res) applySnapshot(res);
  }
  function pollMs() { return state.page === 'alerts' ? 1800 : 2500; }
  async function tick() {
    try { await refresh(); } catch (e) { /* ignore */ }
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(tick, pollMs());
  }
  function scheduleSave() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => { saveNow(); }, 480);
  }
  async function saveNow() {
    if (!state.config) return true;
    const res = await call('save_config', clone(state.config));
    if (!res) return false;
    if (res.ok === false) { toast(res.error || '保存失败', 'err'); return false; }
    if (res.config) state.config = res.config;
    if (res.state) { state.snap = res.state; updateChrome(); }
    if (res.meta) state.meta = res.meta;
    return true;
  }

  // ------------------------------------------------------------------ chrome
  function buildNav() {
    $('#brand-mark').innerHTML = icon('shield', 22, 2);
    $('#btn-side-settings').innerHTML = icon('sliders', 17);
    $('#win-min').innerHTML = icon('minus', 16);
    $('#win-max').innerHTML = icon('square', 14);
    $('#win-close').innerHTML = icon('x', 16);
    $('#nav').innerHTML = PAGES.map((p) => `<button type="button" class="nav-item" data-nav="${p.id}">${icon(p.icon, 18)}<span>${esc(p.label)}</span>${p.id === 'alerts' ? '<span class="nav-dot" id="nav-wx-dot"></span>' : ''}${p.id === 'agents' ? '<span class="nav-dot ok"></span>' : ''}</button>`).join('');
    $$('#nav .nav-item').forEach((b) => b.addEventListener('click', () => go(b.dataset.nav)));
    $('#btn-side-settings').addEventListener('click', () => go('settings'));
  }
  function updateChrome() {
    const snap = state.snap || {}; const meta = state.meta || {}; const cfg = state.config || {};
    $$('#nav .nav-item').forEach((b) => b.classList.toggle('active', b.dataset.nav === state.page));
    const wx = snap.wechat || {};
    const dot = $('#nav-wx-dot'); if (dot) { dot.className = 'nav-dot ' + (wx.connected ? 'ok' : ''); }
    const paused = !!snap.paused;
    $('#crumb').innerHTML = `<span>工作台</span><span class="sep">/</span><b>${esc(PAGE_TITLES[state.page] || '')}</b>`;
    const ts = $('#top-status'); ts.className = 'top-status' + (paused ? ' paused' : '');
    ts.innerHTML = `<span class="dot"></span>${paused ? '已暂停' : '保护中'}`;
    const bp = $('#btn-pause');
    bp.innerHTML = paused ? `${icon('play', 14)} 继续守护` : `${icon('pause', 14)} 暂停守护`;
    bp.title = paused ? '恢复守护并回放暂停期间的完成事件' : '暂停收放窗口、语音与通知';
    $('#side-version').textContent = 'v' + (meta.version || '2.0.0');
    const ss = $('#side-status');
    const speechOn = cfg.speech ? cfg.speech.enabled !== false : true;
    if (paused) {
      ss.innerHTML = `<div class="row"><span class="pulse-dot paused"></span>守护已暂停</div><div class="sub">期间完成的事件会被保留，继续后自动回放。</div>`;
    } else {
      ss.innerHTML = `<div class="row"><span class="pulse-dot"></span>后台守护中</div><div class="sub">端口 ${esc(snap.port || (cfg.signal && cfg.signal.port) || '—')} · 语音${speechOn ? '开' : '关'} · 微信${wx.connected ? '已连接' : '未连接'}</div>`;
    }
  }
  function go(page) {
    if (!PAGE_TITLES[page]) page = 'overview';
    state.page = page; closeModal();
    render();
    if (page === 'history') loadLogsThenRender();
  }
  window.goPage = go;
  function render() {
    const main = $('#main');
    if (state.page === 'overview') renderOverview();
    else if (state.page === 'agents') renderAgents();
    else if (state.page === 'apps') renderApps();
    else if (state.page === 'alerts') renderAlerts();
    else if (state.page === 'history') renderHistory();
    else if (state.page === 'settings') renderSettings();
    main.scrollTop = 0;
    updateChrome();
  }

  // ------------------------------------------------------------------ overview
  function renderOverview() {
    const main = $('#main'); const snap = state.snap || {}; const cfg = state.config || {}; const meta = state.meta || {};
    const sessions = snap.sessions || []; const done = snap.done_count || 0; const pending = snap.pending_count || 0;
    const apps = (cfg.apps || []).filter((a) => a.selected);
    const wx = snap.wechat || {};
    const speech = cfg.speech || {};
    const hotkeyAccept = (cfg.behavior && cfg.behavior.hotkey_accept) || 'Ctrl+Alt+F9';
    const hotkeyDone = (cfg.behavior && cfg.behavior.hotkey_done) || 'Ctrl+Alt+F10';
    const paused = !!snap.paused;
    const wxChip = wx.connected ? `<span class="chip mint">已连接</span>` : (wx.available ? `<span class="chip gray">待扫码</span>` : `<span class="chip gray">未启动</span>`);
    const wxSub = wx.connected ? (wx.user_masked || '微信通知已送达可用') : (wx.available ? '扫码登录后，任务完成消息会发到微信' : '打开「提醒与微信」获取登录二维码');
    const voiceSub = speech.enabled ? `音色 ${esc(speech.voice || '系统默认')}${speech.bluetooth_device ? ' · 蓝牙 ' + esc(speech.bluetooth_device) : ''}` : '语音提醒已关闭';
    const appsHtml = apps.length ? apps.map((a) => `<span class="mini-chip">${esc(a.name || a.id)}</span>`).join('') : `<span class="mini-chip">尚未选择娱乐 App</span>`;
    const greet = paused ? '守护已暂停' : (done > 0 ? `${done} 个任务已完成` : '正在守护你的专注');

    const hero = `
    <div class="view">
      <div class="hero-grid">
        <section class="card hero">
          <div class="hero-copy">
            <span class="eyebrow">${icon('sparkles', 13)} QUIET ORBIT · ${paused ? '已暂停' : '专注模式'}</span>
            <h1>去做你的事，<em>完成的那一刻，<br>我们叫你回来。</em></h1>
            <p>AIWatch 在后台替你留意所有智能体。完成时收起娱乐窗口、把智能体带到前台，并用悬浮提示、语音和微信把你叫回来。</p>
            <div class="hero-actions">
              <button class="btn primary" type="button" data-action="test-notification">${icon('play', 15)} 发送测试通知</button>
              <button class="btn" type="button" data-action="restore-previous">${icon('rotate', 15)} 恢复上次收起</button>
              <button class="btn ghost" type="button" data-action="hide-entertainment">${icon('minus', 15)} 收起娱乐 App</button>
            </div>
            <div class="hero-stats">
              <div class="stat"><div class="num">${done}</div><div class="lbl">已完成</div></div>
              <div class="stat"><div class="num" style="color:${pending ? 'var(--amber)' : 'inherit'}">${pending}</div><div class="lbl">待确认</div></div>
              <div class="stat"><div class="num">${(cfg.agents || []).filter((a) => a.enabled !== false).length}</div><div class="lbl">在守护的智能体</div></div>
              <div class="stat"><div class="num">${fmtUptime(snap.uptime_s)}</div><div class="lbl">已守护时长</div></div>
            </div>
          </div>
          <div class="orbit" aria-hidden="true">
            <span class="o-label top">FOCUS MODE</span>
            <svg viewBox="0 0 220 220" fill="none">
              <circle cx="110" cy="110" r="102" stroke="rgba(255,255,255,.055)" stroke-width="1"/>
              <g class="r1"><circle cx="110" cy="110" r="86" stroke="rgba(124,231,194,.18)" stroke-width="1" stroke-dasharray="2 7"/><circle cx="110" cy="24" r="4" fill="#7ce7c2"/><circle cx="196" cy="110" r="2.5" fill="rgba(255,255,255,.4)"/></g>
              <g class="r2"><circle cx="110" cy="110" r="66" stroke="rgba(141,180,255,.17)" stroke-width="1"/><circle cx="110" cy="44" r="3" fill="#8db4ff"/></g>
              <g class="r3"><circle cx="110" cy="110" r="48" stroke="rgba(255,255,255,.08)" stroke-width="1"/><circle cx="110" cy="62" r="3.5" fill="#ffc66d"/><circle cx="158" cy="110" r="2" fill="rgba(124,231,194,.7)"/></g>
            </svg>
            <div class="orbit-core">${icon('shield', 26, 1.9)}<span>${paused ? 'PAUSED' : 'WATCH'}</span></div>
            <span class="o-label bottom">AIWATCH · 2.0</span>
          </div>
        </section>

        <div class="side-stack">
          <section class="card channel-card">
            <div class="channel-head"><h3>提醒通道</h3><span>CHANNELS</span></div>
            <div class="channel-row">
              <div class="channel-ico voice">${icon('volume', 17)}</div>
              <div class="txt"><div class="t">语音播报</div><div class="s">${voiceSub}</div></div>
              <button class="go" type="button" data-action="goto" data-page="alerts" title="语音设置">${icon('chevronRight', 17)}</button>
            </div>
            <div class="channel-row">
              <div class="channel-ico wx">${icon('chat', 17)}</div>
              <div class="txt"><div class="t">微信通知 ${wxChip}</div><div class="s">${esc(wxSub)}</div></div>
              <button class="go" type="button" data-action="goto" data-page="alerts" title="微信连接">${icon('chevronRight', 17)}</button>
            </div>
          </section>
          <section class="card shield-mini">
            <span class="t">${icon('shield', 14)} 本轮娱乐保护</span>
            ${appsHtml}${apps.length > 3 ? `<span class="mini-chip more">+${apps.length - 3}</span>` : ''}
            <button class="link-btn" type="button" data-action="goto" data-page="apps" style="margin-left:auto">管理</button>
          </section>
        </div>
      </div>

      <div class="section-head">
        <div><h2>智能体会话</h2><div class="hint">${greet}。最近有动静的会话会自动排在这里。</div></div>
        <button class="link-btn" type="button" data-action="goto" data-page="agents">管理智能体 →</button>
      </div>
      <div class="session-grid">
        ${sessions.length ? sessions.slice(0, 6).map(sessionCard).join('') : `<div class="empty-sessions"><b>现在很安静，没有新的任务完成。</b>下个任务开始时，直接去刷抖音或忙别的事——完成的那一刻我们会把你叫回来。</div>`}
      </div>

      <div class="section-head">
        <div><h2>最近动态</h2><div class="hint">收放记录、提醒与通道状态</div></div>
        <button class="link-btn" type="button" data-action="goto" data-page="history">全部记录 →</button>
      </div>
      <section class="card activity-card">
        ${(snap.activity || []).slice(-6).reverse().map(activityRow).join('') || '<div class="act-row"><span class="act-text">还没有动态。点击「发送测试通知」走一遍完整流程。</span></div>'}
      </section>
      <p class="fade-note" style="margin-top:18px">快捷键 ${esc(hotkeyAccept)} 打开面板 · ${esc(hotkeyDone)} 手动标记本轮完成 · 数据目录 ${esc(meta.data_dir || '')}</p>
    </div>`;
    main.innerHTML = hero;
  }
  function sessionCard(s) {
    const st = s.state || 'idle'; const done = st === 'done';
    const time = fmtClock(s.last_event_at);
    const display = s.display || s.agent_id || '智能体';
    return `<article class="card session-card ${esc(st)}">
      <div class="session-top">
        <div class="avatar" style="${avatarStyle(s.agent_id || display)}">${esc(initials(display))}</div>
        <div style="min-width:0"><div class="session-name">${esc(display)}</div><div class="session-meta">${esc(s.agent_id || '')} · ${done ? '等待你确认' : '需要你确认'}</div></div>
        ${stateChip(st)}
      </div>
      <div class="session-summary">${esc(s.summary || '这个智能体没有附带摘要，去窗口看看它做了什么。')}</div>
      <div class="session-foot"><span>第 ${esc(s.turn_no || 1)} 轮 · ${esc(s.last_source || 'signal')}</span><span>${time}</span></div>
    </article>`;
  }
  function activityRow(a) {
    return `<div class="act-row"><span class="act-time">${fmtClock(a.at)}</span><span class="act-dot ${esc(a.level || 'info')}"></span><span class="act-text" title="${esc(a.text || '')}">${esc(a.text || '')}</span></div>`;
  }

  // ------------------------------------------------------------------ agents
  function renderAgents() {
    const cfg = state.config || {}; const agents = cfg.agents || [];
    $('#main').innerHTML = `
      <div class="view">
        <div class="page-head">
          <div><h1>智能体</h1><p>告诉 AIWatch 每个智能体长什么样。任务完成后，它会按这里配置的进程名和标题找到对应窗口，带到前台并在多个完成时自动分屏。</p></div>
          <div class="actions"><button class="btn primary" type="button" data-action="add-agent">${icon('plus', 15)} 添加智能体</button></div>
        </div>
        <div class="card list-card">
          ${agents.map((a, i) => `
            <div class="agent-edit">
              <div class="avatar" style="${avatarStyle(a.id || a.name)}">${esc(initials(a.name || a.id))}</div>
              <div class="fields">
                <div class="f-cell"><label>显示名称</label><input class="input" data-model="agents.${i}.name" value="${esc(a.name || '')}" placeholder="例如 ZCode"></div>
                <div class="f-cell"><label>启动程序（可留空）</label><input class="input" data-model="agents.${i}.exe" value="${esc(a.exe || '')}" placeholder="C:\\...\\app.exe"></div>
                <div class="f-cell"><label>进程名（逗号分隔）</label><input class="input" data-model="agents.${i}.process" data-type="list" value="${esc((a.process || []).join(', '))}" placeholder="zcode.exe"></div>
                <div class="f-cell"><label>标题正则（可留空）</label><input class="input" data-model="agents.${i}.title_re" value="${esc(a.title_re || '')}" placeholder="(ZCode|zcode)"></div>
                <div class="f-cell"><label>完成信号</label><select class="input" data-model="agents.${i}.adapter">${agentAdapterOptions(a.adapter)}</select></div>
                <div class="switch-cell"><label class="switch"><input type="checkbox" data-bool="agents.${i}.enabled" ${a.enabled !== false ? 'checked' : ''}><span class="track"></span></label><span>启用</span></div>
                <div class="f-cell"><label>&nbsp;</label><button class="btn small danger icon-only" type="button" data-action="del-agent" data-index="${i}" title="删除这个智能体">${icon('trash', 14)}</button></div>
              </div>
            </div>`).join('') || `<div class="empty-sessions" style="margin:20px"><b>还没有智能体</b>点击右上角「添加智能体」开始。</div>`}
        </div>
        <p class="fade-note">提示：ZCode 的完成信号来自已注册的 Stop 钩子（适配器选 Hook）。Trae / DeepSeek Harness / ChatGPT 等可使用「外部信号」或由托盘/快捷键手动标记完成。找不到窗口时不会报错，只会在日志里留下一条记录，不影响娱乐窗口收起与语音提醒。</p>
        <div style="margin-top:16px;display:flex;gap:9px;flex-wrap:wrap">
          <button class="btn" type="button" data-action="goto" data-page="apps">${icon('sparkles', 15)} 配置娱乐 App 清单</button>
          <button class="btn ghost" type="button" data-action="goto" data-page="history">查看运行日志</button>
        </div>
      </div>`;
  }
  function agentAdapterOptions(cur) {
    const list = [['hook', 'Hook 回调'], ['external', '外部信号'], ['poll', '轮询检测'], ['uia', '界面检测']];
    if (cur && !list.some((x) => x[0] === cur)) list.push([cur, cur]);
    return list.map(([v, l]) => `<option value="${esc(v)}" ${v === (cur || 'external') ? 'selected' : ''}>${esc(l)}</option>`).join('');
  }

  // ------------------------------------------------------------------ apps
  function renderApps() {
    const cfg = state.config || {}; const apps = cfg.apps || [];
    $('#main').innerHTML = `
      <div class="view">
        <div class="page-head">
          <div><h1>娱乐 App</h1><p>AI 任务完成时，这里被勾选的程序会最小化收起，窗口位置会记住，随时可以一键恢复。你可以在任务期间自由打开它们。</p></div>
          <div class="actions"><button class="btn primary" type="button" data-action="picker-open">${icon('search', 15)} 从运行中的程序选择…</button><button class="btn" type="button" data-action="add-app">${icon('plus', 15)} 添加自定义</button></div>
        </div>
        <div class="card list-card">
          ${apps.map((a, i) => `
            <div class="list-row">
              <label class="switch"><input type="checkbox" data-bool="apps.${i}.selected" ${a.selected ? 'checked' : ''}><span class="track"></span></label>
              <div class="channel-ico" style="background:rgba(124,231,194,.09);color:var(--mint)">${icon('sparkles', 17)}</div>
              <div class="row-main">
                <div class="row-title">${esc(a.name || a.id)} ${a.selected ? '<span class="chip mint" style="font-size:10.5px;padding:1px 8px">完成后收起</span>' : ''}</div>
                <div class="row-sub"><span class="tag-code">${esc((a.process || []).join(', '))}</span>${a.title_re ? ` · 标题 ${esc(a.title_re)}` : ''}${a.path_hint ? ` · ${esc(a.path_hint)}` : ''}</div>
              </div>
              <div class="row-actions">
                <button class="btn small ghost" type="button" data-action="edit-app" data-index="${i}">编辑</button>
                <button class="btn small danger icon-only" type="button" data-action="del-app" data-index="${i}" title="移除">${icon('trash', 14)}</button>
              </div>
            </div>`).join('') || `<div class="empty-sessions" style="margin:20px"><b>清单是空的</b>点击「从运行中的程序选择…」把抖音、微信等加进来。</div>`}
        </div>
        <p class="fade-note">收放采用「最小化」而不是强制结束进程，不丢消息、不丢草稿，微信和 QQ 也不会被强制退出。仅当进程名命中并且标题正则匹配时才会收起，避免误伤同名的其它窗口。</p>
      </div>`;
  }
  function openAppModal(index) {
    const cfg = state.config || {}; const app = index == null ? { id: 'app-' + Math.floor(Date.now() / 1000), name: '', process: [], title_re: '', path_hint: '', selected: true } : cfg.apps[index];
    state.appEditing = { index };
    openModal(`<div class="modal-head"><h3>${index == null ? '添加自定义 App' : '编辑 ' + esc(app.name || app.id)}</h3><button class="btn small ghost icon-only" type="button" data-action="modal-close">${icon('x', 16)}</button></div>
      <div class="modal-body">
        <div class="form-grid">
          <div class="field"><label>显示名称</label><input class="input" id="m-app-name" value="${esc(app.name || '')}" placeholder="例如 抖音"></div>
          <div class="field"><label>标题正则（可留空，留空匹配任意标题）</label><input class="input" id="m-app-title" value="${esc(app.title_re || '')}" placeholder="(抖音|Douyin)"></div>
          <div class="field full"><label>进程名（多个用逗号分隔）</label><input class="input" id="m-app-proc" value="${esc((app.process || []).join(', '))}" placeholder="douyin.exe, douyinapp.exe"></div>
          <div class="field full"><label>安装路径提示（可留空）</label><input class="input" id="m-app-path" value="${esc(app.path_hint || '')}" placeholder="C:\\Program Files\\..."></div>
        </div>
      </div>
      <div class="modal-foot"><button class="btn ghost" type="button" data-action="modal-close">取消</button><button class="btn primary" type="button" data-action="save-app-modal">${icon('check', 15)} 保存</button></div>`);
  }
  async function saveAppModal() {
    const idx = state.appEditing ? state.appEditing.index : null; const cfg = state.config;
    const name = $('#m-app-name').value.trim(); const procs = $('#m-app-proc').value.split(/[,，\s]+/).map((x) => x.trim()).filter(Boolean);
    if (!name || !procs.length) { toast('请填写显示名称和至少一个进程名', 'err'); return; }
    const data = { name, process: procs, title_re: $('#m-app-title').value.trim(), path_hint: $('#m-app-path').value.trim() };
    if (idx == null) { cfg.apps.push({ id: 'app-' + Date.now(), selected: true, class_re: '.+', ...data }); }
    else { Object.assign(cfg.apps[idx], data); }
    closeModal(); await saveNow(); render(); toast('已保存');
  }
  async function openPicker() {
    openModal(`<div class="modal-head"><h3>从运行中的程序选择</h3><button class="btn small ghost icon-only" type="button" data-action="modal-close">${icon('x', 16)}</button></div><div class="modal-body"><p class="fade-note">正在读取当前可见的窗口…</p></div>`);
    const list = await call('get_candidates');
    state.picker = Array.isArray(list) ? list : (list && list.candidates) || [];
    renderPicker();
  }
  function renderPicker() {
    const list = state.picker || [];
    openModal(`<div class="modal-head"><h3>从运行中的程序选择</h3><button class="btn small ghost icon-only" type="button" data-action="modal-close">${icon('x', 16)}</button></div>
      <div class="modal-body">
        <div class="picker-search"><div style="display:flex;gap:8px"><input class="input" id="picker-search" placeholder="搜索进程名或窗口标题…" autocomplete="off"><button class="btn small" type="button" data-action="picker-open">${icon('refresh', 14)}</button></div></div>
        <div class="pick-list" id="pick-list">
          ${list.length ? list.map((c) => `<button class="pick-row" type="button" data-action="pick-candidate" data-exe="${esc(c.exe)}" data-win="${esc(c.title || '')}"><span class="pick-row-ico">${icon('monitor', 17)}</span><span style="min-width:0"><div class="exe">${esc(c.exe)}</div><div class="win">${esc(c.title || '（无标题）')}</div></span><span class="cnt">${c.window_count || 1} 个窗口</span></button>`).join('') : '<p class="fade-note" style="padding:18px 4px">没有发现可选的窗口。请打开抖音或其它 App 后再试。</p>'}
        </div>
      </div>
      <div class="modal-foot"><span class="fade-note" style="margin-right:auto">选择后会自动加入清单并勾选收起</span><button class="btn ghost" type="button" data-action="modal-close">取消</button></div>`);
    const inp = $('#picker-search');
    if (inp) inp.addEventListener('input', () => {
      const q = inp.value.trim().toLowerCase();
      $$('#pick-list .pick-row').forEach((r) => { r.style.display = (!q || (r.dataset.exe || '').toLowerCase().includes(q) || (r.dataset.win || '').toLowerCase().includes(q)) ? '' : 'none'; });
    });
  }
  async function pickCandidate(exe, win) {
    if (!exe) return;
    const cfg = state.config; const existing = (cfg.apps || []).find((a) => (a.process || []).some((p) => p.toLowerCase() === exe.toLowerCase()));
    if (existing) { existing.selected = true; }
    else {
      const base = exe.replace(/\.exe$/i, '');
      cfg.apps.push({ id: 'app-' + Date.now(), name: base, selected: true, process: [exe], class_re: '.+', title_re: '', path_hint: '', launch_exe: null });
    }
    closeModal(); await saveNow();
    if (state.page === 'apps') render(); else state.page = 'apps', render();
    toast(`已加入清单：${exe}`);
  }

  // ------------------------------------------------------------------ alerts
  function voiceList() {
    const vs = (state.meta && state.meta.speech_voices) || [];
    return vs.map((v) => (typeof v === 'string' ? v : (v && (v.name || v.Name || v.display || '')) || '')).filter(Boolean);
  }
  function renderAlerts() {
    const cfg = state.config || {}; const s = state.snap || {}; const wx = s.wechat || {};
    const wcfg = cfg.wechat || {}; const sp = cfg.speech || {};
    const connected = !!wx.connected;
    const voices = voiceList(); const curVoice = sp.voice || (voices[0] || '');
    const displayStatus = connected ? `已连接${wx.user_masked ? ' · ' + wx.user_masked : ''}` : (wx.available ? (wx.configured ? '等待登录确认' : '桥接已就绪，尚未扫码') : '桥接服务未启动');
    const showQr = !!state.qrDataUrl && !connected;
    const step1 = connected || showQr ? 'done' : 'active'; const step2 = connected ? 'done' : (showQr ? 'active' : '');
    const step3 = connected ? 'done' : (showQr ? '' : 'active');
    const err = wx.error || '';
    const qrBox = connected
      ? `<div class="qr-box"><div class="qr-placeholder" style="background:linear-gradient(160deg,#0d2a22,#081611);border-color:rgba(124,231,194,.25);color:var(--mint)">${icon('check', 46, 2)}<span style="color:#c8f7e8;font-size:12.5px;font-weight:600">微信通知已就绪</span><span style="color:#7fa99c;font-size:11px">任务完成时会发到这里</span></div></div>`
      : showQr ? `<div class="qr-box"><img src="${state.qrDataUrl}" alt="微信登录二维码"></div>`
      : `<div class="qr-box"><div class="qr-placeholder">${icon('qr', 38)}<span>微信扫码登录</span><span style="color:#7f93ad;">点击右侧按钮生成二维码</span></div></div>`;
    const buttons = connected
      ? `<button class="btn primary" type="button" data-action="wechat-test">${icon('bell', 15)} 发送测试通知</button><button class="btn danger" type="button" data-action="wechat-logout">退出微信</button>`
      : showQr
        ? `<button class="btn primary" type="button" data-action="wechat-start" ${busyWx ? 'disabled' : ''}>${icon('refresh', 15)} 刷新二维码</button><button class="btn" type="button" data-action="wechat-cancel">取消登录</button>`
        : `<button class="btn primary" type="button" data-action="wechat-start" ${busyWx ? 'disabled' : ''}>${icon('qr', 15)} 生成登录二维码</button>`;
    const verifyHtml = (!connected && state.needVerify) ? `<div style="margin-top:12px;display:flex;gap:8px;align-items:center"><input class="input" id="wx-code" placeholder="输入手机微信上显示的验证码" style="max-width:260px"><button class="btn small" type="button" data-action="wechat-verify">提交验证码</button></div>` : '';

    $('#main').innerHTML = `
      <div class="view">
        <div class="page-head">
          <div><h1>提醒与微信</h1><p>任务完成时，让提醒找到你——无论你正在看屏幕，还是在外面。</p></div>
          <div class="actions"><button class="btn" type="button" data-action="voice-test">${icon('volume', 15)} 试听语音</button></div>
        </div>
        <div class="alert-grid">
          <section class="card wechat-hero full-span">
            ${qrBox}
            <div class="wx-copy">
              <span class="eyebrow">${icon('chat', 13)} WECHAT BRIDGE</span>
              <h2>${connected ? '微信已连接，任务完成会直接通知你' : '扫码连接微信，不再错过任何一次完成'}</h2>
              <div class="wx-badge"><span class="dot ${connected ? 'ok' : ''}"></span>${esc(displayStatus)}${wx.queue_size ? ` · ${wx.queue_size} 条待发送` : ''}</div>
              <p>不需要注册开放平台、不需要服务器。用手机微信扫一扫并确认后，AIWatch 会通过本机安全桥接把完成消息发回你的微信（扫码的账号与给该账号发消息的对话），随时收到提醒。</p>
              <div class="steps">
                <div class="step ${step1}"><span class="n">1</span><span>点击「生成登录二维码」，用微信扫描</span></div>
                <div class="step ${step2}"><span class="n">2</span><span>在手机上确认登录，等待连接就绪</span></div>
                <div class="step ${step3}"><span class="n">3</span><span>保持 AIWatch 在后台常驻，任务完成时微信会收到消息</span></div>
              </div>
              <div class="wx-actions">${buttons}</div>
              ${verifyHtml}
              ${err ? `<div class="fade-note" style="color:var(--amber);margin-top:10px">${esc(err)}</div>` : ''}
            </div>
          </section>

          <section class="card form-card">
            <div class="section-head" style="margin-top:0"><div><h2>语音播报</h2><div class="hint">用蓝牙音箱或默认扬声器把你叫回来</div></div><span class="chip gray">VOICE</span></div>
            <div class="pref-row"><div><div class="pt">开启语音提醒</div><div class="ps">任务完成时用中文朗读提醒内容</div></div><label class="switch"><input type="checkbox" data-bool="speech.enabled" ${sp.enabled !== false ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">朗读音色</div><div class="ps">系统已安装的中文语音包</div></div><select class="input" style="max-width:230px" data-model="speech.voice"><option value="">系统默认</option>${voices.map((v) => `<option value="${esc(v)}" ${v === curVoice ? 'selected' : ''}>${esc(v)}</option>`).join('')}${curVoice && !voices.includes(curVoice) ? `<option value="${esc(curVoice)}" selected>${esc(curVoice)}</option>` : ''}</select></div>
            <div class="pref-row"><div><div class="pt">语速与音量</div><div class="ps">语速 ${esc(sp.rate)} · 音量 <span id="vol-label">${esc(sp.volume)}</span>%</div></div><div style="display:flex;gap:8px;align-items:center"><input type="range" data-model="speech.rate" data-type="number" min="-10" max="10" value="${esc(sp.rate ?? 0)}" style="width:86px;accent-color:var(--mint)"><input type="range" data-model="speech.volume" data-type="number" min="0" max="100" value="${esc(sp.volume ?? 85)}" style="width:100px;accent-color:var(--mint)"></div></div>
            <div class="pref-row"><div><div class="pt">蓝牙 / 指定输出设备</div><div class="ps">可填设备名关键词（如 JBL、小度）；留空用系统默认输出</div></div><input class="input" style="max-width:190px" data-model="speech.bluetooth_device" value="${esc(sp.bluetooth_device || '')}" placeholder="系统默认"></div>
            <div class="pref-row"><div><div class="pt">待确认时也播报</div><div class="ps">智能体需要你确认下一步时同样提醒</div></div><label class="switch"><input type="checkbox" data-bool="speech.speak_on_pending" ${sp.speak_on_pending ? 'checked' : ''}><span class="track"></span></label></div>
          </section>

          <section class="card form-card">
            <div class="section-head" style="margin-top:0"><div><h2>微信通知设置</h2><div class="hint">通知时机与消息内容</div></div><span class="chip mint">${connected ? '已就绪' : '待连接'}</span></div>
            <div class="pref-row"><div><div class="pt">开启微信提醒</div><div class="ps">任务完成时通过微信桥接发送消息</div></div><label class="switch"><input type="checkbox" data-bool="wechat.enabled" ${wcfg.enabled !== false ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">任务完成时提醒</div><div class="ps">智能体完成并等待下一条指令时发送</div></div><label class="switch"><input type="checkbox" data-bool="wechat.notify_on_complete" ${wcfg.notify_on_complete !== false ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">待确认时提醒</div><div class="ps">智能体需要你确认时也发送一条消息</div></div><label class="switch"><input type="checkbox" data-bool="wechat.notify_on_pending" ${wcfg.notify_on_pending ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">合并发送间隔</div><div class="ps">多个任务同时完成时，在此时间内合并防打扰</div></div><div style="display:flex;align-items:center;gap:6px"><input class="input" type="number" min="0" max="120" step="1" style="width:88px" data-model="wechat.dedupe_window_s" data-type="number" value="${esc(wcfg.dedupe_window_s ?? 8)}"><span class="fade-note">秒</span></div></div>
            <div class="field" style="margin-top:14px"><label style="font-size:12px;font-weight:600;color:#b6c2d2">消息模板</label>
              <textarea class="input" rows="4" style="margin-top:6px" data-model="wechat.message_template">${esc(wcfg.message_template || '')}</textarea>
              <div class="desc">可用变量：{agent} 智能体名称，{summary} 任务摘要，{time} 当前时间。</div>
            </div>
          </section>
        </div>
        <p class="fade-note" style="margin:16px 4px 0">微信连接由本机 WeChat Bridge 维护登录态，登录一次可长期使用；如二维码过期，点「刷新二维码」即可。扫码后若提示需要验证码，会在此页面出现验证码输入框。</p>
      </div>`;
  }
  async function wechatStart() {
    if (busyWx) return; busyWx = true; renderAlerts();
    try {
      const res = await call('wechat_start');
      if (res && res.ok !== false) {
        state.qrDataUrl = res.png || '';
        state.qrState = res.state || null;
        state.needVerify = !!(res.state && /verify/i.test(JSON.stringify(res.state)));
        if (!res.png && res.qr) state.qrDataUrl = '';
        toast(state.qrDataUrl || res.qr ? '二维码已生成，请用手机微信扫码' : '已请求登录，请留意微信');
      } else if (res) {
        toast(res.error || '无法生成二维码，请检查微信桥接服务', 'err');
      }
      await refresh();
    } finally { busyWx = false; renderAlerts(); }
  }
  async function wechatPoll() { await refresh(); }

  // ------------------------------------------------------------------ history
  async function loadLogsThenRender() {
    const text = await call('log_tail', 160);
    state.logs = typeof text === 'string' ? text : (text && text.text) || '';
    if (state.page === 'history') renderHistory();
  }
  function renderHistory() {
    const snap = state.snap || {}; const sessions = snap.sessions || []; const cfg = state.config || {};
    const logs = state.logs || '（暂无日志。运行一次任务或点击「发送测试通知」后即可看到记录。）';
    $('#main').innerHTML = `
      <div class="view">
        <div class="page-head">
          <div><h1>记录</h1><p>每一次完成、确认与提醒都会留下记录，方便你回头查看发生了什么。</p></div>
          <div class="actions"><button class="btn" type="button" data-action="logs-refresh">${icon('refresh', 15)} 刷新</button><button class="btn" type="button" data-action="open-logs">${icon('folder', 15)} 日志目录</button><button class="btn ghost" type="button" data-action="open-data">${icon('folder', 15)} 数据目录</button></div>
        </div>
        <div class="history-grid">
          <section>
            <div class="section-head" style="margin-top:0"><div><h2>智能体会话</h2><div class="hint">当前会话状态，按最近活动排序</div></div></div>
            <div class="card list-card">
              ${sessions.length ? sessions.map((s) => `<div class="list-row">
                <div class="avatar" style="${avatarStyle(s.agent_id || s.display)}">${esc(initials(s.display || s.agent_id))}</div>
                <div class="row-main"><div class="row-title">${esc(s.display || s.agent_id)} ${stateChip(s.state)}<span class="tag-code">${esc(s.last_source || 'signal')}</span></div><div class="row-sub">${esc(s.summary || '无摘要')}</div></div>
                <div style="text-align:right;flex:none"><div class="fade-note">第 ${esc(s.turn_no || 1)} 轮</div><div class="fade-note">${fmtDateTime(s.last_event_at)}</div></div>
              </div>`).join('') : `<div class="empty-sessions" style="margin:18px"><b>还没有会话记录</b>完成一次任务后这里会出现会话。</div>`}
            </div>
            <div class="section-head"><div><h2>历史事件</h2><div class="hint">最近动作与提醒结果</div></div></div>
            <div class="card activity-card">
              ${(snap.activity || []).slice(-10).reverse().map(activityRow).join('') || '<div class="act-row"><span class="act-text">暂无动态。</span></div>'}
            </div>
          </section>
          <section>
            <div class="section-head" style="margin-top:0"><div><h2>运行日志</h2><div class="hint">最近 160 行 · aiwatch.log</div></div></div>
            <div class="log-box">${esc(logs)}</div>
            <p class="fade-note" style="margin-top:12px">热键 ${esc((cfg.behavior && cfg.behavior.hotkey_accept) || 'Ctrl+Alt+F9')} 打开面板 · ${esc((cfg.behavior && cfg.behavior.hotkey_done) || 'Ctrl+Alt+F10')} 手动标记完成</p>
          </section>
        </div>
      </div>`;
  }

  // ------------------------------------------------------------------ settings
  function renderSettings() {
    const meta = state.meta || {}; const cfg = state.config || {}; const snap = state.snap || {};
    const hk = meta.hotkeys || {};
    $('#main').innerHTML = `
      <div class="view">
        <div class="page-head"><div><h1>设置与关于</h1><p>启动偏好、数据位置与版本信息。大部分调整会即时生效并自动保存。</p></div></div>
        <div class="split-2">
          <section class="card form-card">
            <div class="section-head" style="margin-top:0"><div><h2>启动与系统</h2><div class="hint">让 AIWatch 安静地待在后台</div></div><span class="chip mint">${meta.frozen ? '已打包版本' : '开发模式'}</span></div>
            <div class="pref-row"><div><div class="pt">开机自动启动</div><div class="ps">登录 Windows 后在托盘静默运行</div></div><label class="switch"><input type="checkbox" id="autostart-toggle" ${meta.autostart ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">启动时最小化到托盘</div><div class="ps">不显示主窗口，只保留托盘图标</div></div><label class="switch"><input type="checkbox" data-bool="startup.start_minimized" ${cfg.startup && cfg.startup.start_minimized ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">完成时自动收起娱乐 App</div><div class="ps">总开关：关闭后不会最小化任何娱乐窗口</div></div><label class="switch"><input type="checkbox" data-bool="behavior.minimize_on_complete" ${!cfg.behavior || cfg.behavior.minimize_on_complete !== false ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">完成后自动聚焦智能体</div><div class="ps">多个完成时按数量自动分屏 1 / 2 / 3 栏</div></div><label class="switch"><input type="checkbox" data-bool="behavior.focus_on_complete" ${!cfg.behavior || cfg.behavior.focus_on_complete !== false ? 'checked' : ''}><span class="track"></span></label></div>
            <div class="pref-row"><div><div class="pt">允许恢复上次收起的窗口</div><div class="ps">记住每个娱乐窗口原来的位置和大小</div></div><label class="switch"><input type="checkbox" data-bool="behavior.restore_previous" ${!cfg.behavior || cfg.behavior.restore_previous !== false ? 'checked' : ''}><span class="track"></span></label></div>
          </section>

          <section class="card form-card">
            <div class="section-head" style="margin-top:0"><div><h2>数据与配置文件</h2><div class="hint">导出备份或重置</div></div></div>
            <div class="readonly-line"><span class="k">版本</span><span class="v">AIWatch ${esc(meta.version || '2.0.0')} · Quiet Orbit</span></div>
            <div class="readonly-line"><span class="k">数据目录</span><span class="v mono-path">${esc(meta.data_dir || '')}</span></div>
            <div class="readonly-line"><span class="k">配置文件</span><span class="v mono-path">${esc(meta.config_path || '')}</span></div>
            <div class="readonly-line"><span class="k">监听端口</span><span class="v">${esc(snap.port || (cfg.signal && cfg.signal.port) || '—')}（仅本机 127.0.0.1）</span></div>
            <div class="readonly-line"><span class="k">快捷键</span><span class="v">${esc((cfg.behavior && cfg.behavior.hotkey_accept) || 'Ctrl+Alt+F9')} / ${esc((cfg.behavior && cfg.behavior.hotkey_done) || 'Ctrl+Alt+F10')}</span></div>
            <div class="readonly-line"><span class="k">托盘状态</span><span class="v">${meta.tray_ok ? '正常' : '未启用' + (meta.tray_error ? ' · ' + esc(meta.tray_error) : '')}</span></div>
            <div style="display:flex;gap:9px;flex-wrap:wrap;margin-top:16px">
              <button class="btn" type="button" data-action="export-config">${icon('download', 15)} 导出配置</button>
              <button class="btn danger" type="button" data-action="reset-config">${icon('rotate', 15)} 恢复默认</button>
              <button class="btn ghost" type="button" data-action="open-data">${icon('folder', 15)} 数据目录</button>
              <button class="btn ghost" type="button" data-action="open-logs">${icon('folder', 15)} 日志目录</button>
            </div>
          </section>
        </div>
        <section class="card form-card" style="margin-top:16px;display:flex;align-items:center;gap:18px">
          <div class="brand-mark" style="width:46px;height:46px;border-radius:14px">${icon('shield', 24, 2)}</div>
          <div style="flex:1"><div style="font-weight:650;font-size:15px">AIWatch 2.0 — Quiet Orbit</div><div class="fade-note" style="margin-top:2px">AI 干完活的那一刻，把你从抖音里捞回来。本地运行，不收集、不上传你的任务内容。</div></div>
          <span class="chip mint">本地优先</span>
        </section>
      </div>`;
    const auto = $('#autostart-toggle');
    if (auto) auto.addEventListener('change', async () => { const res = await call('set_autostart', !!auto.checked); if (res) { if (res.ok === false) { toast(res.error || '设置开机自启失败', 'err'); } else { state.meta.autostart = !!(res.enabled ?? auto.checked); toast(auto.checked ? '已开启开机自动启动' : '已关闭开机自动启动'); } updateChrome(); } });
  }

  // ------------------------------------------------------------------ modal
  function openModal(html) { $('#modal-root').innerHTML = `<div class="modal-mask" data-mask="1"><div class="modal" role="dialog" aria-modal="true">${html}</div></div>`; }
  function closeModal() { $('#modal-root').innerHTML = ''; state.appEditing = null; }
  document.addEventListener('click', (e) => { if (e.target && e.target.dataset && e.target.dataset.mask) closeModal(); });

  // ------------------------------------------------------------------ actions
  async function exportConfig() {
    if (!(await saveNow())) return;
    const res = await call('export_config');
    if (!res) return;
    const data = res.config || state.config; const text = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
    try {
      const blob = new Blob([text], { type: 'application/json' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'aiwatch-config.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
      toast('配置文件已导出');
    } catch (err) { toast('导出失败：' + err, 'err'); }
  }

  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-action]'); if (!btn) return;
    const act = btn.dataset.action; const idx = btn.dataset.index != null ? Number(btn.dataset.index) : null; const cfg = state.config;
    if (!cfg && act !== 'modal-close') return;
    switch (act) {
      case 'goto': go(btn.dataset.page); break;
      case 'modal-close': closeModal(); break;
      case 'test-notification': {
        btn.disabled = true; const res = await call('test_notification'); btn.disabled = false;
        if (res) {
          if (res.ok === false) toast(res.error || res.message || '测试通知失败', 'err');
          else toast(res.message || '联动测试完成', 'ok');
          const bad = (res.agents || []).filter((a, i) => !a.restored || (i === 0 && !a.focused));
          if (bad.length && res.ok !== false) toast(bad.map(a => `${a.display}: ${a.focused ? '已置前' : a.restored ? '已恢复但未置前' : '恢复失败'} (${a.detail || '无详情'})`).join('；'), 'err');
          await refresh();
        }
        break;
      }
      case 'restore-previous': { const res = await call('restore_previous'); if (res) { if (res.ok === false) toast(res.error || res.message || '没有可恢复的窗口', 'err'); else toast(res.message || '已恢复上次收起的窗口'); await refresh(); } break; }
      case 'hide-entertainment': { const res = await call('hide_entertainment'); if (res) { if (res.ok === false) toast(res.error || res.message || '没有找到需要收起的窗口', 'err'); else toast(res.message || '已收起当前勾选的娱乐窗口'); await refresh(); } break; }
      case 'add-agent': cfg.agents.push({ id: 'agent-' + Math.floor(Math.random() * 9000 + 1000), name: '新智能体', exe: '', process: [], title_re: '', adapter: 'external', enabled: true }); await saveNow(); renderAgents(); break;
      case 'del-agent': if (idx != null) { cfg.agents.splice(idx, 1); await saveNow(); renderAgents(); } break;
      case 'add-app': openAppModal(null); break;
      case 'edit-app': if (idx != null) openAppModal(idx); break;
      case 'save-app-modal': await saveAppModal(); break;
      case 'del-app': if (idx != null) { cfg.apps.splice(idx, 1); await saveNow(); renderApps(); } break;
      case 'picker-open': await openPicker(); break;
      case 'pick-candidate': await pickCandidate(btn.dataset.exe, btn.dataset.win); break;
      case 'wechat-start': await wechatStart(); break;
      case 'wechat-cancel': { const res = await call('wechat_cancel'); state.qrDataUrl = ''; state.qrState = null; state.needVerify = false; toast('已取消登录'); await refresh(); renderAlerts(); break; }
      case 'wechat-logout': { const res = await call('wechat_logout'); state.qrDataUrl = ''; state.qrState = null; state.needVerify = false; if (res && res.ok === false) toast(res.error || '退出失败', 'err'); else toast('已退出微信连接'); await refresh(); renderAlerts(); break; }
      case 'wechat-test': { const res = await call('wechat_test'); if (res) { if (res.ok === false) toast(res.error || res.message || '发送失败', 'err'); else toast(res.message || '测试消息已发送，请查看微信'); } break; }
      case 'wechat-verify': { const inp = $('#wx-code'); const res = await call('wechat_verify', inp ? inp.value.trim() : ''); if (res) { if (res.ok === false) toast(res.error || '验证失败', 'err'); else { toast('验证码已提交'); state.needVerify = false; await refresh(); renderAlerts(); } } break; }
      case 'voice-test': { const res = await call('test_voice', (cfg.speech && cfg.speech.speech_text) || 'AI 任务已完成，等待下一条指令。'); if (res) { if (res.ok === false) toast(res.error || res.message || '语音试听失败', 'err'); else toast(res.message || '已播放测试语音，请留意音箱'); } break; }
      case 'logs-refresh': await loadLogsThenRender(); toast('日志已刷新'); break;
      case 'open-data': await call('open_data_dir'); break;
      case 'open-logs': await call('open_logs_dir'); break;
      case 'export-config': await exportConfig(); break;
      case 'reset-config': {
        if (!confirm('确定恢复默认配置吗？自定义的智能体、娱乐 App 与微信模板都会被重置。')) break;
        const res = await call('reset_config'); if (res && res.ok !== false) { if (res.config) state.config = res.config; if (res.state) state.snap = res.state; if (res.meta) state.meta = res.meta; state.qrDataUrl = ''; toast('已恢复默认配置'); render(); } else if (res) toast(res.error || '重置失败', 'err');
        break;
      }
    }
  });

  // input / change bindings
  document.addEventListener('input', (e) => {
    const t = e.target; if (!t || !t.dataset) return;
    if (t.id === 'picker-search') return;
    if (t.dataset.bool) return;
    if (t.dataset.model && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') && t.type !== 'checkbox') {
      if (!state.config) return;
      let v = t.value; if (t.dataset.type === 'list') v = v.split(/[,，]/).map((x) => x.trim()).filter(Boolean); else if (t.dataset.type === 'number') { v = Number(v); if (Number.isNaN(v)) return; }
      setPath(state.config, t.dataset.model, v); scheduleSave();
      if (t.dataset.model === 'speech.volume') { const lbl = $('#vol-label'); if (lbl) lbl.textContent = t.value; }
    }
  });
  document.addEventListener('change', (e) => {
    const t = e.target; if (!t || !t.dataset) return;
    if (t.dataset.bool) {
      if (!state.config) return; setPath(state.config, t.dataset.bool, !!t.checked); scheduleSave();
      if (t.dataset.bool.startsWith('wechat.') || t.dataset.bool.startsWith('speech.')) { /* stays */ }
      return;
    }
    if (t.tagName === 'SELECT' && t.dataset.model) { let v = t.value; if (t.dataset.type === 'number') v = Number(v); setPath(state.config, t.dataset.model, v); scheduleSave(); }
  });
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModal(); });

  // ------------------------------------------------------------------ demo / mock
  const DEMO = {
    config: {
      schema_version: 1, signal: { http_enabled: true, port: 17870, token: 'demo', poll_enabled: false, poll_interval_s: 3, uia_enabled: false, weak_requires_confirm: true },
      apps: [
        { id: 'douyin', name: '抖音', selected: true, process: ['douyin.exe', 'douyinapp.exe'], title_re: '(抖音|Douyin)', path_hint: '' },
        { id: 'weixin', name: '微信', selected: true, process: ['weixin.exe', 'wechat.exe'], title_re: '(微信|WeChat|Weixin)', path_hint: '' },
        { id: 'qq', name: 'QQ', selected: false, process: ['qq.exe', 'qqnt.exe'], title_re: '(QQ|腾讯QQ)', path_hint: '' },
        { id: 'bilibili', name: '哔哩哔哩', selected: false, process: ['bilibili.exe'], title_re: '(哔哩哔哩|Bilibili)', path_hint: '' },
        { id: 'xiaohongshu', name: '小红书', selected: false, process: ['xiaohongshu.exe', 'rednote.exe'], title_re: '(小红书|RED)', path_hint: '' },
        { id: 'browser', name: '浏览器（按标题判断）', selected: false, process: ['chrome.exe', 'msedge.exe', 'firefox.exe'], title_re: '(抖音|Bilibili|小红书|YouTube)', path_hint: '' },
      ],
      agents: [
        { id: 'zcode-main', name: 'ZCode', exe: '', process: ['zcode.exe'], title_re: '(ZCode|zcode)', adapter: 'hook', enabled: true },
        { id: 'dsh-main', name: 'DeepSeek Harness', exe: '', process: ['DeepSeek Harness.exe'], title_re: '(DeepSeek Harness|DeepSeek)', adapter: 'external', enabled: true },
        { id: 'trae-main', name: 'TRAE', exe: '', process: ['Trae CN.exe', 'trae.exe'], title_re: '(TRAE|Trae)', adapter: 'external', enabled: true },
        { id: 'chatgpt-main', name: 'ChatGPT', exe: '', process: ['ChatGPT.exe'], title_re: '(ChatGPT|chatgpt)', adapter: 'external', enabled: true },
        { id: 'claude-main', name: 'Claude', exe: '', process: ['claude.exe'], title_re: '(Claude)', adapter: 'external', enabled: true },
      ],
      behavior: { minimize_on_complete: true, restore_previous: true, max_split: 3, min_column_width: 420, focus_on_complete: true, focus_debounce_s: 2, hud_seconds: 6, hotkey_accept: 'Ctrl+Alt+F9', hotkey_done: 'Ctrl+Alt+F10', auto_confirm_weak: false },
      speech: { enabled: true, voice: 'Microsoft Huihui Desktop', rate: 0, volume: 85, bluetooth_device: '', speak_on_pending: false, speech_text: '', speech_text_multi: '' },
      wechat: { enabled: true, notify_on_complete: true, notify_on_pending: false, message_template: 'AI 任务已完成，等待下一条指令。\n智能体：{agent}\n摘要：{summary}', dedupe_window_s: 8 },
      startup: { autorun: false, start_minimized: false, language: 'zh-CN' },
      privacy: { log_titles: false, store_summaries: true, history_days: 30 },
    },
    meta: { version: '2.0.0', app_id: 'AIWatch.Desktop.2', data_dir: '%LOCALAPPDATA%\\AIWatch2', logs_dir: '%LOCALAPPDATA%\\AIWatch2\\logs', config_path: '%LOCALAPPDATA%\\AIWatch2\\config.json', hotkeys: { accept: 'Ctrl+Alt+F9', done: 'Ctrl+Alt+F10' }, tray_ok: true, tray_error: '', hud_ok: true, autostart: false, speech_voices: ['Microsoft Huihui Desktop', 'Microsoft Zira Desktop'], frozen: false },
  };
  function demoSnapshot() {
    const t = nowS();
    return {
      hitl_mode: 'strong_only', port: 17870, uptime_s: 7426, bind_error: '', done_count: 2, pending_count: 1, version: '2.0.0', paused: false, deferred_count: 0, minimized_count: 1,
      wechat: { available: true, connected: false, configured: false, paired: false, qr: '', login_status: 'idle', error: '', queue_size: 0, last_sent: {} },
      sessions: [
        { agent_id: 'dsh-main', display: 'DeepSeek Harness', session_id: 's1', state: 'done', turn_no: 3, summary: '论文第三版已改写完成：引言、方法、实验三节已按审稿意见更新，等待你确认。', last_source: 'hook', last_event_at: t - 42 },
        { agent_id: 'zcode-main', display: 'ZCode', session_id: 's2', state: 'done', turn_no: 2, summary: '首页重构完成，12 个组件已通过类型检查与单元测试。', last_source: 'hook', last_event_at: t - 190 },
        { agent_id: 'trae-main', display: 'TRAE', session_id: 's3', state: 'pending', turn_no: 1, summary: '接口联调完成，发现 1 处字段不一致，需要你确认后继续。', last_source: 'external', last_event_at: t - 330 },
      ],
      activity: [
        { at: t - 900, level: 'info', text: 'AIWatch 2.0 启动 · 监听 127.0.0.1:17870' },
        { at: t - 330, level: 'warning', text: 'TRAE 需要确认 · 已通过微信提醒' },
        { at: t - 190, level: 'success', text: 'ZCode 已完成 · 2 个智能体并排分屏' },
        { at: t - 43, level: 'info', text: '语音播报已触发：AI 任务已完成' },
        { at: t - 42, level: 'success', text: 'DeepSeek Harness 已完成 · 收起娱乐窗口并弹出到前台' },
      ],
    };
  }
  function fakeQr() {
    const n = 29; let rects = '';
    let seed = 7; const rnd = () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
    const finder = (x, y) => (x < 7 && y < 7) || (x >= n - 7 && y < 7) || (x < 7 && y >= n - 7);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      if (finder(x, y)) { const lx = x >= n - 7 ? x - (n - 7) : x, ly = y >= n - 7 ? y - (n - 7) : y; const b = lx === 0 || lx === 6 || ly === 0 || ly === 6 || (lx >= 2 && lx <= 4 && ly >= 2 && ly <= 4); if (b) rects += `<rect x="${x + 1}" y="${y + 1}" width="1" height="1"/>`; }
      else if (rnd() > 0.56) rects += `<rect x="${x + 1}" y="${y + 1}" width="1" height="1"/>`;
    }
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 31 31" shape-rendering="crispEdges"><rect width="31" height="31" fill="#fff"/><g fill="#0b1210">${rects}</g></svg>`;
    return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  }
  function createMockApi() {
    state.demo = true; let snap = demoSnapshot(); state.config = clone(DEMO.config); state.meta = clone(DEMO.meta); state.snap = snap;
    const logText = [
      '2026-12-18 09:12:04 INFO  AIWatch 2.0 启动 (port 17870, data %LOCALAPPDATA%\\AIWatch2)',
      '2026-12-18 09:12:04 INFO  tray OK, hotkeys Ctrl+Alt+F9 / Ctrl+Alt+F10',
      '2026-12-18 09:11:02 INFO  hook received: agent=zcode-main event=done turn=2',
      '2026-12-18 09:11:02 INFO  moved 1 entertainment window(s) to minimized state',
      '2026-12-18 09:10:31 INFO  wechat bridge connected, listener ready',
    ].join('\n');
    return {
      boot: async () => ({ config: state.config, state: snap, meta: state.meta }),
      poll: async () => snap,
      save_config: async (p) => { state.config = p; return { ok: true, config: state.config, state: snap, meta: state.meta }; },
      meta: async () => state.meta,
      reset_config: async () => { state.config = clone(DEMO.config); return { ok: true, config: state.config, state: snap, meta: state.meta }; },
      export_config: async () => ({ ok: true, config: state.config }),
      set_autostart: async (en) => { state.meta.autostart = !!en; return { ok: true, enabled: !!en }; },
      test_notification: async () => ({ ok: true, count: 1, message: '已模拟 1 个智能体完成任务' }),
      restore_previous: async () => ({ ok: true, message: '已恢复上次收起的窗口' }),
      hide_entertainment: async () => ({ ok: true, message: '已收起当前勾选的娱乐窗口' }),
      toggle_pause: async () => { snap.paused = !snap.paused; return { ok: true, paused: snap.paused, state: snap }; },
      confirm: async () => ({ ok: true }),
      mark_done: async () => ({ ok: true }),
      test_voice: async () => ({ ok: true, message: '已播放测试语音' }),
      get_candidates: async () => ([
        { exe: 'douyin.exe', title: '抖音', window_count: 1 }, { exe: 'msedge.exe', title: '哔哩哔哩 (゜-゜)つロ 干杯~-bilibili', window_count: 3 },
        { exe: 'weixin.exe', title: '微信', window_count: 1 }, { exe: 'WeChatAppEx.exe', title: '微信', window_count: 1 },
        { exe: 'texstudio.exe', title: 'texstudio — paper.tex', window_count: 1 }, { exe: 'Code.exe', title: 'AIWatch — Visual Studio Code', window_count: 2 },
      ]),
      open_data_dir: async () => ({ ok: true }), open_logs_dir: async () => ({ ok: true }),
      log_tail: async () => logText,
      wechat_start: async () => { await new Promise((r) => setTimeout(r, 250)); return { ok: true, qr: 'https://liteapp.weixin.qq.com/q/demo', png: fakeQr(), state: { status: 'wait', qr: 'demo' } }; },
      wechat_cancel: async () => ({ ok: true }), wechat_verify: async () => ({ ok: true }), wechat_test: async () => ({ ok: true, message: '测试消息已发送，请查看微信' }),
      wechat_logout: async () => { snap.wechat.connected = false; return { ok: true }; },
      wechat_qr_png: async () => ({ ok: true, png: fakeQr() }),
      window_minimize: async () => {}, window_toggle_maximize: async () => {}, window_close: async () => {},
    };
  }

  // ------------------------------------------------------------------ boot
  function createHttpApi(token) {
    async function rpc(name, args) {
      const res = await fetch('/api/call', {
        method: 'POST',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-AIWatch-Token': token },
        body: JSON.stringify({ name, args: Array.from(args || []) }),
      });
      let data = null;
      try { data = await res.json(); } catch (e) { data = null; }
      if (!data) throw new Error(`本地服务响应异常 (HTTP ${res.status})`);
      if (!data.ok) throw new Error(data.error || '本地服务调用失败');
      return data.result;
    }
    return new Proxy({}, {
      get(_target, name) {
        if (typeof name !== 'string') return undefined;
        // await api.boot() 会把返回值当 thenable 检查 .then；这里必须放行，
        // 否则会被当成一次名为 "then" 的 RPC 调用（unknown action: then）。
        if (name === 'then') return undefined;
        return (...args) => rpc(name, args);
      },
    });
  }
  function resolveApi() {
    return new Promise((resolve, reject) => {
      const params = new URLSearchParams(location.search);
      if (params.get('demo') === '1') { resolve(createMockApi()); return; }
      const token = params.get('token');
      if (token && (location.protocol === 'http:' || location.protocol === 'https:')) {
        // Quiet Orbit Edge shell: loopback HTTP API, no pywebview/.NET bridge.
        document.body.classList.add('edge-shell');
        resolve(createHttpApi(token));
        return;
      }
      const ready = () => !!(window.pywebview && window.pywebview.api);
      if (ready()) { resolve(window.pywebview.api); return; }
      const onReady = () => { cleanup(); if (ready()) resolve(window.pywebview.api); else reject(new Error('桌面桥接未就绪，请重新启动 AIWatch')); };
      const timer = setTimeout(() => { cleanup(); if (ready()) resolve(window.pywebview.api); else reject(new Error('等待桌面桥接超时，请重新启动 AIWatch')); }, 15000);
      function cleanup() { clearTimeout(timer); window.removeEventListener('pywebviewready', onReady); }
      window.addEventListener('pywebviewready', onReady, { once: true });
    });
  }
  async function init() {
    buildNav();
    api = await resolveApi();
    const boot = await api.boot();
    state.config = boot.config || {}; state.snap = boot.state || null; state.meta = boot.meta || {};
    if (!state.config.agents) state.config.agents = [];
    if (!state.config.apps) state.config.apps = [];
    const initialPage = new URLSearchParams(location.search).get('page');
    if (initialPage && PAGE_TITLES[initialPage]) state.page = initialPage;
    updateChrome(); render();
    bindWindowButtons();
    pollTimer = setTimeout(tick, 2600);
  }
  function bindWindowButtons() {
    $('#win-min').addEventListener('click', () => call('window_minimize'));
    $('#win-max').addEventListener('click', () => call('window_toggle_maximize'));
    $('#win-close').addEventListener('click', () => call('window_close'));
    $('#btn-pause').addEventListener('click', async () => {
      const res = await call('toggle_pause'); if (!res) return;
      if (res.ok === false) { toast(res.error || '切换失败', 'err'); return; }
      if (res.state) applySnapshot(res.state); else await refresh();
      toast(res.paused ? '已暂停守护。完成事件会保留，继续后回放。' : '已继续守护' + (res.replayed ? `，回放 ${res.replayed} 条完成事件` : ''));
    });
  }
  document.addEventListener('DOMContentLoaded', () => { init().catch((e) => { $('#main').innerHTML = `<div class="view"><div class="card card-pad"><h2>页面初始化失败</h2><p class="muted">${esc(e && e.message || e)}</p></div></div>`; }); });
})();
