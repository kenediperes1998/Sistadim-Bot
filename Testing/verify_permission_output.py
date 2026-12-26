#!/usr/bin/env python3
"""Verifikasi permission_report.py — AUTH-FIRST, bypass OpenWA & FastAPI.

Tujuan: buktikan bahwa dengan KREDENSIAL di user_admin.txt (username +
password + nomor WA), pipeline report menghasilkan output yang sesuai
spec 11_laporan_permission.txt — TANPA menyalakan WhatsApp gateway
(OpenWA) maupun HTTP server (FastAPI).

Alur:
  A1. Baca user_admin.txt (username, password, nomor_wa).
  A2. Connect DB, sanity check security.users.
  A3. Autentikasi:
      3a. Coba codebase auth runtime (src.auth.runtime.authorization) —
          introspeksi method (authenticate/login/verify_credentials/…).
      3b. Fallback: verifikasi password terhadap security.users.password_hash
          dengan deteksi skema (plain / bcrypt / argon2 / werkzeug / sha-hex).
      Auth GAGAL → FAIL (bukan skip), karena ini inti tujuan verifikasi.
  A4. Resolve user → role (user_role → fallback users.role_id) → permissions.
  A5. Render by_user & by_role (fungsi yang sama dipanggil OpenWA/FastAPI),
      tampilkan output nyata, dan lakukan pengecekan struktural format.
  B.  Exact-match format terhadap spec — data ILUSTRASI (sanity sekunder,
      tanpa DB), untuk memastikan renderer tidak regresi.

Kredensial DB (prioritas):
  1. DATABASE_URL
  2. PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE
  3. src.database.get_connection()
Tidak mengarang kredensial — jika tidak tersedia, Bagian A FAIL dengan
pesan actionable (bukan skip), Bagian B tetap jalan.

Jalankan dari root proyek:
    python -m Testing.verify_permission_output
"""
import importlib.util
import os
import re
import sys
import types
from pathlib import Path

# ============================================================
# 0. Stub src.ui & load report renderer
# ============================================================
src_mod = types.ModuleType('src')
ui_mod = types.ModuleType('src.ui')
ui_mod.SEPARATOR_LIGHT = '──────────'
sys.modules['src'] = src_mod
sys.modules['src.ui'] = ui_mod
src_mod.ui = ui_mod
SEP = ui_mod.SEPARATOR_LIGHT

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent if SCRIPT_DIR.name == 'Testing' else SCRIPT_DIR

_cands = [
    PROJECT_ROOT / 'src/reports/permission_report.py',
    Path.cwd() / 'src/reports/permission_report.py',
    *[p / 'src/reports/permission_report.py' for p in Path.cwd().parents],
]
_report = next((p for p in _cands if p.exists()), None)
if _report is None:
    print('[FATAL] permission_report.py tidak ditemukan.')
    for p in _cands:
        print(f'   - {p}')
    sys.exit(1)
print(f'[INFO] report module: {_report.resolve()}')
_spec = importlib.util.spec_from_file_location('permission_report', _report)
pr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pr)

PASS = FAIL = SKIP = 0

def _clean(s: str) -> str:
    return "\n".join(ln.rstrip() for ln in s.split("\n"))

def check_eq(name, actual, expected):
    global PASS, FAIL
    if _clean(actual) == _clean(expected):
        PASS += 1
        print(f'[PASS] {name}')
        return
    FAIL += 1
    print(f'[FAIL] {name}')
    el, al = _clean(expected).split('\n'), _clean(actual).split('\n')
    for i in range(max(len(el), len(al))):
        le = el[i] if i < len(el) else '«MISSING»'
        la = al[i] if i < len(al) else '«MISSING»'
        if le != la:
            print(f'   ✗ exp |{le}|')
            print(f'   ✗ got |{la}|')

def check_true(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f'[PASS] {name}')
    else:
        FAIL += 1
        print(f'[FAIL] {name} {detail}')

