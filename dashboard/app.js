(function () {
'use strict';

/* ============ CONSTANTS ============ */
const SECTIONS = [
  { title: 'Utama', items: [
    { key: 'overview', label: 'Home', icon: '🏠' },
  ]},
  { title: 'Keuangan', items: [
    { key: 'invoice',    label: 'Invoice',    icon: '🧾', permission: 'invoice.read' },
    { key: 'payment',    label: 'Pembayaran', icon: '💳', permission: 'pembayaran.read' },
    { key: 'commission', label: 'Komisi',     icon: '💰', permission: 'komisi.read' },
    { key: 'receivable', label: 'Piutang',    icon: '📈', permission: 'invoice.read' },
  ]},
  { title: 'Penjualan', items: [
    { key: 'penjualan', label: 'Penjualan', icon: '🛒', permission: 'penjualan.read' },
    { key: 'reject',    label: 'Reject',    icon: '❌', permission: 'riject.read' },
  ]},
  { title: 'Operasional', items: [
    { key: 'production', label: 'Produksi',   icon: '🏭', permission: 'produksi.read' },
    { key: 'delivery',   label: 'Pengiriman', icon: '🚚', permission: 'pengiriman.read' },
  ]},
  { title: 'Sistem', items: [
    { key: 'users',  label: 'Users',      icon: '👤', permission: 'users.read' },
    { key: 'audit',  label: 'Audit Log',  icon: '📋', permission: 'audit_log.read' },
    { key: 'nlu',    label: 'NLU',        icon: '🤖' },
    { key: 'health', label: 'Health',     icon: '❤️' },
    { key: 'system', label: 'System',     icon: '⚙️' },
  ]},
];

const STATUS_BADGE = {
  LUNAS:             'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
  LEBIH_BAYAR:       'bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300',
  BELUM_LUNAS:       'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
  LANCAR:            'bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300',
  JATUH_TEMPO:       'bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300',
  PERINGATAN_3_HARI: 'bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300',
  CASH_CPB:          'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300',
  BUKAN_INVOICE:     'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-500',
  AKTIF:             'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
  ACTIVE:            'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300',
  NONAKTIF:          'bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-300',
  INACTIVE:          'bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-300',
  PENDING:           'bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300',
};

const PALETTE = ['#3b82f6','#10b981','#f59e0b','#ef4444','#8b5cf6','#06b6d4','#ec4899','#84cc16'];

const state = { me: null, activeView: null, cache: {} };
const charts = {};

/* ============ UTILS ============ */
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function fmtRp(v) {
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v); if (!isFinite(n)) return esc(v);
  return 'Rp ' + n.toLocaleString('id-ID');
}
function fmtInt(v) {
  if (v === null || v === undefined || v === '') return '—';
  const n = Number(v); if (!isFinite(n)) return esc(v);
  return n.toLocaleString('id-ID');
}
function fmtVal(v) {
  if (v === null || v === undefined || v === '') return '—';
  if (Array.isArray(v)) return v.length + ' item';
  if (typeof v === 'boolean') return v ? 'Ya' : 'Tidak';
  if (typeof v === 'object') return JSON.stringify(v).slice(0, 60);
  return String(v);
}
function fmtDate(v) {
  if (!v) return '—';
  const s = String(v);
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) {
    const [y, m, d] = s.slice(0, 10).split('-');
    return `${d}-${m}-${y}`;
  }
  return s;
}
function isDark() { return document.documentElement.classList.contains('dark'); }
function sortRows(rows, col, dir) {
  const s = [...rows].sort((a, b) => {
    const av = a[col], bv = b[col];
    if (av === bv) return 0;
    if (av === null || av === undefined) return 1;
    if (bv === null || bv === undefined) return -1;
    if (typeof av === 'number' && typeof bv === 'number') return av - bv;
    return String(av).localeCompare(String(bv), 'id');
  });
  return dir === 'desc' ? s.reverse() : s;
}
function downloadCsv(filename, rows, columns) {
  const escCsv = (v) => { const s = v === null || v === undefined ? '' : String(v);
    return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  const head = columns.map(c => escCsv(c.label)).join(',');
  const body = rows.map(r => columns.map(c => escCsv(c.raw ? c.raw(r[c.key], r) : r[c.key])).join(',')).join('\n');
  const blob = new Blob(['\ufeff' + head + '\n' + body], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(a.href);
}

/* ============ THEME ============ */
function applyTheme(t) {
  document.documentElement.dataset.theme = t;
  document.documentElement.classList.toggle('dark', t === 'dark');
  localStorage.setItem('sistadim_theme', t);
  $('#theme-toggle').textContent = t === 'dark' ? '☀' : '☾';
  $('#theme-toggle').setAttribute('aria-label', t === 'dark' ? 'Gunakan tema terang' : 'Gunakan tema gelap');
  Object.keys(charts).forEach(destroyChart);
  if (state.activeView && VIEWS[state.activeView]) VIEWS[state.activeView]().catch(() => {});
}

/* ============ TOAST ============ */
function toast(msg, type = 'info') {
  const bg = { info: 'bg-brand-600', success: 'bg-emerald-600', error: 'bg-red-600', warn: 'bg-amber-600' }[type] || 'bg-brand-600';
  const el = document.createElement('div');
  el.className = `${bg} text-white px-4 py-2 rounded-lg shadow-lg text-xs animate-slide-up max-w-xs`;
  el.textContent = msg;
  $('#toast-container').appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; setTimeout(() => el.remove(), 300); }, 3000);
}

/* ============ DRAWER ============ */
function openDrawer(title, html) {
  $('#drawer-title').textContent = title;
  $('#drawer-body').innerHTML = html;
  $('#drawer-overlay').classList.remove('hidden');
  $('#drawer-overlay').setAttribute('aria-hidden', 'false');
  $('#drawer').classList.remove('translate-x-full');
}
function closeDrawer() {
  $('#drawer-overlay').classList.add('hidden');
  $('#drawer').classList.add('translate-x-full');
  $('#drawer-overlay').setAttribute('aria-hidden', 'true');
}

function closeSidebar() {
  $('#sidebar').classList.remove('mobile-open');
  $('#sidebar-overlay').classList.add('hidden');
  $('#sidebar-toggle').setAttribute('aria-expanded', 'false');
}

/* ============ CHART HELPERS ============ */
function destroyChart(id) { if (charts[id]) { charts[id].destroy(); delete charts[id]; } }
function chartTicks() { return { color: isDark() ? '#94a3b8' : '#64748b' }; }
function chartGrid()  { return { color: isDark() ? '#1e293b' : '#e2e8f0' }; }
function makeChart(id, cfg) {
  destroyChart(id);
  const c = document.getElementById(id); if (!c) return;
  Chart.defaults.font.family = "'Inter', system-ui, sans-serif";
  charts[id] = new Chart(c, cfg);
}

/* ============ COMPONENTS ============ */
function kpiCard({ label, value, hint, icon, color = 'blue' }) {
  const palette = {
    blue:    'from-blue-500 to-indigo-500',
    emerald: 'from-emerald-500 to-teal-500',
    amber:   'from-amber-500 to-orange-500',
    rose:    'from-rose-500 to-pink-500',
    violet:  'from-violet-500 to-purple-500',
    slate:   'from-slate-500 to-slate-600',
  };
  return `<div class="stat-card animate-fade-in">
    <div class="flex items-start justify-between gap-2">
      <div class="min-w-0">
        <div class="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">${esc(label)}</div>
        <div class="mt-1.5 text-xl font-bold text-slate-900 dark:text-white truncate tabular-nums">${value}</div>
        ${hint ? `<div class="mt-1 text-[11px] text-slate-400 dark:text-slate-500 truncate">${esc(hint)}</div>` : ''}
      </div>
      <div class="w-10 h-10 shrink-0 rounded-lg bg-gradient-to-br ${palette[color]} flex items-center justify-center text-lg text-white shadow">${icon}</div>
    </div>
  </div>`;
}

function badge(v) {
  const s = String(v || '').toUpperCase();
  const cls = STATUS_BADGE[s] || 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300';
  return `<span class="inline-flex px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide ${cls}">${esc(s || '—')}</span>`;
}

function skeletonList(n = 5) {
  return `<div class="space-y-2">${Array.from({ length: n }, () => '<div class="skeleton h-10"></div>').join('')}</div>`;
}

