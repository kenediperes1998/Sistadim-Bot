#!/usr/bin/env python3
"""Bypass verification role_report.py vs 12_laporan_role.txt.

- Stub src.ui (SEPARATOR_LIGHT, format_date) → tidak butuh sys.path.
- Load role_report.py langsung via importlib.
- Verifikasi output EXACT match dengan spec (bukan cuma substring).
"""
import importlib.util
import sys
import types
from pathlib import Path

# ---------- 1. Stub src.ui ----------
src_mod = types.ModuleType('src')
ui_mod = types.ModuleType('src.ui')
ui_mod.SEPARATOR_LIGHT = '──────────'
ui_mod.format_date = lambda d: str(d) if d else '-'
ui_mod.format_idr = lambda v: f'Rp{v}'
sys.modules['src'] = src_mod
sys.modules['src.ui'] = ui_mod
src_mod.ui = ui_mod

# ---------- 2. Temukan role_report.py (walk-up dari cwd) ----------
candidates = [
    Path('src/reports/role_report.py'),
    *[p / 'src/reports/role_report.py' for p in Path.cwd().parents],
]
target = next((p for p in candidates if p.exists()), None)
if target is None:
    print('[FAIL] role_report.py tidak ditemukan. Jalankan dari ~/Documents/Sistadim-ERP.')
    sys.exit(1)
print(f'[INFO] load: {target.resolve()}')

# ---------- 3. Load modul ----------
spec = importlib.util.spec_from_file_location('role_report', target)
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)

# ---------- 4. Cek helper ----------
PASS = FAIL = 0
def check(name, actual, expected):
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        print(f'[PASS] {name}')
    else:
        FAIL += 1
        print(f'[FAIL] {name}')
        exp_lines, act_lines = expected.split('\n'), actual.split('\n')
        for i in range(max(len(exp_lines), len(act_lines))):
            e = exp_lines[i] if i < len(exp_lines) else '«MISSING»'
            a = act_lines[i] if i < len(act_lines) else '«MISSING»'
            mark = '✓' if e == a else '✗'
            if e != a:
                print(f'   {mark} exp |{e}|')
                print(f'   {mark} got |{a}|')

# ============================================================
# 7.1 LIST
# ============================================================
check('7.1 list', rr.list_roles({'total': 2, 'items': [
    {'role_code': 'ROLE001', 'role_name': 'OWNER', 'full_access': True},
    {'role_code': 'ROLE002', 'role_name': 'ADMIN CCTV', 'full_access': False},
]})['message'],
'🔐 *LAPORAN ROLE*\n📊 Total: 2 role aktif\n\n'
'• ROLE001 · OWNER\n  Full access: ya\n'
'• ROLE002 · ADMIN CCTV\n  Full access: tidak\n──────────')

# ============================================================
# 7.3 KOSONG (persis, tanpa judul)
# ============================================================
check('7.3 kosong', rr.list_roles({'total': 0, 'items': []})['message'],
      '📭 Tidak ada role aktif.')

# ============================================================
# 7.4 DETAIL
# ============================================================
check('7.4 detail', rr.detail({
    'role_code': 'ROLE001', 'role_name': 'OWNER', 'status': 'AKTIF',
    'full_access': True, 'user_count': 1,
    'description': 'Pemilik sistem, akses penuh seluruh module.',
})['message'],
'📋 *DETAIL ROLE*\n'
'👤 Nama          : OWNER\n'
'🆔 Kode          : ROLE001\n'
'📊 Status        : AKTIF\n'
'🔑 Full Access   : ya\n'
'📋 Permission    : SEMUA (full access)\n'
'👥 Jumlah User   : 1\n'
'✏️ Deskripsi     : Pemilik sistem, akses penuh seluruh module.\n'
'──────────')

# ============================================================
# R1 SUMMARY (padding dinamis, angka jadi sejajar)
# ============================================================
check('R1 summary', rr.summary({
    'snapshot': '16-10-2026', 'total_role': 11, 'role_aktif': 10,
    'role_nonaktif': 1, 'full_access': 2, 'total_user': 27, 'top_roles': [],
})['message'],
'🔐 *RINGKASAN ROLE*\n📅 Snapshot: 16-10-2026\n──────────\n'
'👤 Total Role       : 11\n'
'✅ Role Aktif       : 10\n'
'⛔ Role Nonaktif    :  1\n'
'──────────\n'
'🔑 Full Access      :  2 role\n'
'👥 Total User       : 27 user\n'
'──────────\n'
'📊 Top 3 Role dengan User Terbanyak:\n──────────')