# ============================================================
# 1. Resolusi user_admin.txt & parsing kredensial
# ============================================================
def locate_user_admin() -> Path | None:
    cands = []
    if os.environ.get('USER_ADMIN_FILE'):
        cands.append(Path(os.environ['USER_ADMIN_FILE']))
    cands += [
        SCRIPT_DIR / 'user_admin.txt',
        SCRIPT_DIR.parent / 'user_admin.txt',
        Path.cwd() / 'user_admin.txt',
        Path.cwd() / 'Testing/user_admin.txt',
        *[p / 'user_admin.txt' for p in Path.cwd().parents],
    ]
    for p in cands:
        if p.is_file():
            return p.resolve()
    print('[FATAL] user_admin.txt tidak ditemukan. Dicoba:')
    for p in cands:
        print(f'   - {p}')
    return None

def parse_creds(path: Path) -> dict[str, str]:
    """Parse key: value (tab/space separator, case-insensitive key)."""
    out: dict[str, str] = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if ':' not in line:
            continue
        k, v = line.split(':', 1)
        key = k.replace('\t', ' ').strip().lower().replace(' ', '_')
        if key and v.strip():
            out[key] = v.strip()
    return out

# ============================================================
# 2. DB helpers
# ============================================================
def _import_driver():
    for name in ('psycopg2', 'psycopg'):
        try:
            return name, __import__(name)
        except ImportError:
            continue
    return None, None

def connect_db():
    name, mod = _import_driver()
    if mod is None:
        raise RuntimeError(
            'Driver DB tidak ter-install. Jalankan: '
            'pip install "psycopg2-binary"  atau  pip install "psycopg[binary]"'
        )
    url = os.environ.get('DATABASE_URL')
    if url:
        print(f'[INFO] connect: DATABASE_URL ({name})')
        print(f'[INFO] target: {re.sub(r"://([^:/@]+):([^@]+)@", r"://\\1:***@", url)}')
        return mod.connect(url)
    req = ['PGHOST', 'PGUSER', 'PGDATABASE']
    if all(os.environ.get(k) for k in req):
        kw = dict(
            host=os.environ['PGHOST'],
            port=int(os.environ.get('PGPORT', 5432)),
            user=os.environ['PGUSER'],
            password=os.environ.get('PGPASSWORD', ''),
            dbname=os.environ['PGDATABASE'],
        )
        print(f'[INFO] connect: PG* env ({name})')
        print(f'[INFO] target: host={kw["host"]} port={kw["port"]} '
              f'db={kw["dbname"]} user={kw["user"]}')
        return mod.connect(**kw)
    try:
        from src.database import get_connection  # type: ignore
        print('[INFO] connect: src.database.get_connection()')
        return get_connection()
    except Exception as e:
        raise RuntimeError(
            f'Kredensial DB tidak tersedia: {e}\n'
            'Set DATABASE_URL atau PGHOST+PGUSER+PGDATABASE+PGPASSWORD.'
        )

def row_dict(cur, row):
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))

def query_one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return row_dict(cur, cur.fetchone())