function emptyState(icon, msg, actionHtml = '') {
  return `<div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-8 text-center">
    <div class="text-3xl mb-2 opacity-60">${icon}</div>
    <div class="text-sm text-slate-500 dark:text-slate-400">${esc(msg)}</div>
    ${actionHtml ? `<div class="mt-3">${actionHtml}</div>` : ''}
  </div>`;
}

function errorState(msg, onRetry) {
  const id = 'retry-' + Math.random().toString(36).slice(2, 8);
  setTimeout(() => {
    const b = document.getElementById(id);
    if (b && onRetry) b.onclick = onRetry;
  }, 0);
  return `<div class="bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-900 rounded-xl p-6 text-center">
    <div class="text-2xl mb-1">⚠️</div>
    <div class="text-red-700 dark:text-red-300 text-sm">${esc(msg)}</div>
    <button id="${id}" class="mt-3 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700">Coba lagi</button>
  </div>`;
}

/* ============ DATA TABLE ============ */
function renderDataTable(container, opts) {
  container.innerHTML = '';
  const { title, subtitle, columns, rows, rowClick, empty = 'Tidak ada data.', csvName, selectable = true } = opts;
  const st = { page: 1, pageSize: 15, sortCol: null, sortDir: 'asc', search: '', selected: new Set() };

  const wrap = document.createElement('div');
  wrap.className = 'bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden';
  wrap.innerHTML = `
    <div class="px-4 py-2.5 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center gap-2">
      <div class="min-w-0">
        <div class="text-sm font-semibold text-slate-900 dark:text-white">${esc(title || '')}</div>
        ${subtitle ? `<div class="text-[11px] text-slate-500 dark:text-slate-400">${esc(subtitle)}</div>` : ''}
      </div>
      <div class="flex-1"></div>
      <input data-search type="search" placeholder="Cari di tabel…"
             class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800
                    px-2.5 py-1 text-xs w-44 focus:outline-none focus:ring-2 focus:ring-brand-500">
      ${csvName ? `<button data-csv class="rounded-lg border border-slate-300 dark:border-slate-700
             px-2.5 py-1 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">⬇ CSV</button>` : ''}
    </div>
    <div class="overflow-auto" style="max-height: calc(100vh - 380px); min-height: 240px">
      <table class="dt-table min-w-full text-xs">
        <thead class="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400"></thead>
        <tbody></tbody>
      </table>
    </div>
    <div class="px-3 py-2 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
      <div data-info></div>
      <div class="flex-1"></div>
      <select data-size class="rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-1.5 py-1 text-xs">
        <option value="15">15 / halaman</option>
        <option value="30">30 / halaman</option>
        <option value="60">60 / halaman</option>
        <option value="120">120 / halaman</option>
      </select>
      <div data-paginator class="flex items-center gap-1"></div>
    </div>`;
  container.appendChild(wrap);

  const thead = wrap.querySelector('thead');
  const tbody = wrap.querySelector('tbody');
  const info  = wrap.querySelector('[data-info]');
  const pag   = wrap.querySelector('[data-paginator]');
  const sizeSel = wrap.querySelector('[data-size]');
  const searchInput = wrap.querySelector('[data-search]');

  function filtered() {
    let out = rows;
    if (st.search) {
      const q = st.search.toLowerCase();
      out = out.filter(r => columns.some(c => String(r[c.key] ?? '').toLowerCase().includes(q)));
    }
    if (st.sortCol) out = sortRows(out, st.sortCol, st.sortDir);
    return out;
  }

  function paginated(data) {
    const start = (st.page - 1) * st.pageSize;
    return data.slice(start, start + st.pageSize);
  }

  function render() {
    const data = filtered();
    const page = paginated(data);
    const totalPages = Math.max(1, Math.ceil(data.length / st.pageSize));

    // Header
    const cols = (selectable ? [null] : []).concat(columns);
    thead.innerHTML = '<tr>' + cols.map(c => {
      if (c === null) return `<th class="w-8 px-2 py-2"><input type="checkbox" data-select-all class="cursor-pointer"></th>`;
      return `<th class="px-2.5 py-2 text-left" data-col="${esc(c.key)}">
        ${esc(c.label)}${st.sortCol === c.key ? (st.sortDir === 'asc' ? ' ▲' : ' ▼') : ''}
      </th>`;
    }).join('') + '</tr>';

    // Body
    if (!page.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" class="px-4 py-12 text-center text-slate-400 dark:text-slate-500">${esc(empty)}</td></tr>`;
    } else {
      tbody.innerHTML = page.map((r, i) => {
        const realIdx = (st.page - 1) * st.pageSize + i;
        const isSel = st.selected.has(realIdx);
        const trCls = isSel ? 'selected' : '';
        return `<tr class="${trCls} border-b border-slate-100 dark:border-slate-800 ${rowClick ? 'cursor-pointer' : ''}" data-idx="${realIdx}">
          ${selectable ? `<td class="w-8 px-2 py-1.5"><input type="checkbox" data-select-row="${realIdx}" class="cursor-pointer" ${isSel ? 'checked' : ''}></td>` : ''}
          ${columns.map(c => {
            const raw = r[c.key];
            const display = c.render ? c.render(raw, r) : esc(fmtVal(raw));
            return `<td class="px-2.5 py-1.5 text-slate-700 dark:text-slate-300">${display}</td>`;
          }).join('')}
        </tr>`;
      }).join('');
    }

    // Header interactions
    thead.querySelectorAll('th[data-col]').forEach(th => th.onclick = (e) => {
      if (e.target.matches('input')) return;
      const col = th.dataset.col;
      if (st.sortCol === col) st.sortDir = st.sortDir === 'asc' ? 'desc' : 'asc';
      else { st.sortCol = col; st.sortDir = 'asc'; }
      render();
    });

    // Select all / row
    if (selectable) {
      const selAll = thead.querySelector('[data-select-all]');
      if (selAll) {
        const allOnPageSelected = page.every((_, i) => st.selected.has((st.page - 1) * st.pageSize + i));
        selAll.checked = allOnPageSelected && page.length > 0;
        selAll.onchange = () => {
          page.forEach((_, i) => {
            const realIdx = (st.page - 1) * st.pageSize + i;
            if (selAll.checked) st.selected.add(realIdx); else st.selected.delete(realIdx);
          });
          render();
        };
      }
      tbody.querySelectorAll('[data-select-row]').forEach(cb => {
        cb.onchange = (e) => {
          const idx = parseInt(e.target.dataset.selectRow, 10);
          if (e.target.checked) st.selected.add(idx); else st.selected.delete(idx);
          render();
        };
      });
    }

    // Row click
    if (rowClick) {
      tbody.querySelectorAll('tr[data-idx]').forEach(tr => {
        tr.onclick = (e) => {
          if (e.target.matches('input, a, button') || e.target.closest('input, a, button')) return;
          const idx = parseInt(tr.dataset.idx, 10);
          rowClick(data[idx], idx);
        };
      });
    }

    // Info
    const startIdx = data.length ? ((st.page - 1) * st.pageSize + 1) : 0;
    const endIdx = Math.min(st.page * st.pageSize, data.length);
    info.textContent = `Menampilkan ${startIdx}–${endIdx} dari ${data.length} baris` + (st.selected.size ? ` · ${st.selected.size} dipilih` : '');

    // Pagination
    if (totalPages <= 1) { pag.innerHTML = ''; return; }
    let pages = [];
    const win = 5;
    let p0 = Math.max(1, st.page - 2);
    let p1 = Math.min(totalPages, p0 + win - 1);
    if (p1 - p0 < win - 1) p0 = Math.max(1, p1 - win + 1);
    for (let i = p0; i <= p1; i++) pages.push(i);

    pag.innerHTML =
      `<button data-go="1" class="px-1.5 py-1 rounded border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 ${st.page === 1 ? 'opacity-40 cursor-not-allowed' : ''}">«</button>` +
      `<button data-go="${st.page - 1}" class="px-1.5 py-1 rounded border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 ${st.page === 1 ? 'opacity-40 cursor-not-allowed' : ''}">‹</button>` +
      pages.map(p => `<button data-go="${p}" class="px-2 py-1 rounded border ${p === st.page ? 'bg-brand-600 border-brand-600 text-white' : 'border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800'}">${p}</button>`).join('') +
      `<button data-go="${st.page + 1}" class="px-1.5 py-1 rounded border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 ${st.page === totalPages ? 'opacity-40 cursor-not-allowed' : ''}">›</button>` +
      `<button data-go="${totalPages}" class="px-1.5 py-1 rounded border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 ${st.page === totalPages ? 'opacity-40 cursor-not-allowed' : ''}">»</button>`;

    pag.querySelectorAll('button[data-go]').forEach(b => b.onclick = () => {
      const go = parseInt(b.dataset.go, 10);
      if (go < 1 || go > totalPages) return;
      st.page = go; render();
    });
  }

  // Search
  searchInput.oninput = () => { st.search = searchInput.value; st.page = 1; render(); };
  // Page size
  sizeSel.onchange = () => { st.pageSize = parseInt(sizeSel.value, 10); st.page = 1; render(); };
  // CSV export
  const csvBtn = wrap.querySelector('[data-csv]');
  if (csvBtn) csvBtn.onclick = () => {
    const data = filtered();
    downloadCsv(csvName + '.csv', data, columns);
    toast(`Diekspor ${data.length} baris`, 'success');
  };

  render();
}

