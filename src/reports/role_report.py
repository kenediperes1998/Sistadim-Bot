# /home/nitesane98/Documents/Sistadim-ERP/src/reports/role_report.py
"""Laporan Role / Jabatan — spec 12_laporan_role.txt.

TEMPLATE LAYER ONLY. Data dari `RoleService` (lihat KONTRAK DATA di
docstring — method `get_report` BELUM ADA di
`src/services/role_service.py` saat ini).

KONTRAK DATA
============
`RoleService.get_report(mode, filters)` → dict:

    mode = "list" | "detail" | "full_access" | "inactive" | "search" |
           "summary" | "top_user" | "top_permission" |
           "detail_with_perms" | "users_by_role" | "empty_roles" |
           "without_permission" | "by_module" | "new" | "by_status" |
           "audit" | "compare" | "multi_role_users" | "by_permission" |
           "with_jabatan" | "validate" | "empty"

    list:
        {"total": int, "items": [
            {"role_code", "role_name", "full_access"}]}

    detail:
        {"role_code", "role_name", "status", "full_access",
         "permission_count", "user_count", "description"}

    detail_with_perms:
        {... same as detail, plus:
         "modules": [{"module": str,
                      "permissions": [{"action": str, "code": str}]}],
         "remaining_permissions": int (opsional; 0 bila tidak ada)}

    summary:
        {"snapshot": str, "total_role": int, "role_aktif": int,
         "role_nonaktif": int, "full_access": int, "total_user": int,
         "top_roles": [{"role_code", "role_name", "user_count"}]}

    users_by_role:
        {"role_code", "role_name",
         "items": [{"nama", "user_id", "status", "jabatan"}]}

    validate:
        {"snapshot": str, "role_tanpa_user": int,
         "role_tanpa_perm": [{"role_code", "role_name"}],
         "user_tanpa_role": int, "role_tanpa_kode": int}

    top_permission:
        {"snapshot": str, "items": [
            {"role_code", "role_name", "permission_count"}],
         "full_access_roles": [str, ...]  # opsional (R3)
        }

    by_permission:
        {"snapshot": str, "permission_code": str, "items": [
            {"role_code", "role_name", "user_count"}],
         "full_access_roles": [str, ...]  # opsional (R16)
        }
"""
from __future__ import annotations

from typing import Any

from src.ui import SEPARATOR_LIGHT, format_date

_SEP = SEPARATOR_LIGHT          # ────────── (10 char) — mayoritas skenario
_SEP_FULL = "─" * 46            # pemisah penuh — spesifik R18 validate


# ----------------------------------------------------------------------------
# Helper internal
# ----------------------------------------------------------------------------
def _join_with_dan(names: list[str]) -> str:
    """Gabungkan nama dengan 'dan': 'A dan B' atau 'A, B, dan C'."""
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} dan {names[1]}"
    return ", ".join(names[:-1]) + f", dan {names[-1]}"


def _pad_width(values: list[int]) -> int:
    """Lebar minimum untuk right-align nilai numerik dalam satu blok."""
    return max(len(str(int(v))) for v in values)