# ============================================================
# R3 TOP PERMISSION (full_access_roles dinamis)
# ============================================================
check('R3 top_permission', rr.top_permission({
    'snapshot': '16-10-2026',
    'items': [{'role_code': 'ROLE003', 'role_name': 'ADMIN Finance',
               'permission_count': 22}],
    'full_access_roles': ['ROLE001', 'ROLE005'],
})['message'],
'🔐 *TOP ROLE DENGAN PERMISSION TERBANYAK*\n'
'📅 Snapshot: 16-10-2026\n──────────\n'
'1. *ROLE003 · ADMIN Finance* · 22 permission\n──────────\n'
'ℹ️ ROLE001 dan ROLE005 punya Full Access (semua permission).\n──────────')

# ============================================================
# R4 DETAIL + PERMISSIONS  ← bug 1 spasi (harus GAGAL sebelum fix)
# ============================================================
check('R4 detail_with_permissions', rr.detail_with_permissions({
    'role_code': 'ROLE003', 'role_name': 'ADMIN Finance', 'status': 'AKTIF',
    'full_access': False, 'permission_count': 22, 'user_count': 4,
    'description': 'Mengelola transaksi keuangan, invoice, dan laporan finance.',
    'modules': [{'module': 'penjualan', 'permissions': [
        {'action': 'create',  'code': 'penjualan.create'},
        {'action': 'read',    'code': 'penjualan.read'},
        {'action': 'update',  'code': 'penjualan.update'},
        {'action': 'approve', 'code': 'penjualan.approve'},
    ]}],
    'remaining_permissions': 10,
})['message'],
'📋 *DETAIL ROLE — ADMIN Finance*\n'
'🆔 Kode          : ROLE003\n'
'📊 Status        : AKTIF\n'
'🔑 Full Access   : tidak\n'
'📋 Permission    : 22 permission\n'
'👥 Jumlah User   : 4\n'
'✏️ Deskripsi     : Mengelola transaksi keuangan, invoice, dan laporan finance.\n'
'──────────\n'
'📋 *Rincian Permission per Module*:\n'
'\n'
'*penjualan* (4)\n'
'• create  · penjualan.create\n'
'• read    · penjualan.read\n'
'• update  · penjualan.update\n'
'• approve · penjualan.approve\n'
'┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈\n'
'\n'
'… dan 10 permission lain.\n'
'──────────')

# ============================================================
# R5 USERS BY ROLE
# ============================================================
check('R5 users_by_role', rr.users_by_role({
    'role_code': 'ROLE003', 'role_name': 'ADMIN Finance',
    'items': [{'nama': 'Budi Santoso', 'user_id': 'U001', 'status': 'AKTIF',
               'jabatan': 'Finance Manager'}],
})['message'],
'🔐 *USER ROLE — ADMIN Finance*\n'
'🆔 Kode  : ROLE003\n'
'📊 Total : 1 user\n'
'──────────\n'
'1. *Budi Santoso* (U001) · AKTIF · jabatan: Finance Manager\n'
'──────────')

# ============================================================
# R6 EMPTY ROLES
# ============================================================
check('R6 empty_roles', rr.empty_roles({
    'items': [{'role_code': 'ROLE011', 'role_name': 'GUEST',
               'status': 'NONAKTIF', 'user_count': 0}],
})['message'],
'🔐 *ROLE TANPA USER*\n📊 Total: 1 role\n──────────\n'
'📎 *ROLE011 · GUEST*\n'
'🆔 Kode        : ROLE011\n'
'📊 Status      : NONAKTIF\n'
'👥 Jumlah User : 0\n'
'──────────\n'
'ℹ️ Role ini belum dipakai oleh user manapun.\n──────────')

# ============================================================
# R7 WITHOUT PERMISSION
# ============================================================
check('R7 without_permission', rr.without_permission({
    'items': [
        {'role_code': 'ROLE011', 'role_name': 'GUEST', 'permission_count': 0},
        {'role_code': 'ROLE012', 'role_name': 'TESTING', 'permission_count': 0},
    ],
})['message'],
'🔐 *ROLE TANPA PERMISSION*\n📊 Total: 2 role\n──────────\n'
'1. *ROLE011 · GUEST* · 0 permission\n'
'2. *ROLE012 · TESTING* · 0 permission\n'
'──────────\n'
'ℹ️ Lengkapi permission bila role akan diaktifkan.\n──────────')