/* ============ DATA TABLE wrapper for simple view rendering ============ */
function withTable(containerId, opts) {
  setTimeout(() => {
    const c = document.getElementById(containerId);
    if (c) renderDataTable(c, opts);
  }, 0);
  return `<div id="${containerId}"></div>`;
}

/* ============ AUTH & SIDEBAR ============ */
async function doLogin(e) {
  e.preventDefault();
  const btn = $('#login-btn'), err = $('#login-error');
  err.classList.add('hidden'); btn.disabled = true; btn.textContent = 'Memproses...';
  try {
    await API.login($('#username').value.trim(), $('#password').value);
    await loadMe();
    showApp(); renderSidebar();
    location.hash = '#/overview';
    route();
  } catch (ex) { err.textContent = ex.message; err.classList.remove('hidden'); }
  finally { btn.disabled = false; btn.textContent = 'Masuk'; }
}
async function doLogout() {
  await API.logout();
  state.me = null; state.activeView = null; state.cache = {};
  Object.keys(charts).forEach(destroyChart);
  showLogin();
}
async function loadMe() {
  const res = await API.me();
  state.me = res.data || {};
  $('#user-name').textContent = state.me.username || state.me.user_id || '—';
  $('#user-role').textContent = state.me.role_id || '—';
  $('#user-avatar').textContent = (state.me.username || '?').slice(0, 1).toUpperCase();
}
function showLogin() { $('#login-view').classList.remove('hidden'); $('#app-view').classList.add('hidden'); }
function showApp()   { $('#login-view').classList.add('hidden'); $('#app-view').classList.remove('hidden'); }
function hasPermission(code) {
  if (!code) return true;
  const mods = state.me?.modules || {};
  const info = mods[code] || mods[code.replace('.read','')];
  if (info) return !!info.allowed;
  return (state.me?.permissions || []).includes(code);
}

function renderSidebar() {
  const nav = $('#sidebar-nav'); nav.innerHTML = '';
  SECTIONS.forEach(sec => {
    const items = sec.items.filter(it => !it.permission || hasPermission(it.permission));
    if (!items.length) return;
    const h = document.createElement('div');
    h.className = 'nav-section-title';
    h.textContent = sec.title;
    nav.appendChild(h);
    items.forEach(it => {
      const b = document.createElement('button');
      b.className = 'nav-item';
      b.dataset.key = it.key;
      b.innerHTML = `<span class="icon">${it.icon}</span><span>${esc(it.label)}</span>`;
      b.onclick = () => { location.hash = '#/' + it.key; closeSidebar(); };
      nav.appendChild(b);
    });
  });
}

/* ============ ROUTER ============ */
function route() {
  const raw = location.hash.replace(/^#\/?/, '') || 'overview';
  const [key, query] = raw.split('?');
  const requestedItem = SECTIONS.flatMap(s => s.items).find(x => x.key === key);
  const item = requestedItem || SECTIONS[0].items[0];
  const activeKey = item.key;
  state.activeView = activeKey;

  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.key === activeKey));
  const crumbs = [`<span class="text-slate-400 dark:text-slate-500">Workspace</span>`, `<span class="mx-1">/</span>`, `<span class="text-slate-700 dark:text-slate-300 font-medium">${esc(item.label)}</span>`];
  $('#breadcrumb').innerHTML = crumbs.join('');

  if (requestedItem?.permission && !hasPermission(requestedItem.permission)) {
    $('#content').innerHTML = errorState('Anda tidak memiliki izin untuk membuka modul ini.', () => route());
    return;
  }

  const fn = VIEWS[activeKey] || VIEWS.overview;
  Promise.resolve(fn(query ? new URLSearchParams(query) : null))
    .catch(err => { $('#content').innerHTML = errorState(err.message, () => VIEWS[activeKey]()); });
}

