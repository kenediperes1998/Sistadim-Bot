# /home/nitesane98/Documents/Sistadim-ERP/scripts/register_user.py
#!/usr/bin/env python3
"""CLI registrasi user ChatBot-MPA.

Dua mode:
    --direct  (default) — UserService.register_user (tanpa server)
    --http URL          — POST /auth/signup ke FastAPI yang berjalan

Contoh pemakaian:
    # 1. Lihat role yang boleh di-register (mode direct, termasuk privileged)
    python -m scripts.register_user --list-roles

    # 2. Registrasi non-interaktif (mode direct, role biasa)
    python -m scripts.register_user \\
        --nama "Budi Santoso" \\
        --jabatan "ADMIN Operasional" \\
        --username budi01 \\
        --nomor-wa "+6281234567890" \\
        --password rahasia123

    # 3. Registrasi OWNER / Developer (IT) — hanya mode direct
    python -m scripts.register_user \\
        --nama "Owner Utama" \\
        --jabatan "OWNER" \\
        --username owner01 \\
        --nomor-wa "+6281234567890" \\
        --password rahasia123

    # 4. Registrasi interaktif
    python -m scripts.register_user

    # 5. Registrasi via HTTP ke server lokal
    #    Catatan: /auth/signup TETAP menolak OWNER dan Developer (IT).
    python -m scripts.register_user --http http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import getpass
import json
import re
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Bootstrap: pastikan project root ada di sys.path.
# ---------------------------------------------------------------------------
_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[1]     # scripts/register_user.py → root
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


# ---------------------------------------------------------------------------
# Validasi yang sama dengan api/routes/registration.py
# ---------------------------------------------------------------------------
_WA_PATTERN = re.compile(r"^\+?[0-9][0-9 ()-]{7,24}$")


def _normalize_wa(raw: str) -> str:
    """Samakan dengan core.phone.normalize_whatsapp_phone."""
    from src.core.phone import normalize_whatsapp_phone
    return normalize_whatsapp_phone(raw) or ""


def _validate_local(
    *, nama: str, jabatan: str, username: str,
    nomor_wa: str, password: str, confirm: str,
) -> None:
    """Validasi ringan di sisi klien sebelum memanggil backend."""
    errors: list[str] = []
    if not nama.strip():
        errors.append("nama wajib diisi")
    if not jabatan.strip():
        errors.append("jabatan wajib diisi")
    if not username.strip():
        errors.append("username wajib diisi")
    if len(username) > 80:
        errors.append("username maksimum 80 karakter")
    if not _WA_PATTERN.match(nomor_wa.strip()):
        errors.append(
            "nomor WhatsApp tidak valid (contoh: +6281234567890)"
        )
    if len(password) < 6:
        errors.append("password minimal 6 karakter")
    if password != confirm:
        errors.append("konfirmasi password tidak sama")
    if errors:
        raise SystemExit(
            "Validasi gagal:\n  - " + "\n  - ".join(errors)
        )


# ---------------------------------------------------------------------------
# Mode DIRECT — panggil UserService.register_user langsung
# ---------------------------------------------------------------------------
# [FIX-PRIVILEGED-CLI] `_list_roles_direct()` memakai
# `include_privileged=True` agar CLI menampilkan SELURUH role aktif,
# termasuk `OWNER` dan `Developer (IT)`.
# ---------------------------------------------------------------------------
def _list_roles_direct() -> list[dict[str, Any]]:
    from src.services.user_service import UserService
    return UserService().registration_roles(include_privileged=True)


# ---------------------------------------------------------------------------
# [FIX-PRIVILEGED-CLI] `_register_direct()` memakai
# `allow_privileged=True` agar CLI dapat mendaftarkan user dengan role
# `OWNER` atau `Developer (IT)`. Endpoint HTTP `/auth/signup` TIDAK
# memakai flag ini, sehingga self-registration publik tetap tertutup.
# ---------------------------------------------------------------------------
def _register_direct(
    *, nama: str, jabatan: str, username: str,
    nomor_wa: str, password: str, confirm: str,
) -> dict[str, Any]:
    from src.services.user_service import UserService
    svc = UserService()
    user = svc.register_user(
        nama=nama,
        jabatan=jabatan,
        username=username,
        nomor_whatsapp=nomor_wa,
        password=password,
        confirm_password=confirm,
        allow_privileged=True,
    )
    return user


# ---------------------------------------------------------------------------
# Mode HTTP — panggil /auth/registration-options + /auth/signup
# ---------------------------------------------------------------------------
def _http_request(
    method: str, url: str, payload: dict | None = None, timeout: float = 15.0
):
    import urllib.error
    import urllib.request

    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        url, data=data, headers=headers, method=method.upper()
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"detail": body[:500]}
        return exc.code, parsed
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"Tidak dapat menghubungi {url}: {exc.reason}"
        ) from exc


def _list_roles_http(base_url: str) -> list[dict[str, Any]]:
    status, body = _http_request(
        "GET", f"{base_url.rstrip('/')}/auth/registration-options"
    )
    if status != 200:
        raise SystemExit(
            f"GET /auth/registration-options → {status}: {body}"
        )
    roles = (body.get("data") or {}).get("roles") or []
    return roles


def _register_http(
    base_url: str, *,
    nama: str, jabatan: str, username: str,
    nomor_wa: str, password: str, confirm: str,
) -> tuple[int, dict[str, Any]]:
    return _http_request(
        "POST",
        f"{base_url.rstrip('/')}/auth/signup",
        {
            "nama": nama,
            "jabatan": jabatan,
            "username": username,
            "nomor_whatsapp": nomor_wa,
            "password": password,
            "confirm_password": confirm,
        },
    )


# ---------------------------------------------------------------------------
# Interaktif
# ---------------------------------------------------------------------------
def _prompt(question: str, *, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        raw = input(f"{question}{suffix}: ").strip()
        if raw:
            return raw
        if default is not None:
            return default


def _prompt_password() -> tuple[str, str]:
    while True:
        pw = getpass.getpass("Password (min 6): ").strip()
        cf = getpass.getpass("Konfirmasi password: ").strip()
        if pw and pw == cf and len(pw) >= 6:
            return pw, cf
        print("  password tidak cocok / kurang dari 6 karakter. Coba lagi.")


def _choose_role(roles: list[dict[str, Any]]) -> str:
    if not roles:
        raise SystemExit("Tidak ada role yang bisa dipilih untuk self-register.")
    print("Role yang tersedia untuk registrasi mandiri:")
    for i, r in enumerate(roles, 1):
        name = r.get("role_name") or r.get("name") or "?"
        print(f"  {i}. {name}")
    while True:
        raw = input(f"Pilih nomor 1–{len(roles)}: ").strip()
        if raw.isdigit() and 1 <= int(raw) <= len(roles):
            picked = roles[int(raw) - 1]
            return picked.get("role_name") or picked.get("name") or ""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Registrasi user ChatBot-MPA (direct atau via HTTP)."
    )
    p.add_argument("--http", metavar="BASE_URL", default=None,
                   help="Base URL FastAPI (mis. http://127.0.0.1:8000). "
                        "Bila diisi, mode HTTP dipakai; kalau tidak, mode direct.")
    p.add_argument("--list-roles", action="store_true",
                   help="Tampilkan role yang boleh di-register, lalu keluar.")
    p.add_argument("--nama", default=None)
    p.add_argument("--jabatan", default=None)
    p.add_argument("--username", default=None)
    p.add_argument("--nomor-wa", dest="nomor_wa", default=None,
                   help="Nomor WhatsApp. Format: +62… atau 08…")
    p.add_argument("--password", default=None)
    p.add_argument("--confirm", default=None,
                   help="Default = --password (dianggap sama).")
    p.add_argument("--json", action="store_true",
                   help="Cetak hasil mentah sebagai JSON.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    # ---- --list-roles ----
    if args.list_roles:
        roles = (
            _list_roles_http(args.http) if args.http else _list_roles_direct()
        )
        for i, r in enumerate(roles, 1):
            name = r.get("role_name") or r.get("name") or "?"
            print(f"{i:>2}. {name}")
        return 0

    # ---- Kumpulkan input ----
    # Nama, jabatan, username, nomor_wa diambil dari argumen atau prompt.
    interactive = not (
        args.nama and args.jabatan and args.username
        and args.nomor_wa and args.password
    )

    # Fetch roles dulu (untuk prompt interaktif + validasi jabatan).
    try:
        roles = (
            _list_roles_http(args.http) if args.http else _list_roles_direct()
        )
    except SystemExit:
        raise
    except Exception as exc:
        print(f"[WARN] Gagal ambil daftar role: {exc}", file=sys.stderr)
        roles = []

    if interactive:
        print("=== Registrasi user ChatBot-MPA ===")
        nama = args.nama or _prompt("Nama lengkap")
        if args.jabatan:
            jabatan = args.jabatan
        else:
            jabatan = _choose_role(roles)
        username = args.username or _prompt("Username")
        nomor_wa = args.nomor_wa or _prompt(
            "Nomor WhatsApp (mis. +6281234567890)"
        )
        if args.password:
            password = args.password
            confirm = args.confirm or password
        else:
            password, confirm = _prompt_password()
    else:
        nama = args.nama.strip()
        jabatan = args.jabatan.strip()
        username = args.username.strip()
        nomor_wa = args.nomor_wa.strip()
        password = args.password
        confirm = args.confirm or password

    _validate_local(
        nama=nama, jabatan=jabatan, username=username,
        nomor_wa=nomor_wa, password=password, confirm=confirm,
    )

    # ---- Eksekusi ----
    if args.http:
        status, body = _register_http(
            args.http,
            nama=nama, jabatan=jabatan, username=username,
            nomor_wa=nomor_wa, password=password, confirm=confirm,
        )
        if args.json:
            print(json.dumps(body, ensure_ascii=False, indent=2))
            return 0 if 200 <= status < 300 else 1
        if 200 <= status < 300:
            data = body.get("data") or {}
            print(f"[OK]   HTTP {status} · status akun: {data.get('status')}")
            print(f"       {body.get('message', '')}")
            return 0
        print(f"[FAIL] HTTP {status}")
        detail = body.get("detail") if isinstance(body, dict) else body
        print(f"       {detail}")
        return 1

    # Mode direct
    try:
        user = _register_direct(
            nama=nama, jabatan=jabatan, username=username,
            nomor_wa=nomor_wa, password=password, confirm=confirm,
        )
    except Exception as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)},
                             ensure_ascii=False, indent=2))
        else:
            print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1

    if args.json:
        print(json.dumps({"ok": True, "user": user},
                         ensure_ascii=False, indent=2, default=str))
        return 0

    print("[OK]   Akun terdaftar.")
    print(f"       user_id      : {user.get('user_id')}")
    print(f"       username     : {user.get('username')}")
    print(f"       nama         : {user.get('nama')}")
    print(f"       jabatan      : {user.get('jabatan')}")
    print(f"       role_id      : {user.get('role_id')}")
    print(f"       nomor_wa     : {user.get('nomor_whatsapp')}")
    print(f"       status       : {user.get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())