# ============================================================
# 7.1 / 7.2 — list
# ============================================================
def list_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    # 7.3 — kosong: spec HANYA menampilkan "📭 Tidak ada role aktif."
    # tanpa judul. Delegasikan ke empty() agar konsisten.
    if not items:
        return empty()

    total = data.get("total", len(items))
    lines = [
        "🔐 *LAPORAN ROLE*",
        f"📊 Total: {total} role aktif",
        "",
    ]
    for item in items:
        lines.append(f"• {item['role_code']} · {item['role_name']}")
        lines.append(
            f"  Full access: {'ya' if item.get('full_access') else 'tidak'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 7.3 — kosong
# ============================================================
def empty(data: dict | None = None) -> dict[str, Any]:
    return {
        "status": "SUCCESS",
        "message": "📭 Tidak ada role aktif.",
    }


# ============================================================
# 7.4 — detail
# ============================================================
def detail(data: dict) -> dict[str, Any]:
    lines = [
        "📋 *DETAIL ROLE*",
        f"👤 Nama          : {data.get('role_name') or '-'}",
        f"🆔 Kode          : {data.get('role_code') or '-'}",
        f"📊 Status        : {data.get('status') or '-'}",
        f"🔑 Full Access   : {'ya' if data.get('full_access') else 'tidak'}",
    ]
    if data.get("full_access"):
        lines.append("📋 Permission    : SEMUA (full access)")
    else:
        lines.append(
            f"📋 Permission    : {data.get('permission_count', 0)} permission"
        )
    lines.append(f"👥 Jumlah User   : {data.get('user_count', 0)}")
    if data.get("description"):
        lines.append(f"✏️ Deskripsi     : {data['description']}")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 7.5 — full_access
# ============================================================
def full_access(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *LAPORAN ROLE — FULL ACCESS*",
        f"📊 Total: {len(items)} role",
        "",
    ]
    for item in items:
        lines.append(f"• {item['role_code']} · {item['role_name']}")
        lines.append("  Full access: ya")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 7.6 — inactive
# ============================================================
def inactive(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *LAPORAN ROLE — NONAKTIF*",
        f"📊 Total: {len(items)} role",
        "",
    ]
    for item in items:
        lines.append(f"• {item['role_code']} · {item['role_name']}")
        lines.append(
            f"  Full access: {'ya' if item.get('full_access') else 'tidak'}"
        )
        lines.append("  Status: NONAKTIF")
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# 7.7 — search
# ============================================================
def search(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *HASIL PENCARIAN ROLE*",
        f"🔍 Kata kunci: \"{data.get('query') or ''}\"",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(f"{i}. {item['role_code']} · {item['role_name']}")
        lines.append(
            f"   Full access: {'ya' if item.get('full_access') else 'tidak'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R1 — summary  (angka di-pad dinamis agar sejajar, sesuai spec)
# ============================================================
def summary(data: dict) -> dict[str, Any]:
    total_role = int(data.get("total_role", 0))
    role_aktif = int(data.get("role_aktif", 0))
    role_nonaktif = int(data.get("role_nonaktif", 0))
    full_access_n = int(data.get("full_access", 0))
    total_user_n = int(data.get("total_user", 0))

    w_role = _pad_width([total_role, role_aktif, role_nonaktif])
    w_user = _pad_width([full_access_n, total_user_n])

    lines = [
        "🔐 *RINGKASAN ROLE*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
        f"👤 Total Role       : {total_role:>{w_role}}",
        f"✅ Role Aktif       : {role_aktif:>{w_role}}",
        f"⛔ Role Nonaktif    : {role_nonaktif:>{w_role}}",
        _SEP,
        f"🔑 Full Access      : {full_access_n:>{w_user}} role",
        f"👥 Total User       : {total_user_n:>{w_user}} user",
        _SEP,
        "📊 Top 3 Role dengan User Terbanyak:",
    ]
    for i, item in enumerate(data.get("top_roles") or [], 1):
        lines.append(
            f"   {i}. *{item['role_code']} · {item['role_name']}* · "
            f"{item.get('user_count', 0)} user"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R2 — top_user
# ============================================================
def top_user(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *TOP ROLE DENGAN USER TERBANYAK*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']} · {item['role_name']}* · "
            f"{item.get('user_count', 0)} user"
        )
    lines += [
        _SEP,
        f"📈 Total Top {len(items)}: {data.get('total_user_top', 0)} user",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R3 — top_permission
# ============================================================
def top_permission(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *TOP ROLE DENGAN PERMISSION TERBANYAK*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']} · {item['role_name']}* · "
            f"{item.get('permission_count', 0)} permission"
        )
    lines.append(_SEP)
    full_access_roles = data.get("full_access_roles") or []
    if full_access_roles:
        names = _join_with_dan(list(full_access_roles))
        lines.append(f"ℹ️ {names} punya Full Access (semua permission).")
    else:
        lines.append(
            "ℹ️ Role dengan Full Access otomatis punya semua permission."
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R4 — detail_with_perms   [FIX] hapus 1 spasi sebelum "·"
# ============================================================
def detail_with_permissions(data: dict) -> dict[str, Any]:
    lines = [
        f"📋 *DETAIL ROLE — {data.get('role_name') or '-'}*",
        f"🆔 Kode          : {data.get('role_code') or '-'}",
        f"📊 Status        : {data.get('status') or '-'}",
        f"🔑 Full Access   : {'ya' if data.get('full_access') else 'tidak'}",
    ]
    if data.get("full_access"):
        lines.append("📋 Permission    : SEMUA (full access)")
    else:
        lines.append(
            f"📋 Permission    : {data.get('permission_count', 0)} permission"
        )
    lines.append(f"👥 Jumlah User   : {data.get('user_count', 0)}")
    if data.get("description"):
        lines.append(f"✏️ Deskripsi     : {data['description']}")
    lines.append(_SEP)
    modules = data.get("modules") or []
    if modules:
        lines.append("📋 *Rincian Permission per Module*:")
        for mod in modules:
            lines.append("")
            lines.append(f"*{mod['module']}* ({len(mod['permissions'])})")
            for perm in mod["permissions"]:
                # action left-align width 8, lalu "· " TANPA spasi ekstra
                lines.append(f"• {perm['action']:<8}· {perm['code']}")
            lines.append("┈" * 16)
        remaining = int(data.get("remaining_permissions") or 0)
        if remaining > 0:
            lines.append("")
            lines.append(f"… dan {remaining} permission lain.")
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# R5 — users_by_role
# ============================================================
def users_by_role(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        f"🔐 *USER ROLE — {data.get('role_name') or '-'}*",
        f"🆔 Kode  : {data.get('role_code') or '-'}",
        f"📊 Total : {len(items)} user",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item.get('nama') or '-'}* ({item.get('user_id') or '-'}) · "
            f"{item.get('status') or '-'} · jabatan: {item.get('jabatan') or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R6 — empty_roles
# ============================================================
def empty_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE TANPA USER*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for item in items:
        lines += [
            f"📎 *{item['role_code']} · {item.get('role_name') or '-'}*",
            f"🆔 Kode        : {item.get('role_code') or '-'}",
            f"📊 Status      : {item.get('status') or '-'}",
            f"👥 Jumlah User : {item.get('user_count', 0)}",
            _SEP,
        ]
    lines += [
        "ℹ️ Role ini belum dipakai oleh user manapun.",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R7 — without_permission
# ============================================================
def without_permission(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE TANPA PERMISSION*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']} · {item.get('role_name') or '-'}* · "
            f"{item.get('permission_count', 0)} permission"
        )
    lines += [
        _SEP,
        "ℹ️ Lengkapi permission bila role akan diaktifkan.",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R8 — by_module
# ============================================================
def by_module(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        f"🔐 *ROLE PER MODULE — {data.get('module') or '-'}*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']} · {item.get('role_name') or '-'}*"
        )
        lines.append(
            f"   • {', '.join(item.get('actions') or []) or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R9 — new_roles
# ============================================================
def new_roles(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE BARU*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item['role_code']} · {item.get('role_name') or '-'} · "
            f"{format_date(item.get('created_at'))}"
        )
    lines += [
        _SEP,
        f"📈 Total: {len(items)} role baru",
        _SEP,
    ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R10 — by_status
# ============================================================
def by_status(data: dict) -> dict[str, Any]:
    status = str(data.get("status") or "").upper()
    items = data.get("items") or []
    lines = [
        f"🔐 *ROLE {status}*",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        full = "ya" if item.get("full_access") else "tidak"
        lines.append(
            f"{i}. {item['role_code']} · {item.get('role_name') or '-'} · "
            f"Full access: {full}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R11 — audit_role
# ============================================================
def audit_role(data: dict) -> dict[str, Any]:
    lines = [
        f"🔐 *AUDIT ROLE — {data.get('role_name') or '-'}*",
        f"🆔 Kode  : {data.get('role_code') or '-'}",
        f"📅 Periode: s/d {data.get('periode_label') or '-'}",
        _SEP,
    ]
    history = data.get("history") or []
    if not history:
        lines += ["📭 Belum ada riwayat perubahan.", _SEP]
        return {"status": "SUCCESS", "message": "\n".join(lines)}
    lines.append("📝 Riwayat Perubahan:")
    for i, item in enumerate(history, 1):
        lines.append(
            f"   {i}. {format_date(item.get('tanggal'))} · "
            f"{item.get('action') or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R12 — compare_periods  (label & angka di-pad dinamis)
# ============================================================
def compare_periods(data: dict) -> dict[str, Any]:
    this_label = str(data.get("this_label") or "")
    last_label = str(data.get("last_label") or "")
    label_w = max(len(this_label), len(last_label))

    this_total = int(data.get("this_total", 0))
    this_aktif = int(data.get("this_aktif", 0))
    this_nonaktif = int(data.get("this_nonaktif", 0))
    last_total = int(data.get("last_total", 0))
    last_aktif = int(data.get("last_aktif", 0))
    last_nonaktif = int(data.get("last_nonaktif", 0))

    w_total = _pad_width([this_total, last_total])
    w_aktif = _pad_width([this_aktif, last_aktif])
    w_nonaktif = _pad_width([this_nonaktif, last_nonaktif])

    this_line = (
        f"{this_label:<{label_w}} : "
        f"{this_total:>{w_total}} role "
        f"({this_aktif:>{w_aktif}} aktif · "
        f"{this_nonaktif:>{w_nonaktif}} nonaktif)"
    )
    last_line = (
        f"{last_label:<{label_w}} : "
        f"{last_total:>{w_total}} role "
        f"({last_aktif:>{w_aktif}} aktif · "
        f"{last_nonaktif:>{w_nonaktif}} nonaktif)"
    )

    return {
        "status": "SUCCESS",
        "message": "\n".join([
            "🔐 *PERBANDINGAN ROLE*",
            f"📅 {this_label} vs {last_label}",
            _SEP,
            this_line,
            last_line,
            _SEP,
            f"📈 Selisih Role : {data.get('sign', '')}"
            f"{data.get('diff', 0)} ({data.get('sign', '')}"
            f"{data.get('pct', 0.0):.1f}%)",
            f"📊 Status       : {data.get('status') or '-'}",
            _SEP,
        ]),
    }


# ============================================================
# R13 — multi_role_users
# ============================================================
def multi_role_users(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *USER DENGAN MULTI-ROLE*",
        f"📊 Total: {len(items)} user",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item.get('nama') or '-'}* ({item.get('user_id') or '-'}) · "
            f"{len(item.get('roles') or [])} role"
        )
        for r in item.get("roles") or []:
            primary = " (primary)" if r.get("is_primary") else ""
            lines.append(f"   • {r['role_code']} · {r['role_name']}{primary}")
        lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}


# ============================================================
# R14 — export (pesan saja; endpoint HTTP terpisah)
# ============================================================
def export_message(data: dict) -> dict[str, Any]:
    fmt = str(data.get("format") or "excel").upper()
    return {
        "status": "SUCCESS",
        "message": "\n".join([
            f"📥 *DOWNLOAD {fmt} ROLE*",
            f"📅 Periode : {data.get('periode_label') or 'Semua'}",
            f"🧾 Jumlah  : {data.get('total', 0)} role",
            _SEP,
            f"🔗 Link    : {data.get('download_url') or '-'}",
            _SEP,
            "ℹ️ Kolom: role_id, role_code, role_name, description, status,",
            "          full_access, jumlah_user, jumlah_permission",
        ]),
    }


# ============================================================
# R15 — send_recap
# ============================================================
def send_recap(data: dict) -> dict[str, Any]:
    if data.get("recipient"):
        return {
            "status": "SUCCESS",
            "message": f"✅ Rekap role dikirim ke admin security "
                       f"({data['recipient']}).",
        }
    return {
        "status": "SUCCESS",
        "message": "\n".join([
            "🔐 *REKAP ROLE*",
            f"📅 {data.get('tanggal') or '-'}",
            _SEP,
            "📭 Tidak ada data role untuk dikirim.",
            _SEP,
        ]),
    }


# ============================================================
# R16 — by_permission
# ============================================================
def by_permission(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        f"🔐 *ROLE DENGAN PERMISSION {data.get('permission_code') or '-'}*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        f"📊 Total: {len(items)} role",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. *{item['role_code']} · {item.get('role_name') or '-'}*"
        )
        lines.append(f"   👥 {item.get('user_count', 0)} user")
    lines.append(_SEP)
    full_access_roles = data.get("full_access_roles") or []
    if full_access_roles:
        names = ", ".join(full_access_roles)
        lines.append(f"ℹ️ Role dengan Full Access ({names}) otomatis")
        lines.append("   punya permission ini.")
    else:
        lines.append(
            "ℹ️ Role dengan Full Access otomatis punya permission ini."
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R17 — with_jabatan
# ============================================================
def with_jabatan(data: dict) -> dict[str, Any]:
    items = data.get("items") or []
    lines = [
        "🔐 *ROLE & JABATAN*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
    ]
    for i, item in enumerate(items, 1):
        lines.append(
            f"{i}. {item['role_code']} · {item.get('role_name') or '-'}"
        )
        lines.append(
            f"   Jabatan: {', '.join(item.get('jabatan') or []) or '-'}"
        )
    lines.append(_SEP)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


# ============================================================
# R18 — validate  (pemisah antar-seksi = _SEP_FULL sesuai spec)
# ============================================================
def validate(data: dict) -> dict[str, Any]:
    lines = [
        "🔐 *VALIDASI ROLE*",
        f"📅 Snapshot: {data.get('snapshot') or '-'}",
        _SEP,
        f"✅ Role Aktif tanpa user   : {data.get('role_tanpa_user', 0)}",
    ]
    role_tanpa_perm = data.get("role_tanpa_perm") or []
    if role_tanpa_perm:
        lines.append(f"⚠️ Role Aktif tanpa perm   : {len(role_tanpa_perm)}")
        for r in role_tanpa_perm:
            lines.append(f"   • {r['role_code']} · {r.get('role_name') or '-'}")
    else:
        lines.append("✅ Role Aktif tanpa perm   : 0")
    lines += [
        _SEP_FULL,
        f"✅ User tanpa role         : {data.get('user_tanpa_role', 0)}",
        f"✅ Role tanpa kode         : {data.get('role_tanpa_kode', 0)}",
        _SEP,
    ]
    if role_tanpa_perm:
        lines += [
            "📌 Periksa kembali role tanpa permission aktif.",
            _SEP,
        ]
    return {"status": "SUCCESS", "message": "\n".join(lines)}


__all__ = [
    "list_roles", "empty", "detail", "full_access", "inactive", "search",
    "summary", "top_user", "top_permission", "detail_with_permissions",
    "users_by_role", "empty_roles", "without_permission", "by_module",
    "new_roles", "by_status", "audit_role", "compare_periods",
    "multi_role_users", "export_message", "send_recap", "by_permission",
    "with_jabatan", "validate",
]