def query_all(conn, sql, params=()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [row_dict(cur, r) for r in cur.fetchall()]

def phone_variants(raw: str) -> list[str]:
    n = re.sub(r'[\s\-+]', '', raw or '')
    if not n:
        return []
    out = [n]
    if n.startswith('0'):
        out += ['62' + n[1:], '+62' + n[1:]]
    elif n.startswith('62'):
        out += ['0' + n[2:], '+' + n]
    elif n.startswith('8'):
        out += ['0' + n, '62' + n]
    return list(dict.fromkeys(out))

def group_by_module(perms: list[dict], with_code: bool) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for p in perms:
        e = {'action': p['action']}
        if with_code:
            e['code'] = p['permission_code']
        groups.setdefault(p['module'], []).append(e)
    return [{'module': m, 'permissions': ps} for m, ps in groups.items()]

# ============================================================
# 3. Auth — codebase runtime → fallback password_hash
# ============================================================
def try_codebase_auth(username: str, password: str) -> tuple[str | None, str | None]:
    """Introspeksi src.auth.runtime.authorization; tidak asumsikan signature."""
    try:
        from src.auth.runtime import authorization  # type: ignore
    except Exception as e:
        print(f'[INFO] src.auth.runtime tidak tersedia: {e!r}')
        return None, None
    pub = [m for m in dir(authorization)
           if not m.startswith('_') and callable(getattr(authorization, m, None))]
    print(f'[INFO] authorization public methods: {pub}')
    for name in ('authenticate', 'login', 'verify_credentials',
                 'verify_password', 'check_credentials'):
        fn = getattr(authorization, name, None)
        if not callable(fn):
            continue
        for args in ((username, password), (username,)):
            try:
                res = fn(*args)
            except TypeError:
                continue
            except Exception as e:
                print(f'[INFO] {name}({len(args)} args) raised: {e!r}')
                continue
            print(f'[INFO] {name}({len(args)} args) → {type(res).__name__}: '
                  f'{str(res)[:120]}')
            if isinstance(res, str) and res:
                return res, f'authorization.{name}'
            if isinstance(res, dict):
                uid = res.get('user_id') or res.get('id')
                if uid:
                    return str(uid), f'authorization.{name}'
            if isinstance(res, tuple) and len(res) >= 2 and res[0]:
                return str(res[1]), f'authorization.{name}'
            if res is True:
                return '__BOOL_OK__', f'authorization.{name}'
    return None, None

def verify_password_hash(stored: str | None, plain: str) -> tuple[bool, str]:
    """Deteksi skema hash yang tersimpan; tidak mengasumsikan skema tunggal."""
    if not stored:
        return False, 'no-hash-in-db'
    if not plain:
        return False, 'no-plain'
    # Plain (legacy/dev)
    if stored == plain:
        return True, 'plain'
    # bcrypt
    if stored.startswith(('$2a$', '$2b$', '$2y$')):
        try:
            import bcrypt
        except ImportError:
            return False, 'bcrypt-not-installed'
        try:
            return bcrypt.checkpw(plain.encode(), stored.encode()), 'bcrypt'
        except Exception:
            return False, 'bcrypt-error'
    # argon2
    if stored.startswith('$argon2'):
        try:
            from argon2 import PasswordHasher
            from argon2.exceptions import VerifyMismatchError
            try:
                PasswordHasher().verify(stored, plain)
                return True, 'argon2'
            except VerifyMismatchError:
                return False, 'argon2-mismatch'
            except Exception:
                return False, 'argon2-error'
        except ImportError:
            return False, 'argon2-not-installed'
    # werkzeug
    if stored.startswith(('pbkdf2:', 'scrypt:')):
        try:
            from werkzeug.security import check_password_hash
            return check_password_hash(stored, plain), 'werkzeug'
        except ImportError:
            return False, 'werkzeug-not-installed'
    # sha1/sha256/sha512 hex
    s_lower = stored.lower()
    if all(c in '0123456789abcdef' for c in s_lower) and len(s_lower) in (40, 64, 128):
        import hashlib
        for algo, n in (('sha1', 40), ('sha256', 64), ('sha512', 128)):
            if len(s_lower) == n and \
               hashlib.new(algo, plain.encode()).hexdigest() == s_lower:
                return True, algo
        return False, 'sha-hex-mismatch'
    return False, 'unknown-scheme'

# ============================================================
# BAGIAN A — AUTH-FIRST (bypass OpenWA & FastAPI)
# ============================================================
print('\n' + '═' * 70)
print('▶  BAGIAN A — AUTH-FIRST → security.* → render (bypass OpenWA/FastAPI)')
print('═' * 70)

ua_path = locate_user_admin()
if ua_path is None:
    FAIL += 1
    auth_summary = None
else:
    print(f'[INFO] user_admin: {ua_path}')
    creds = parse_creds(ua_path)
    username = creds.get('username') or ''
    password = creds.get('password') or ''
    nomor_wa = creds.get('nomor_wa') or creds.get('nomor_whatsapp') or ''
    print(f'[INFO] creds: username={username!r} nomor_wa={nomor_wa!r} '
          f'password={"*" * len(password)}')

    if not username or not password:
        print('[FATAL] user_admin.txt harus memuat username DAN password.')
        FAIL += 1
        auth_summary = None
    else:
        conn = None
        try:
            conn = connect_db()
        except RuntimeError as e:
            print(f'[FATAL] DB tidak bisa diakses: {e}')
            FAIL += 1
            auth_summary = None

        if conn is not None:
            try:
                # --- sanity ---
                n_users = query_one(conn, 'SELECT COUNT(*) AS n FROM security.users')['n']
                print(f'[INFO] security.users rows: {n_users}')

                # --- A3a: coba codebase auth ---
                print('\n[A3] autentikasi ...')
                user_id, auth_source = try_codebase_auth(username, password)
                if user_id == '__BOOL_OK__':
                    # auth runtime hanya return bool → lookup user_id
                    wa_vars = phone_variants(nomor_wa)
                    row = query_one(conn, """
                        SELECT user_id FROM security.users
                        WHERE username = %s OR nomor_whatsapp = ANY(%s)
                        LIMIT 1
                    """, (username, wa_vars))
                    user_id = row['user_id'] if row else None

                # --- A3b: fallback password_hash ---
                if not user_id:
                    print('[A3] fallback: verifikasi password_hash di DB')
                    wa_vars = phone_variants(nomor_wa)
                    row = query_one(conn, """
                        SELECT user_id, username, nomor_whatsapp,
                               password_hash, status
                        FROM security.users
                        WHERE username = %s OR nomor_whatsapp = ANY(%s)
                        LIMIT 1
                    """, (username, wa_vars))
                    if not row:
                        print(f'[FAIL] user tidak ditemukan '
                              f'(username={username!r}, wa={wa_vars})')
                        FAIL += 1
                    elif not row.get('password_hash'):
                        print(f'[FAIL] user {row["user_id"]} punya '
                              f'password_hash=NULL — tidak bisa login.')
                        FAIL += 1
                    else:
                        ok, scheme = verify_password_hash(
                            row['password_hash'], password)
                        if ok:
                            user_id = row['user_id']
                            auth_source = f'db-hash:{scheme}'
                            print(f'[OK]   password cocok (scheme={scheme})')
                        else:
                            print(f'[FAIL] password TIDAK cocok '
                                  f'(scheme_detected={scheme})')
                            FAIL += 1

                if user_id:
                    print(f'[OK]   auth: user_id={user_id} via {auth_source}')

                    # --- A4: resolve user / role / permissions ---
                    user = query_one(conn, """
                        SELECT user_id, username, nama, nomor_whatsapp,
                               status, role_id
                        FROM security.users WHERE user_id = %s
                    """, (user_id,))
                    print(f'[OK]   user: {user["nama"]} '
                          f'({user["user_id"]}) · {user["status"]}')

                    role = query_one(conn, """
                        SELECT r.role_id, r.role_code, r.role_name,
                               r.status, r.full_access
                        FROM security.user_role ur
                        JOIN security.role r ON r.role_id = ur.role_id
                        WHERE ur.user_id = %s
                          AND (ur.status IS NULL OR ur.status = 'AKTIF')
                          AND (ur.end_date IS NULL OR ur.end_date >= CURRENT_DATE)
                        ORDER BY ur.is_primary DESC NULLS LAST
                        LIMIT 1
                    """, (user['user_id'],))
                    if role is None and user.get('role_id'):
                        role = query_one(conn, """
                            SELECT role_id, role_code, role_name,
                                   status, full_access
                            FROM security.role WHERE role_id = %s
                        """, (user['role_id'],))
                        if role:
                            print('[INFO] role via users.role_id '
                                  '(user_role kosong)')
                    if role:
                        print(f'[OK]   role: {role["role_code"]} · '
                              f'{role["role_name"]} · {role["status"]}')
                    else:
                        print(f'[WARN] role tidak ditemukan untuk '
                              f'{user["user_id"]}')

                    perms: list[dict] = []
                    if role:
                        perms = query_all(conn, """
                            SELECT p.module, p.action,
                                   p.permission_code, p.status
                            FROM security.role_permission rp
                            JOIN security.permission p
                              ON p.permission_id = rp.permission_id
                            WHERE rp.role_id = %s
                              AND rp.status = 'AKTIF'
                              AND p.status = 'AKTIF'
                            ORDER BY p.module, p.action
                        """, (role['role_id'],))
                        print(f'[OK]   permissions: {len(perms)}')

                    # --- A5: render apa adanya (fungsi yang dipanggil
                    #         OpenWA/FastAPI saat user kirim pesan) ---
                    if role and perms:
                        modules_user = group_by_module(perms, with_code=False)
                        out_user = pr.by_user({
                            'nama': user['nama'],
                            'user_id': user['user_id'],
                            'role_name': role['role_name'],
                            'total_permission': len(perms),
                            'modules': modules_user,
                        })['message']
                        modules_role = group_by_module(perms, with_code=True)
                        out_role = pr.by_role({
                            'role_name': role['role_name'],
                            'total_permission': len(perms),
                            'modules': modules_role,
                        })['message']
                    else:
                        out_user = pr.by_user({
                            'nama': user['nama'],
                            'user_id': user['user_id'],
                            'role_name': role['role_name'] if role else '-',
                            'modules': [],
                        })['message']
                        out_role = None
                        modules_user = modules_role = []

                    print('\n┌─ OUTPUT by_user (real, authenticated) ──────')
                    print(out_user)
                    print('└─────────────────────────────────────────────')
                    if out_role:
                        print('\n┌─ OUTPUT by_role (real, authenticated) ──────')
                        print(out_role)
                        print('└─────────────────────────────────────────────\n')

                    # --- Assertions struktural ---
                    if role and perms:
                        check_true('A.user.header',
                                   out_user.startswith('🔐 *LAPORAN PERMISSION*'))
                        check_true('A.user.user_line',
                                   f'👤 User: {user["nama"]} ({user["user_id"]})'
                                   in out_user)
                        check_true('A.user.role_line',
                                   f'🛡️ Role: {role["role_name"]}' in out_user)
                        check_true('A.user.total_line',
                                   f'📊 Total: {len(perms)} permission' in out_user)
                        for m in modules_user:
                            check_true(f'A.user.module_{m["module"]}',
                                       f'📋 {m["module"]}' in out_user)
                        bad = [ln for ln in out_user.split('\n')
                               if ln.startswith('•')
                               and not re.match(r'^• \w+$', ln)]
                        check_true('A.user.perm_format', not bad, f'bad={bad}')
                        sep_n = sum(1 for ln in out_user.split('\n')
                                    if ln == SEP)
                        check_true('A.user.separator_count',
                                   sep_n == len(modules_user),
                                   f'exp {len(modules_user)} got {sep_n}')
                        check_true('A.user.no_trailing_ws',
                                   all(ln == ln.rstrip()
                                       for ln in out_user.split('\n')))

                        check_true('A.role.header',
                                   out_role.startswith('🔐 *LAPORAN PERMISSION*'))
                        check_true('A.role.role_line',
                                   f'👤 Role: {role["role_name"]}' in out_role)
                        bad = [ln for ln in out_role.split('\n')
                               if ln.startswith('•')
                               and not re.match(r'^• \S+\s{2,}· \S+\.\S+$', ln)]
                        check_true('A.role.perm_format', not bad, f'bad={bad}')
                        sep_n = sum(1 for ln in out_role.split('\n')
                                    if ln == SEP)
                        check_true('A.role.separator_count',
                                   sep_n == len(modules_role),
                                   f'exp {len(modules_role)} got {sep_n}')
                    else:
                        check_eq('A.user.empty', out_user,
                                 f'📭 User {user["nama"]} tidak memiliki '
                                 f'permission aktif.')

            except Exception as e:
                print(f'[FATAL] exception: {e!r}')
                FAIL += 1
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

# ============================================================
# BAGIAN B — Exact-match format spec (sekunder, tanpa DB)
# ============================================================
print('\n' + '═' * 70)
print('▶  BAGIAN B — Exact-match format spec (data ilustrasi)')
print('═' * 70 + '\n')

check_eq('B.6.1 by_role', pr.by_role({
    'role_name': 'ADMIN_FINANCE', 'total_permission': 22,
    'modules': [
        {'module': 'penjualan', 'permissions': [
            {'action': 'create',  'code': 'penjualan.create'},
            {'action': 'read',    'code': 'penjualan.read'},
            {'action': 'update',  'code': 'penjualan.update'},
            {'action': 'approve', 'code': 'penjualan.approve'},
        ]},
    ],
})['message'],
'🔐 *LAPORAN PERMISSION*\n'
'👤 Role: ADMIN_FINANCE\n\n'
'📊 Total: 22 permission\n\n'
'📋 penjualan\n'
'• create  · penjualan.create\n'
'• read    · penjualan.read\n'
'• update  · penjualan.update\n'
'• approve · penjualan.approve\n'
'──────────')

check_eq('B.6.3 by_user', pr.by_user({
    'nama': 'Budi Santoso', 'user_id': 'U001',
    'role_name': 'ADMIN_FINANCE', 'total_permission': 4,
    'modules': [
        {'module': 'penjualan', 'permissions': [
            {'action': 'create'}, {'action': 'read'},
            {'action': 'update'}, {'action': 'approve'},
        ]},
    ],
})['message'],
'🔐 *LAPORAN PERMISSION*\n'
'👤 User: Budi Santoso (U001)\n'
'🛡️ Role: ADMIN_FINANCE\n\n'
'📊 Total: 4 permission\n\n'
'📋 penjualan\n'
'• create\n• read\n• update\n• approve\n'
'──────────')

check_eq('B.6.5 empty user',
         pr.by_user({'nama': 'Budi Santoso', 'user_id': 'U001',
                     'role_name': 'VIEWER'})['message'],
         '📭 User Budi Santoso tidak memiliki permission aktif.')

check_eq('B.R8 matrix', pr.matrix({
    'snapshot': '16-10-2026',
    'roles': [
        {'role_code': 'ADMIN_FINANCE', 'abbr': 'ADF'},
        {'role_code': 'VIEWER',        'abbr': 'VWR'},
    ],
    'modules': [
        {'module': 'penjualan', 'role_actions': {
            'ADMIN_FINANCE': ['C', 'R'],
            'VIEWER':        ['R'],
        }},
    ],
})['message'],
'🔐 *MATRIKS PERMISSION*\n'
'📅 Snapshot: 16-10-2026\n'
'──────────\n'
'Module         | ADF | VWR\n'
'───────────────┼─────┼────\n'
'penjualan      |  C  |  R\n'
'               |  R  |\n'
'──────────────\n\n'
'📌 Keterangan:\n'
'C = Create · R = Read\n'
'──────────')

# ============================================================
# HASIL
# ============================================================
print('\n' + '═' * 70)
print(f'HASIL: {PASS} PASS · {FAIL} FAIL · {SKIP} SKIP')
print('═' * 70)
if FAIL:
    print('ℹ️  FAIL di Bagian A = autentikasi/pipeline gagal '
          '(bukan masalah format — periksa kredensial/DB).')
sys.exit(0 if FAIL == 0 else 1)