/* ============ VIEW: OVERVIEW ============ */
async function viewOverview() {
  const c = $('#content'); c.innerHTML = skeletonList(6);
  let ov, auditRows = [];
  try {
    const res = await API.overview(); ov = res.data || {};
    if (hasPermission('audit_log.read')) {
      try { const au = await API.auditList(8); auditRows = au.data?.records || []; } catch (e) {}
    }
  } catch (err) { c.innerHTML = errorState(err.message, viewOverview); return; }

  const r = ov.receivable || {};
  const topAgents = (r.per_sheet || []).slice().sort((a, b) => (b.outstanding || 0) - (a.outstanding || 0)).slice(0, 6);

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Overview</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Ringkasan operasional — ${new Date().toLocaleDateString('id-ID', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
      </div>
      <button onclick="(function(){var s=window;/*no-op*/})()" class="hidden"></button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Outstanding',   value: fmtRp(r.outstanding_total), icon: '📈', color: 'rose',    hint: `${r.invoice_count ?? 0} invoice · ${r.sheet_count ?? 0} sheet` })}
      ${kpiCard({ label: 'Invoice Total', value: fmtRp(r.invoice_total),     icon: '🧾', color: 'blue',    hint: 'Nilai bruto' })}
      ${kpiCard({ label: 'Pembayaran',    value: fmtRp(r.payment_total),     icon: '💳', color: 'emerald', hint: 'Terkumpul' })}
      ${kpiCard({ label: 'Sheet',         value: `${r.sheet_count ?? 0} / ${r.sheet_total ?? 0}`, icon: '📊', color: 'violet', hint: r.scoped ? 'Akses scope terbatas' : 'Akses penuh' })}
    </div>
    <div class="grid gap-3 lg:grid-cols-3 mb-4">
      <div class="lg:col-span-2 bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="flex items-center justify-between mb-3">
          <div class="text-sm font-semibold text-slate-900 dark:text-white">Top Outstanding — Per Sheet</div>
          <a href="#/receivable" class="text-[11px] text-brand-600 dark:text-brand-400 hover:underline">Lihat semua →</a>
        </div>
        <div class="h-56"><canvas id="chart-outstanding"></canvas></div>
      </div>
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="flex items-center justify-between mb-3">
          <div class="text-sm font-semibold text-slate-900 dark:text-white">Aktivitas Terbaru</div>
          <a href="#/audit" class="text-[11px] text-brand-600 dark:text-brand-400 hover:underline">Semua →</a>
        </div>
        <div class="space-y-2 max-h-56 overflow-y-auto">
          ${auditRows.length ? auditRows.map(a => `
            <div class="flex items-start gap-2 pb-1.5 border-b border-slate-100 dark:border-slate-800 last:border-0">
              <div class="text-[10px] text-slate-400 dark:text-slate-500 whitespace-nowrap pt-0.5">${esc(String(a.timestamp || '').slice(11, 16))}</div>
              <div class="min-w-0 flex-1">
                <div class="text-xs font-medium text-slate-700 dark:text-slate-300 truncate">${esc(a.action || '—')}</div>
                <div class="text-[10px] text-slate-500 dark:text-slate-400 truncate">${esc(a.entity_type || '')} / ${esc(a.entity_id || '')}</div>
              </div>
            </div>`).join('') : '<div class="text-xs text-slate-400 dark:text-slate-500 text-center py-6">Tidak ada aktivitas.</div>'}
        </div>
      </div>
    </div>
    ${r.scoped ? `<div class="mb-4 text-xs text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 rounded-lg px-3 py-2">
      ⚠️ Akses dibatasi: ${r.sheet_count} dari ${r.sheet_total} sheet B.
    </div>` : ''}
    <div id="ov-table"></div>`;

  if (topAgents.length) {
    makeChart('chart-outstanding', {
      type: 'bar',
      data: {
        labels: topAgents.map(s => s.sheet),
        datasets: [{
          label: 'Outstanding',
          data: topAgents.map(s => s.outstanding),
          backgroundColor: 'rgba(239,68,68,0.8)',
          hoverBackgroundColor: 'rgba(220,38,38,1)',
          borderRadius: 4, maxBarThickness: 36,
        }]
      },
      options: {
        indexAxis: 'y', responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: c => fmtRp(c.parsed.x) } } },
        scales: { x: { beginAtZero: true, ticks: chartTicks(), grid: chartGrid() }, y: { ticks: chartTicks(), grid: { display: false } } }
      }
    });
  }

  withTable('ov-table', {
    title: 'Detail Per Sheet', subtitle: `${(r.per_sheet || []).length} sheet`,
    columns: [
      { key: 'sheet', label: 'Sheet' },
      { key: 'invoice_count', label: 'Invoice', render: v => fmtInt(v) },
      { key: 'invoice_total', label: 'Total', render: v => fmtRp(v) },
      { key: 'payment_total', label: 'Pembayaran', render: v => fmtRp(v) },
      { key: 'outstanding', label: 'Outstanding', render: v => `<span class="font-semibold text-rose-600 dark:text-rose-400">${esc(fmtRp(v))}</span>` },
    ],
    rows: r.per_sheet || [], csvName: 'overview-sheet',
    selectable: false,
  });
}

/* ============ VIEW: INVOICE ============ */
async function viewInvoice() {
  const c = $('#content'); c.innerHTML = skeletonList(6);
  let rows = [], colors = [];
  try { rows = await API.invoiceList();
        try { const cr = await API.invoiceColors(); colors = cr.data?.colors || []; } catch (e) {}
  } catch (err) { c.innerHTML = errorState(err.message, viewInvoice); return; }

  const total = rows.length;
  const eligible = rows.filter(r => r.invoice_eligible).length;
  const totalVal = rows.reduce((s, r) => s + Number(r.total || 0), 0);
  const outVal = rows.reduce((s, r) => s + Number(r.outstanding || 0), 0);
  const sheets = [...new Set(rows.map(r => r.sheet).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Invoice</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Batch invoice per agen dari ledger B</p>
      </div>
      <div class="flex gap-2">
        <button id="inv-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
      </div>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Total Batch',  value: fmtInt(total),    icon: '🧾', color: 'blue',    hint: `${sheets.length} sheet` })}
      ${kpiCard({ label: 'Siap Invoice', value: fmtInt(eligible), icon: '✅', color: 'emerald', hint: `${((eligible / (total || 1)) * 100).toFixed(0)}%` })}
      ${kpiCard({ label: 'Total Nilai',  value: fmtRp(totalVal),  icon: '💰', color: 'violet' })}
      ${kpiCard({ label: 'Outstanding',  value: fmtRp(outVal),    icon: '📈', color: 'rose' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="inv-sheet" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Sheet</option>
        ${sheets.map(s => `<option value="${esc(s)}">${esc(s)}</option>`).join('')}
      </select>
      <select id="inv-eligible" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Status</option>
        <option value="true">Siap Invoice</option>
        <option value="false">Belum Siap</option>
      </select>
      <select id="inv-color" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Warna Default</option>
        ${colors.map(c => `<option value="${esc(c.key)}">${esc(c.label)} · ${esc(c.company)}</option>`).join('')}
      </select>
      <div class="flex-1"></div>
      <span class="text-[11px] text-slate-500 dark:text-slate-400">Klik baris untuk detail</span>
    </div>
    <div id="inv-table"></div>`;

  function renderTable() {
    const sheet = $('#inv-sheet').value;
    const eligible = $('#inv-eligible').value;
    const color = $('#inv-color').value;
    let filtered = rows;
    if (sheet) filtered = filtered.filter(r => r.sheet === sheet);
    if (eligible === 'true') filtered = filtered.filter(r => r.invoice_eligible);
    if (eligible === 'false') filtered = filtered.filter(r => !r.invoice_eligible);

    withTable('inv-table', {
      title: 'Daftar Batch Invoice', subtitle: `${filtered.length} batch · warna: ${color || 'default'}`,
      columns: [
        { key: 'sheet', label: 'Sheet' },
        { key: 'sub_agent', label: 'Sub Agen' },
        { key: 'transaction_count', label: 'Trx', render: v => fmtInt(v) },
        { key: 'invoice_batch_size', label: 'Batch Size', render: v => fmtInt(v) },
        { key: 'total', label: 'Total', render: v => `<span class="tabular-nums">${esc(fmtRp(v))}</span>` },
        { key: 'outstanding', label: 'Outstanding', render: v => `<span class="tabular-nums font-semibold ${Number(v) > 0 ? 'text-rose-600 dark:text-rose-400' : 'text-emerald-600 dark:text-emerald-400'}">${esc(fmtRp(v))}</span>` },
        { key: 'due_date', label: 'Jatuh Tempo', render: v => fmtDate(v) },
        { key: 'invoice_eligible', label: 'Siap', render: v => v ? '<span class="text-emerald-600 dark:text-emerald-400 font-bold">✓</span>' : '<span class="text-slate-300 dark:text-slate-600">—</span>' },
        { key: '_act', label: 'Aksi', render: (_, r) => {
          const batch = Math.max(1, Math.ceil((r.transaction_count || 1) / (r.invoice_batch_size || 1))) || 1;
          const url = API.invoiceXlsxUrl(r.sheet, batch, { color, sub: r.sub_agent });
          return `<a href="${url}" target="_blank" rel="noopener" class="inline-block rounded border border-brand-300 dark:border-brand-800 px-2 py-0.5 text-[10px] font-medium text-brand-700 dark:text-brand-300 hover:bg-brand-50 dark:hover:bg-brand-950">⬇ XLSX</a>`;
        }},
      ],
      rows: filtered, csvName: 'invoice',
      rowClick: (r) => showInvoiceDetail(r, color),
    });
  }

  function showInvoiceDetail(row, color) {
    const batch = Math.max(1, Math.ceil((row.transaction_count || 1) / (row.invoice_batch_size || 1))) || 1;
    API.invoiceDetail(row.sheet, batch, row.sub_agent).then(detail => {
      const xlsxUrl = API.invoiceXlsxUrl(row.sheet, batch, { color, sub: row.sub_agent });
      openDrawer('Detail Invoice — ' + row.sheet + ' / ' + (row.sub_agent || '—'), `
        <div class="space-y-3">
          <div class="grid grid-cols-2 gap-2">
            ${kvPair('Sheet', row.sheet)}
            ${kvPair('Sub Agen', row.sub_agent || '—')}
            ${kvPair('Transaksi', fmtInt(row.transaction_count))}
            ${kvPair('Batch Size', fmtInt(row.invoice_batch_size))}
            ${kvPair('Total', fmtRp(row.total))}
            ${kvPair('Outstanding', fmtRp(row.outstanding))}
            ${kvPair('Jatuh Tempo', fmtDate(row.due_date))}
            ${kvPair('Eligible', row.invoice_eligible ? 'Ya' : 'Tidak')}
          </div>
          <div class="pt-3 border-t border-slate-200 dark:border-slate-800">
            <a href="${xlsxUrl}" target="_blank" rel="noopener" class="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700">⬇ Download XLSX</a>
          </div>
          <div class="pt-3 border-t border-slate-200 dark:border-slate-800">
            <div class="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-1.5">Raw Detail</div>
            <pre class="text-[10px] bg-slate-50 dark:bg-slate-800/60 rounded-lg p-2.5 overflow-auto max-h-64">${esc(JSON.stringify(detail, null, 2))}</pre>
          </div>
        </div>`);
    }).catch(err => toast(err.message, 'error'));
  }

  $('#inv-refresh').onclick = () => viewInvoice();
  ['#inv-sheet', '#inv-eligible', '#inv-color'].forEach(s => $(s).onchange = renderTable);
  renderTable();
}

/* ============ VIEW: PAYMENT ============ */
async function viewPayment() {
  const c = $('#content'); c.innerHTML = skeletonList(5);
  let rows = [], summary = null;
  try {
    rows = await API.paymentList();
    try { summary = await API.paymentSummary(); } catch (e) {}
  } catch (err) { c.innerHTML = errorState(err.message, viewPayment); return; }

  const total = rows.reduce((s, r) => s + Number(r.payment || 0), 0);
  const agentCount = (summary?.per_agent || []).length;
  const sheets = [...new Set(rows.map(r => r.sheet).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Pembayaran</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Pembayaran tercatat di staging_master.pembayaran</p>
      </div>
      <button id="pmt-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Baris',         value: fmtInt(rows.length), icon: '💳', color: 'blue' })}
      ${kpiCard({ label: 'Total',         value: fmtRp(summary?.total_pembayaran ?? total), icon: '💰', color: 'emerald' })}
      ${kpiCard({ label: 'Agen',          value: fmtInt(agentCount), icon: '👥', color: 'violet' })}
      ${kpiCard({ label: 'Sheet',         value: fmtInt(sheets.length), icon: '📊', color: 'slate' })}
    </div>
    <div class="grid gap-3 lg:grid-cols-2 mb-4">
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Pembayaran per Agen</div>
        <div class="h-52"><canvas id="chart-pmt-doughnut"></canvas></div>
      </div>
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Ringkasan Agen</div>
        <div class="overflow-auto max-h-52">
          <table class="min-w-full text-xs">
            <thead class="text-[10px] uppercase tracking-wider text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr><th class="text-left py-1.5">Agen</th><th class="text-right">Baris</th><th class="text-right">Total</th></tr>
            </thead>
            <tbody>${(summary?.per_agent || []).length
              ? summary.per_agent.map(a => `<tr class="border-b border-slate-100 dark:border-slate-800"><td class="py-1">${esc(a.nama_agen)}</td><td class="text-right tabular-nums">${fmtInt(a.row_count)}</td><td class="text-right tabular-nums">${esc(fmtRp(a.total_pembayaran))}</td></tr>`).join('')
              : '<tr><td colspan="3" class="py-6 text-center text-slate-400">Tidak ada data.</td></tr>'}
            </tbody>
          </table>
        </div>
      </div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="pmt-sheet" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Sheet</option>
        ${sheets.map(s => `<option value="${esc(s)}">${esc(s)}</option>`).join('')}
      </select>
    </div>
    <div id="pmt-table"></div>`;

  if ((summary?.per_agent || []).length) {
    makeChart('chart-pmt-doughnut', {
      type: 'doughnut',
      data: {
        labels: summary.per_agent.map(a => a.nama_agen),
        datasets: [{ data: summary.per_agent.map(a => a.total_pembayaran),
          backgroundColor: PALETTE, borderWidth: 0 }]
      },
      options: { responsive: true, maintainAspectRatio: false, cutout: '60%',
        plugins: { legend: { position: 'right', labels: { color: isDark() ? '#94a3b8' : '#64748b', boxWidth: 10, font: { size: 10 } } },
          tooltip: { callbacks: { label: c => c.label + ': ' + fmtRp(c.parsed) } } } }
    });
  }

  function renderTable() {
    const sheet = $('#pmt-sheet').value;
    const filtered = sheet ? rows.filter(r => r.sheet === sheet) : rows;
    withTable('pmt-table', {
      title: 'Daftar Pembayaran', subtitle: `${filtered.length} transaksi`,
      columns: [
        { key: 'tanggal', label: 'Tanggal', render: v => fmtDate(v) },
        { key: 'sheet', label: 'Sheet' },
        { key: 'nama_customer', label: 'Customer' },
        { key: 'payment', label: 'Pembayaran', render: v => `<span class="tabular-nums font-semibold text-emerald-600 dark:text-emerald-400">${esc(fmtRp(v))}</span>` },
        { key: 'pembayaran_text', label: 'Raw', render: v => `<span class="text-slate-400">${esc(v || '—')}</span>` },
      ],
      rows: filtered, csvName: 'payment',
    });
  }
  $('#pmt-refresh').onclick = () => viewPayment();
  $('#pmt-sheet').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: COMMISSION ============ */
async function viewCommission() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let rows = [];
  try { rows = await API.commissionList(); }
  catch (err) { c.innerHTML = errorState(err.message, viewCommission); return; }

  const nominal = rows.reduce((s, r) => s + Number(r.nominal || 0), 0);
  const paid    = rows.reduce((s, r) => s + Number(r.paid || 0), 0);
  const balance = rows.reduce((s, r) => s + Number(r.balance || 0), 0);
  const sheets = [...new Set(rows.map(r => r.sheet).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Komisi</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Komisi per sub agen dari ledger B</p>
      </div>
      <button id="com-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Baris',           value: fmtInt(rows.length), icon: '💰', color: 'blue' })}
      ${kpiCard({ label: 'Nominal',         value: fmtRp(nominal),     icon: '💵', color: 'violet' })}
      ${kpiCard({ label: 'Sudah Cair',      value: fmtRp(paid),        icon: '✅', color: 'emerald' })}
      ${kpiCard({ label: 'Saldo Komisi',    value: fmtRp(balance),     icon: '📊', color: 'amber' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="com-sheet" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Sheet</option>
        ${sheets.map(s => `<option value="${esc(s)}">${esc(s)}</option>`).join('')}
      </select>
    </div>
    <div id="com-table"></div>`;

  function renderTable() {
    const sheet = $('#com-sheet').value;
    const filtered = sheet ? rows.filter(r => r.sheet === sheet) : rows;
    withTable('com-table', {
      title: 'Daftar Komisi', subtitle: `${filtered.length} baris`,
      columns: [
        { key: 'sheet', label: 'Sheet' },
        { key: 'sub_agent', label: 'Sub Agen' },
        { key: 'record_id', label: 'Record', render: v => `<span class="font-mono text-[11px]">${esc(v)}</span>` },
        { key: 'rate', label: 'Rate', render: v => `<span class="tabular-nums">${esc(fmtRp(v))}</span>` },
        { key: 'nominal', label: 'Nominal', render: v => `<span class="tabular-nums">${esc(fmtRp(v))}</span>` },
        { key: 'paid', label: 'Cair', render: v => `<span class="tabular-nums text-emerald-600 dark:text-emerald-400">${esc(fmtRp(v))}</span>` },
        { key: 'balance', label: 'Saldo', render: v => `<span class="tabular-nums font-semibold ${Number(v) > 0 ? 'text-amber-600 dark:text-amber-400' : 'text-emerald-600 dark:text-emerald-400'}">${esc(fmtRp(v))}</span>` },
      ],
      rows: filtered, csvName: 'commission',
    });
  }
  $('#com-refresh').onclick = () => viewCommission();
  $('#com-sheet').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: RECEIVABLE ============ */
async function viewReceivable() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let data = null;
  try { const r = await API.receivableOverview(); data = r.data || {}; }
  catch (err) { c.innerHTML = errorState(err.message, viewReceivable); return; }

  const scope = data.scope || {};
  const perSheet = data.per_sheet || [];

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Piutang</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Ringkasan piutang per sheet agen</p>
      </div>
      <button id="rcv-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Outstanding',   value: fmtRp(data.outstanding_total), icon: '📈', color: 'rose' })}
      ${kpiCard({ label: 'Invoice Total', value: fmtRp(data.invoice_total),     icon: '🧾', color: 'blue' })}
      ${kpiCard({ label: 'Pembayaran',    value: fmtRp(data.payment_total),     icon: '💳', color: 'emerald' })}
      ${kpiCard({ label: 'Sheet',         value: `${scope.sheet_count ?? 0} / ${scope.sheet_total ?? 0}`, icon: '📊', color: 'violet', hint: scope.scoped ? 'Scope terbatas' : 'Akses penuh' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 mb-4">
      <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Distribusi Per Sheet</div>
      <div class="h-64"><canvas id="chart-rcv"></canvas></div>
    </div>
    <div id="rcv-table"></div>`;

  if (perSheet.length) {
    makeChart('chart-rcv', {
      type: 'bar',
      data: {
        labels: perSheet.map(s => s.sheet),
        datasets: [
          { label: 'Invoice',    data: perSheet.map(s => s.invoice_total),  backgroundColor: 'rgba(59,130,246,0.8)', borderRadius: 3, maxBarThickness: 28 },
          { label: 'Pembayaran', data: perSheet.map(s => s.payment_total), backgroundColor: 'rgba(16,185,129,0.8)', borderRadius: 3, maxBarThickness: 28 },
          { label: 'Outstanding',data: perSheet.map(s => s.outstanding),   backgroundColor: 'rgba(239,68,68,0.9)',  borderRadius: 3, maxBarThickness: 28 },
        ]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: isDark() ? '#94a3b8' : '#64748b', boxWidth: 12, font: { size: 11 } } },
          tooltip: { callbacks: { label: c => c.dataset.label + ': ' + fmtRp(c.parsed.y) } } },
        scales: { y: { beginAtZero: true, ticks: chartTicks(), grid: chartGrid() },
                  x: { ticks: chartTicks(), grid: { display: false } } }
      }
    });
  }

  withTable('rcv-table', {
    title: 'Ringkasan Per Sheet', subtitle: `${perSheet.length} sheet`,
    columns: [
      { key: 'sheet', label: 'Sheet' },
      { key: 'invoice_count', label: 'Invoice', render: v => fmtInt(v) },
      { key: 'invoice_total', label: 'Total', render: v => `<span class="tabular-nums">${esc(fmtRp(v))}</span>` },
      { key: 'payment_total', label: 'Pembayaran', render: v => `<span class="tabular-nums text-emerald-600 dark:text-emerald-400">${esc(fmtRp(v))}</span>` },
      { key: 'outstanding',   label: 'Outstanding', render: v => `<span class="tabular-nums font-semibold text-rose-600 dark:text-rose-400">${esc(fmtRp(v))}</span>` },
    ],
    rows: perSheet, csvName: 'receivable', selectable: false,
  });
  $('#rcv-refresh').onclick = () => viewReceivable();
}

/* ============ VIEW: PENJUALAN ============ */
async function viewPenjualan() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let rows = [];
  try { rows = await API.penjualanList(); }
  catch (err) { c.innerHTML = errorState(err.message, viewPenjualan); return; }

  const total = rows.reduce((s, r) => s + Number(r.jumlah || 0), 0);
  const komisi = rows.reduce((s, r) => s + Number(r.komisi_nominal || 0), 0);
  const agents = [...new Set(rows.map(r => r.nama_agen).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Penjualan</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Transaksi penjualan dari v_ledger_b</p>
      </div>
      <button id="pj-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Baris',        value: fmtInt(rows.length), icon: '🛒', color: 'blue' })}
      ${kpiCard({ label: 'Total Nilai',  value: fmtRp(total),        icon: '💰', color: 'violet' })}
      ${kpiCard({ label: 'Total Komisi', value: fmtRp(komisi),       icon: '💵', color: 'emerald' })}
      ${kpiCard({ label: 'Agen',         value: fmtInt(agents.length), icon: '👥', color: 'slate' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="pj-agent" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Agen</option>
        ${agents.map(a => `<option value="${esc(a)}">${esc(a)}</option>`).join('')}
      </select>
    </div>
    <div id="pj-table"></div>`;

  function renderTable() {
    const agent = $('#pj-agent').value;
    const filtered = agent ? rows.filter(r => r.nama_agen === agent) : rows;
    withTable('pj-table', {
      title: 'Daftar Penjualan', subtitle: `${filtered.length} baris`,
      columns: [
        { key: 'tanggal', label: 'Tanggal', render: v => fmtDate(v) },
        { key: 'nama_agen', label: 'Agen' },
        { key: 'nama_customer', label: 'Customer' },
        { key: 'kristal', label: 'Kristal', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
        { key: 'serut', label: 'Serut', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
        { key: 'harga', label: 'Harga', render: v => `<span class="tabular-nums">${esc(fmtRp(v))}</span>` },
        { key: 'jumlah', label: 'Jumlah', render: v => `<span class="tabular-nums font-semibold">${esc(fmtRp(v))}</span>` },
        { key: 'pembayaran', label: 'Bayar', render: v => `<span class="tabular-nums text-emerald-600 dark:text-emerald-400">${esc(fmtRp(v))}</span>` },
        { key: 'piutang_berjalan', label: 'Piutang', render: v => `<span class="tabular-nums ${Number(v) > 0 ? 'text-rose-600 dark:text-rose-400' : ''}">${esc(fmtRp(v))}</span>` },
      ],
      rows: filtered, csvName: 'penjualan',
    });
  }
  $('#pj-refresh').onclick = () => viewPenjualan();
  $('#pj-agent').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: REJECT ============ */
async function viewReject() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let rows = [];
  try { rows = await API.rejectList(); }
  catch (err) { c.innerHTML = errorState(err.message, viewReject); return; }

  const total = rows.reduce((s, r) => s + Number(r.jumlah || 0), 0);
  const products = [...new Set(rows.map(r => r.nama_produk).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Reject</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Riject dari operasional.riject</p>
      </div>
      <button id="rj-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-3 mb-4">
      ${kpiCard({ label: 'Baris',        value: fmtInt(rows.length), icon: '❌', color: 'rose' })}
      ${kpiCard({ label: 'Total Jumlah', value: fmtInt(total),       icon: '📦', color: 'amber' })}
      ${kpiCard({ label: 'Produk',       value: fmtInt(products.length), icon: '🏷️', color: 'slate' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="rj-product" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Produk</option>
        ${products.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join('')}
      </select>
    </div>
    <div id="rj-table"></div>`;

  function renderTable() {
    const prod = $('#rj-product').value;
    const filtered = prod ? rows.filter(r => r.nama_produk === prod) : rows;
    withTable('rj-table', {
      title: 'Daftar Reject', subtitle: `${filtered.length} baris`,
      columns: [
        { key: 'tanggal', label: 'Tanggal', render: v => fmtDate(v) },
        { key: 'shift', label: 'Shift' },
        { key: 'mobil', label: 'Mobil' },
        { key: 'supir_kenek', label: 'Supir' },
        { key: 'nama_produk', label: 'Produk' },
        { key: 'jumlah', label: 'Jumlah', render: v => `<span class="tabular-nums font-semibold">${fmtInt(v)}</span>` },
        { key: 'keterangan', label: 'Ket' },
      ],
      rows: filtered, csvName: 'reject',
    });
  }
  $('#rj-refresh').onclick = () => viewReject();
  $('#rj-product').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: PRODUCTION / DELIVERY ============ */
function renderDateShiftView(kind) {
  const cfg = kind === 'production'
    ? { icon: '🏭', title: 'Produksi', subtitle: 'Rekonsiliasi stok per shift', fetcher: API.production.bind(API) }
    : { icon: '🚚', title: 'Pengiriman', subtitle: 'Pengambilan & pengiriman per shift', fetcher: API.delivery.bind(API) };
  const today = new Date().toISOString().slice(0, 10);
  const c = $('#content');
  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">${cfg.icon} ${cfg.title}</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">${esc(cfg.subtitle)}</p>
      </div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <input id="ds-date" type="date" value="${today}" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
      <select id="ds-shift" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="S1">Shift 1</option><option value="S2">Shift 2</option><option value="S3">Shift 3</option>
      </select>
      <button id="ds-run" class="rounded-lg bg-brand-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-brand-700">Tampilkan</button>
      <div class="flex-1"></div>
      <span class="text-[11px] text-slate-500 dark:text-slate-400">Sheet: &lt;DD&gt; S&lt;n&gt; di Spreadsheet C</span>
    </div>
    <div id="ds-result"></div>`;

  async function run() {
    const target = $('#ds-result');
    target.innerHTML = skeletonList(5);
    try {
      const data = await cfg.fetcher($('#ds-date').value, $('#ds-shift').value);
      // Production: data.products[] | Delivery: data.rows[]
      if (kind === 'production' && Array.isArray(data?.products)) {
        const rows = data.products.map(p => ({
          keterangan: p.keterangan, stok_awal: p.stok_awal,
          mesin: Object.entries(p.mesin || {}).map(([k, v]) => `${k}=${v}`).join(' '),
          total_produksi: p.total_produksi, pengambilan_mobil: p.pengambilan_mobil,
          stok_akhir: Object.entries(p.stok_akhir || {}).map(([k, v]) => `${v} ${k}`).join(', '),
        }));
        withTable('ds-result', {
          title: `${cfg.icon} ${cfg.title} — ${$('#ds-date').value} / ${$('#ds-shift').value}`,
          subtitle: `${rows.length} produk`,
          columns: [
            { key: 'keterangan', label: 'Produk' },
            { key: 'stok_awal', label: 'Stok Awal', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
            { key: 'mesin', label: 'Mesin', render: v => `<span class="font-mono text-[10px]">${esc(v || '—')}</span>` },
            { key: 'total_produksi', label: 'Total', render: v => `<span class="tabular-nums font-semibold">${fmtInt(v)}</span>` },
            { key: 'pengambilan_mobil', label: 'Keluar', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
            { key: 'stok_akhir', label: 'Stok Akhir', render: v => `<span class="tabular-nums">${esc(v || '—')}</span>` },
          ],
          rows, selectable: false, csvName: 'production',
        });
      } else if (kind === 'delivery' && Array.isArray(data?.rows)) {
        const rows = data.rows.map(r => {
          const row = { mobil: r.mobil, supir: r.supir };
          (data.products || []).forEach(p => row[p] = r.quantities?.[p] ?? 0);
          row._total = Object.values(r.quantities || {}).reduce((s, v) => s + Number(v || 0), 0);
          return row;
        });
        const cols = [
          { key: 'mobil', label: 'Mobil' },
          { key: 'supir', label: 'Supir' },
          ...(data.products || []).map(p => ({ key: p, label: p, render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` })),
          { key: '_total', label: 'Total', render: v => `<span class="tabular-nums font-semibold">${fmtInt(v)}</span>` },
        ];
        withTable('ds-result', {
          title: `${cfg.icon} ${cfg.title} — ${$('#ds-date').value} / ${$('#ds-shift').value}`,
          subtitle: `${rows.length} pickup`, columns: cols,
          rows, selectable: false, csvName: 'delivery',
        });
      } else {
        target.innerHTML = `<div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
          <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Respons Mentah</div>
          <pre class="text-xs bg-slate-50 dark:bg-slate-800 rounded p-2.5 overflow-auto max-h-96">${esc(JSON.stringify(data, null, 2))}</pre>
        </div>`;
      }
    } catch (err) { target.innerHTML = errorState(err.message, run); }
  }
  $('#ds-run').onclick = run;
  run();
}
function viewProduction() { renderDateShiftView('production'); }
function viewDelivery()   { renderDateShiftView('delivery'); }

/* ============ VIEW: USERS ============ */
async function viewUsers() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let rows = [];
  try { rows = await API.usersList(); }
  catch (err) { c.innerHTML = errorState(err.message, viewUsers); return; }

  const active = rows.filter(r => ['AKTIF','ACTIVE'].includes(String(r.status||'').toUpperCase())).length;
  const roles = [...new Set(rows.map(r => r.role_id).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Users</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Daftar pengguna (tanpa password)</p>
      </div>
      <button id="usr-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Total',  value: fmtInt(rows.length), icon: '👤', color: 'blue' })}
      ${kpiCard({ label: 'Aktif',  value: fmtInt(active),      icon: '✅', color: 'emerald' })}
      ${kpiCard({ label: 'Role',   value: fmtInt(roles.length),icon: '🛡️', color: 'violet' })}
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="usr-role" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Role</option>
        ${roles.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('')}
      </select>
      <select id="usr-status" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Status</option>
        <option value="AKTIF">Aktif</option>
        <option value="NONAKTIF">Nonaktif</option>
        <option value="PENDING">Pending</option>
      </select>
    </div>
    <div id="usr-table"></div>`;

  function renderTable() {
    const role = $('#usr-role').value, status = $('#usr-status').value;
    let filtered = rows;
    if (role) filtered = filtered.filter(r => r.role_id === role);
    if (status) filtered = filtered.filter(r => String(r.status || '').toUpperCase() === status);
    withTable('usr-table', {
      title: 'Daftar User', subtitle: `${filtered.length} user`,
      columns: [
        { key: 'user_id', label: 'User ID', render: v => `<span class="font-mono text-[11px]">${esc(v)}</span>` },
        { key: 'username', label: 'Username' },
        { key: 'nama', label: 'Nama' },
        { key: 'jabatan', label: 'Jabatan' },
        { key: 'nomor_whatsapp', label: 'WhatsApp', render: v => `<span class="tabular-nums">${esc(v || '—')}</span>` },
        { key: 'role_id', label: 'Role' },
        { key: 'status', label: 'Status', render: v => badge(v) },
      ],
      rows: filtered, csvName: 'users',
      rowClick: (r) => openDrawer('User — ' + (r.nama || r.username || r.user_id), `
        <div class="space-y-2">
          ${Object.entries(r).map(([k, v]) => kvPair(k, fmtVal(v))).join('')}
        </div>`),
    });
  }
  $('#usr-refresh').onclick = () => viewUsers();
  $('#usr-role').onchange = renderTable;
  $('#usr-status').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: AUDIT ============ */
async function viewAudit() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let rows = [];
  try { const r = await API.auditList(200); rows = r.data?.records || []; }
  catch (err) { c.innerHTML = errorState(err.message, viewAudit); return; }

  const actions = [...new Set(rows.map(r => r.action).filter(Boolean))].sort();

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Audit Log</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Riwayat aktivitas sistem (${rows.length} entri terbaru)</p>
      </div>
      <button id="au-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-3 mb-4 flex flex-wrap items-center gap-2">
      <select id="au-action" class="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5 text-xs">
        <option value="">Semua Aksi</option>
        ${actions.map(a => `<option value="${esc(a)}">${esc(a)}</option>`).join('')}
      </select>
    </div>
    <div id="au-table"></div>`;

  function renderTable() {
    const action = $('#au-action').value;
    const filtered = action ? rows.filter(r => r.action === action) : rows;
    withTable('au-table', {
      title: 'Audit Log', subtitle: `${filtered.length} entri`,
      columns: [
        { key: 'timestamp', label: 'Waktu', render: v => `<span class="tabular-nums text-[11px]">${esc(String(v || '').slice(0, 19).replace('T', ' '))}</span>` },
        { key: 'user_id', label: 'User' },
        { key: 'action', label: 'Aksi', render: v => badge(v) },
        { key: 'entity_type', label: 'Entity' },
        { key: 'entity_id', label: 'Entity ID' },
        { key: 'request_id', label: 'Request', render: v => `<span class="font-mono text-[10px] text-slate-500">${esc(v || '—')}</span>` },
      ],
      rows: filtered, csvName: 'audit',
      rowClick: (r) => openDrawer('Audit Detail', `
        <div class="space-y-2">
          ${Object.entries(r).map(([k, v]) => kvPair(k, String(v ?? '').slice(0, 400) || '—')).join('')}
        </div>`),
    });
  }
  $('#au-refresh').onclick = () => viewAudit();
  $('#au-action').onchange = renderTable;
  renderTable();
}

/* ============ VIEW: NLU ============ */
async function viewNlu() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let m = null, h = null;
  try { const r = await API.nluMetrics(); m = r.data || {}; } catch (e) {}
  try { const r = await API.nluHealth();  h = r.data || {}; } catch (e) {}
  if (!m) { c.innerHTML = errorState('NLU metrics tidak tersedia.', viewNlu); return; }

  const by = m.by_layer || {};
  const layers = Object.keys(by);

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">NLU Pipeline</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">L1–L4 observability (${esc(h?.l4_provider || 'claude')})</p>
      </div>
      <button id="nlu-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'Total',           value: fmtInt(m.total), icon: '🤖', color: 'blue' })}
      ${kpiCard({ label: 'Resolved',        value: fmtInt(m.resolved), icon: '✅', color: 'emerald' })}
      ${kpiCard({ label: 'Resolution Rate', value: ((m.resolution_rate||0)*100).toFixed(1)+'%', icon: '📈', color: 'violet' })}
      ${kpiCard({ label: 'Unknown',         value: fmtInt(m.unknown), icon: '❓', color: 'amber' })}
    </div>
    <div class="grid gap-3 lg:grid-cols-2 mb-4">
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Distribusi Layer</div>
        <div class="h-56"><canvas id="chart-nlu-layer"></canvas></div>
      </div>
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Claude &amp; Latency</div>
        <div class="space-y-2 text-xs">
          <div class="flex justify-between"><span class="text-slate-500">Calls</span><b>${fmtInt(m.claude?.calls)}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Cache hit ratio</span><b>${((m.claude?.cache_hit_ratio||0)*100).toFixed(1)}%</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Latency avg (ms)</span><b>${fmtInt(m.claude?.latency_ms?.p50)}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Latency p95 (ms)</span><b>${fmtInt(m.claude?.latency_ms?.p95)}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Configured</span>${badge(h?.claude_configured ? 'AKTIF' : 'NONAKTIF')}</div>
        </div>
      </div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 mb-4">
      <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Unknown Phrases (Top 20)</div>
      <div id="nlu-unknown-table"></div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
      <div class="text-sm font-semibold text-slate-900 dark:text-white mb-3">Intent (Top 20)</div>
      <div id="nlu-intent-table"></div>
    </div>`;

  if (layers.length) {
    makeChart('chart-nlu-layer', {
      type: 'doughnut',
      data: { labels: layers, datasets: [{ data: layers.map(k => by[k]), backgroundColor: PALETTE, borderWidth: 0 }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: '60%',
        plugins: { legend: { position: 'right', labels: { color: isDark() ? '#94a3b8' : '#64748b', boxWidth: 10, font: { size: 10 } } } } }
    });
  }

  withTable('nlu-unknown-table', {
    title: '', subtitle: '', selectable: false, searchable: true,
    columns: [
      { key: 'phrase', label: 'Phrase' },
      { key: 'count', label: 'Count', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
    ], rows: m.unknown_top_phrases || [], empty: 'Tidak ada frasa unknown.',
  });
  withTable('nlu-intent-table', {
    title: '', subtitle: '', selectable: false, searchable: true,
    columns: [
      { key: 'intent', label: 'Intent' },
      { key: 'count', label: 'Count', render: v => `<span class="tabular-nums">${fmtInt(v)}</span>` },
    ], rows: m.intent_top || [], empty: 'Belum ada intent terdeteksi.',
  });

  $('#nlu-refresh').onclick = () => viewNlu();
}

/* ============ VIEW: HEALTH ============ */
async function viewHealth() {
  const c = $('#content'); c.innerHTML = skeletonList(4);
  let root = null, redis = null, wa = null;
  try { root = await API.rootHealth(); } catch (e) { root = { error: e.message }; }
  try { redis = await API.redisHealth(); } catch (e) { redis = { error: e.message }; }
  try { wa = await API.whatsappMetrics(); } catch (e) { wa = { error: e.message }; }
  const waData = wa?.data || {};
  const st = (x) => String(x?.status || 'unknown').toLowerCase();
  const okSt = (x) => ['healthy','ok','disabled'].includes(st(x));

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">Health</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Status API, Redis, dan WhatsApp webhook</p>
      </div>
      <button id="hl-refresh" class="rounded-lg border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800">🔄 Refresh</button>
    </div>
    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      ${kpiCard({ label: 'API',              value: st(root).toUpperCase(), icon: '🖥️', color: okSt(root) ? 'emerald' : 'rose' })}
      ${kpiCard({ label: 'Redis',            value: st(redis).toUpperCase(), icon: '⚡', color: okSt(redis) ? 'emerald' : 'amber' })}
      ${kpiCard({ label: 'Webhook Accepted', value: fmtInt(waData.total_accepted), icon: '📨', color: 'blue' })}
      ${kpiCard({ label: 'Errors',           value: fmtInt(waData.total_errors),   icon: '⚠️', color: 'rose' })}
    </div>
    <div class="grid gap-3 lg:grid-cols-2">
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Redis</div>
        <pre class="text-[10px] bg-slate-50 dark:bg-slate-800 rounded p-2.5 overflow-auto">${esc(JSON.stringify(redis, null, 2))}</pre>
      </div>
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">WhatsApp Webhook</div>
        <pre class="text-[10px] bg-slate-50 dark:bg-slate-800 rounded p-2.5 overflow-auto max-h-96">${esc(JSON.stringify(waData, null, 2))}</pre>
      </div>
    </div>`;
  $('#hl-refresh').onclick = () => viewHealth();
}

/* ============ VIEW: SYSTEM ============ */
async function viewSystem() {
  const c = $('#content'); c.innerHTML = skeletonList(3);
  let arch = null;
  try { arch = await API.architecture(); } catch (e) { arch = { error: e.message }; }
  const me = state.me || {};
  const perms = me.permissions || [];
  const scope = me.scope || {};
  const mods = me.modules || {};

  c.innerHTML = `
    <div class="flex items-center justify-between mb-4">
      <div>
        <h1 class="text-lg font-bold text-slate-900 dark:text-white">System</h1>
        <p class="text-xs text-slate-500 dark:text-slate-400 mt-0.5">Arsitektur &amp; session</p>
      </div>
    </div>
    <div class="grid gap-3 lg:grid-cols-2 mb-4">
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Arsitektur</div>
        <pre class="text-[10px] bg-slate-50 dark:bg-slate-800 rounded p-2.5 overflow-auto">${esc(JSON.stringify(arch, null, 2))}</pre>
      </div>
      <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
        <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Session</div>
        <div class="space-y-1.5 text-xs">
          <div class="flex justify-between"><span class="text-slate-500">User ID</span><b>${esc(me.user_id || '—')}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Username</span><b>${esc(me.username || '—')}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Role</span><b>${esc(me.role_id || '—')}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Scope B</span><b>${scope.b_scoped ? (scope.b_sheets || []).length + ' sheet' : 'full'}</b></div>
          <div class="flex justify-between"><span class="text-slate-500">Scope C</span><b>${scope.c_scoped ? (scope.c_sheets || []).length + ' sheet' : 'full'}</b></div>
        </div>
      </div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 mb-4">
      <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Modules</div>
      <div class="grid gap-1.5 grid-cols-2 md:grid-cols-3 text-xs">
        ${Object.entries(mods).map(([k, v]) => `
          <div class="flex items-center gap-1.5">
            <span class="${v.allowed ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-400'}">${v.allowed ? '✓' : '—'}</span>
            <span class="font-medium">${esc(k)}</span>
            <span class="text-slate-400 text-[10px] truncate">${esc(v.permission || '')}</span>
          </div>`).join('')}
      </div>
    </div>
    <div class="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4">
      <div class="text-sm font-semibold text-slate-900 dark:text-white mb-2">Permissions (${perms.length})</div>
      <div class="flex flex-wrap gap-1">
        ${perms.map(p => `<span class="inline-flex px-1.5 py-0.5 rounded bg-brand-50 dark:bg-brand-950 text-brand-700 dark:text-brand-300 text-[10px] font-medium">${esc(p)}</span>`).join('') || '<span class="text-slate-400 text-xs">—</span>'}
      </div>
    </div>`;
}

/* ============ HELPERS ============ */
function kvPair(k, v) {
  return `<div class="rounded border border-slate-200 dark:border-slate-800 px-2.5 py-1.5">
    <div class="text-[10px] uppercase tracking-wide text-slate-500 dark:text-slate-400">${esc(k)}</div>
    <div class="text-xs font-medium text-slate-800 dark:text-slate-200 truncate">${v}</div>
  </div>`;
}

/* ============ VIEW MAP ============ */
const VIEWS = {
  overview: viewOverview, invoice: viewInvoice, payment: viewPayment,
  commission: viewCommission, receivable: viewReceivable,
  penjualan: viewPenjualan, reject: viewReject,
  production: viewProduction, delivery: viewDelivery,
  users: viewUsers, audit: viewAudit, nlu: viewNlu,
  health: viewHealth, system: viewSystem,
};

/* ============ LIVE CLOCK ============ */
function startClock() {
  const el = $('#live-clock');
  if (!el) return;
  const upd = () => {
    const d = new Date();
    el.textContent = d.toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' });
  };
  upd(); setInterval(upd, 30000);
}

/* ============ BOOT ============ */
document.addEventListener('DOMContentLoaded', async () => {
  applyTheme(localStorage.getItem('sistadim_theme') || 'light');
  startClock();

  $('#login-form').addEventListener('submit', doLogin);
  $('#logout-btn').addEventListener('click', doLogout);
  $('#refresh-btn').addEventListener('click', () => { if (state.activeView) VIEWS[state.activeView](); });
  $('#theme-toggle').addEventListener('click', () => applyTheme(isDark() ? 'light' : 'dark'));
  $('#sidebar-toggle').addEventListener('click', () => {
    const open = $('#sidebar').classList.toggle('mobile-open');
    $('#sidebar-overlay').classList.toggle('hidden', !open);
    $('#sidebar-toggle').setAttribute('aria-expanded', String(open));
  });
  $('#sidebar-overlay').addEventListener('click', closeSidebar);
  $('#drawer-close').addEventListener('click', closeDrawer);
  $('#drawer-overlay').addEventListener('click', closeDrawer);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeDrawer();
      closeSidebar();
    }
  });
  window.addEventListener('hashchange', route);

  const s = API.loadSession();
  if (!s?.access_token && !s?.session_id) { showLogin(); return; }
  try {
    await loadMe();
    showApp(); renderSidebar();
    route();
  } catch (err) {
    API.clearSession(); showLogin();
    const e = $('#login-error');
    e.textContent = 'Session tidak valid. Silakan login ulang.';
    e.classList.remove('hidden');
  }
});

})();