# ============================================================
# R12 COMPARE (padding label & angka)
# ============================================================
check('R12 compare_periods', rr.compare_periods({
    'this_label': 'Oktober 2026', 'last_label': 'September 2026',
    'this_total': 11, 'this_aktif': 10, 'this_nonaktif': 1,
    'last_total': 9, 'last_aktif': 8, 'last_nonaktif': 1,
    'sign': '+', 'diff': 2, 'pct': 22.2, 'status': 'NAIK',
})['message'],
'🔐 *PERBANDINGAN ROLE*\n'
'📅 Oktober 2026 vs September 2026\n──────────\n'
'Oktober 2026   : 11 role (10 aktif · 1 nonaktif)\n'
'September 2026 :  9 role ( 8 aktif · 1 nonaktif)\n──────────\n'
'📈 Selisih Role : +2 (+22.2%)\n'
'📊 Status       : NAIK\n──────────')

# ============================================================
# R13 MULTI ROLE USERS
# ============================================================
check('R13 multi_role_users', rr.multi_role_users({
    'items': [{'nama': 'Budi Santoso', 'user_id': 'U001', 'roles': [
        {'role_code': 'ROLE003', 'role_name': 'ADMIN Finance', 'is_primary': True},
        {'role_code': 'ROLE008', 'role_name': 'Supervisor Produksi', 'is_primary': False},
    ]}],
})['message'],
'🔐 *USER DENGAN MULTI-ROLE*\n📊 Total: 1 user\n──────────\n'
'1. *Budi Santoso* (U001) · 2 role\n'
'   • ROLE003 · ADMIN Finance (primary)\n'
'   • ROLE008 · Supervisor Produksi\n'
'──────────')

# ============================================================
# R18 VALIDATE (pemisah 46 karakter antar-seksi)
# ============================================================
check('R18 validate', rr.validate({
    'snapshot': '16-10-2026', 'role_tanpa_user': 0,
    'role_tanpa_perm': [
        {'role_code': 'ROLE011', 'role_name': 'GUEST'},
        {'role_code': 'ROLE012', 'role_name': 'TESTING'},
    ],
    'user_tanpa_role': 0, 'role_tanpa_kode': 0,
})['message'],
'🔐 *VALIDASI ROLE*\n📅 Snapshot: 16-10-2026\n──────────\n'
'✅ Role Aktif tanpa user   : 0\n'
'⚠️ Role Aktif tanpa perm   : 2\n'
'   • ROLE011 · GUEST\n'
'   • ROLE012 · TESTING\n'
'──────────────────────────────────────────────\n'
'✅ User tanpa role         : 0\n'
'✅ Role tanpa kode         : 0\n'
'──────────\n'
'📌 Periksa kembali role tanpa permission aktif.\n'
'──────────')

# ============================================================
# SMOKE: semua skenario tidak crash
# ============================================================
smoke = [
    ('7.5 full_access',   rr.full_access,        {'items': [{'role_code': 'R', 'role_name': 'N'}]}),
    ('7.6 inactive',      rr.inactive,           {'items': [{'role_code': 'R', 'role_name': 'N'}]}),
    ('7.7 search',        rr.search,             {'query': 'x', 'items': []}),
    ('R2 top_user',       rr.top_user,           {'items': [], 'total_user_top': 0}),
    ('R8 by_module',      rr.by_module,          {'module': 'x', 'snapshot': 'y', 'items': []}),
    ('R9 new_roles',      rr.new_roles,          {'snapshot': 'y', 'items': []}),
    ('R10 by_status',     rr.by_status,          {'status': 'AKTIF', 'items': []}),
    ('R11 audit_role',    rr.audit_role,         {'role_code': 'R', 'role_name': 'N', 'history': []}),
    ('R14 export',        rr.export_message,     {'format': 'excel', 'total': 0}),
    ('R15 send_recap',    rr.send_recap,         {'tanggal': 'x'}),
    ('R16 by_permission', rr.by_permission,      {'permission_code': 'x', 'items': []}),
    ('R17 with_jabatan',  rr.with_jabatan,       {'snapshot': 'y', 'items': []}),
    ('7.3 empty()',       rr.empty,              None),
]
for name, fn, arg in smoke:
    try:
        r = fn(arg)
        assert r['status'] == 'SUCCESS' and r['message'], name
        PASS += 1
        print(f'[PASS] {name} (smoke)')
    except Exception as e:
        FAIL += 1
        print(f'[FAIL] {name} (smoke): {e!r}')

print('\n' + '=' * 60)
print(f'HASIL: {PASS} PASS, {FAIL} FAIL')
print('=' * 60)
sys.exit(0 if FAIL == 0 else 1)