# /home/nitesane98/Documents/Sistadim-ERP/src/whatsapp/entity_recommendations.py
"""Rekomendasi entity per operasi — berdasarkan data backend.

Data-driven dari:
  - `src/whatsapp/command_handler.py::_show_*_menu` (menu live).
  - `api/routes/*.py` (endpoint yang benar-benar terpasang).
  - `src/repositories/postgresql_crud.py::_ENTITY_REGISTRY` (tabel fisik).
  - Business rule: HTTP 409 (RULE 07/08), derived entity (ValueError),
    Invoice Gate, workflow DRAFT→POSTED.

Format keluaran menyelaraskan gaya `src/ui/response_format.py`:
  header emoji+judul, pemisah `SEPARATOR_LIGHT`, item bernomor.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.ui import SEPARATOR_LIGHT
from src.ui.emojis import ACTION_PROMPT


# ============================================================
# Model
# ============================================================
@dataclass(frozen=True)
class OperationSupport:
    supported: bool
    mode: str         
    note: str = ""


@dataclass(frozen=True)
class EntityCapability:
    key: str        
    label: str
    emoji: str
    source: str        # "A" | "B" | "C" | "derived"
    supports: dict[str, OperationSupport] = field(default_factory=dict)

    def note_for(self, operation: str) -> str:
        op = self.supports.get(operation.upper())
        return op.note if op else ""


# ============================================================
# Registry — SATU-SATUNYA sumber kebenaran rekomendasi
# ============================================================
# Urutan mengikuti `CrudService.ENTITY_SPECS` untuk kompatibilitas nomor.
# ============================================================
_REGISTRY: dict[str, EntityCapability] = {
    # ---------------- Security / RBAC (schema security.*) --------------
    "USERS": EntityCapability(
        key="USERS", label="User", emoji="👤", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "POST /users/"),
            "READ":   OperationSupport(True, "CRUD", "GET /users/ atau /users/{id}"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /users/{user_id}"),
            "DELETE": OperationSupport(True, "CRUD",
                "DELETE /users/{user_id} — soft-disable (status NONAKTIF)"),
        },
    ),
    "ROLES": EntityCapability(
        key="ROLES", label="Role", emoji="🛡️", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "RoleService.create_role"),
            "READ":   OperationSupport(True, "CRUD", "RoleService.list_roles"),
            "UPDATE": OperationSupport(True, "CRUD", "RoleService.update_role"),
            "DELETE": OperationSupport(True, "CRUD", "RoleService.delete_role"),
        },
    ),
    "PERMISSIONS": EntityCapability(
        key="PERMISSIONS", label="Permission", emoji="🛡️", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "PermissionService.create_permission"),
            "READ":   OperationSupport(True, "CRUD", "PermissionService.list_permissions"),
            "UPDATE": OperationSupport(True, "CRUD", "PermissionService.update_permission"),
            "DELETE": OperationSupport(True, "CRUD", "PermissionService.delete_permission"),
        },
    ),
    "USER_ROLES": EntityCapability(
        key="USER_ROLES", label="User Role", emoji="🛡️", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "UserRoleRepository.create"),
            "READ":   OperationSupport(True, "CRUD", "UserRoleRepository.get_by_user"),
            "UPDATE": OperationSupport(True, "CRUD", "UserRoleRepository.update"),
            "DELETE": OperationSupport(True, "CRUD", "UserRoleRepository.delete"),
        },
    ),
    "USER_SCOPES": EntityCapability(
        key="USER_SCOPES", label="User Scope", emoji="🛡️", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "UserScopeRepository.create"),
            "READ":   OperationSupport(True, "CRUD", "UserScopeRepository.get_by_user"),
            "UPDATE": OperationSupport(True, "CRUD", "UserScopeRepository.update"),
            "DELETE": OperationSupport(True, "CRUD", "UserScopeRepository.delete"),
        },
    ),
    # ---------------- Master data (kategori/satuan) --------------------
    "CATEGORIES": EntityCapability(
        key="CATEGORIES", label="Kategori", emoji="📂", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD",
                "POST /categories/ — butuh env CHATBOT_CATEGORY_WORKSHEET"),
            "READ":   OperationSupport(True, "CRUD", "GET /categories/"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /categories/{id}"),
            "DELETE": OperationSupport(True, "CRUD", "DELETE /categories/{id}"),
        },
    ),
    "UNITS": EntityCapability(
        key="UNITS", label="Satuan", emoji="📐", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD",
                "POST /units/ — butuh env CHATBOT_UNIT_WORKSHEET"),
            "READ":   OperationSupport(True, "CRUD", "GET /units/"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /units/{id}"),
            "DELETE": OperationSupport(True, "CRUD", "DELETE /units/{id}"),
        },
    ),
    # ---------------- Master data turunan (B/C) ------------------------
    "CUSTOMERS": EntityCapability(
        key="CUSTOMERS", label="Customer", emoji="👥", source="B",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "POST /customers/"),
            "READ":   OperationSupport(True, "CRUD", "GET /customers/ atau /customers/{id}"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /customers/{id}"),
            "DELETE": OperationSupport(True, "CRUD",
                "DELETE /customers/{id} — soft (status NONAKTIF)"),
        },
    ),
    "PRODUCTS": EntityCapability(
        key="PRODUCTS", label="Produk", emoji="📦", source="B",
        supports={
            "CREATE": OperationSupport(False, "DERIVED",
                "Katalog dibentuk dari KNOWN_PRODUCTS + label Spreadsheet C"),
            "READ":   OperationSupport(True, "CRUD", "GET /products/"),
            "UPDATE": OperationSupport(False, "DERIVED", "Produk bukan tabel fisik"),
            "DELETE": OperationSupport(False, "DERIVED", "Produk bukan tabel fisik"),
        },
    ),
    # ---------------- Transaksi (schema transaksi.*) -------------------
    "PENJUALAN": EntityCapability(
        key="PENJUALAN", label="Penjualan", emoji="🛒", source="B",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "POST /penjualan/"),
            "READ":   OperationSupport(True, "CRUD", "GET /penjualan/"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /penjualan/{id}"),
            "DELETE": OperationSupport(True, "CRUD", "DELETE /penjualan/{id}"),
        },
    ),
    "INVOICES": EntityCapability(
        key="INVOICES", label="Invoice", emoji="🧾", source="B",
        supports={
            "CREATE": OperationSupport(False, "WORKFLOW",
                "POST /invoice/process — via Invoice Gate"),
            "READ":   OperationSupport(True, "CRUD",
                "GET /invoice/ atau /invoice/{sheet}/{batch}"),
            "UPDATE": OperationSupport(False, "BLOCKED", "PUT /invoice → 409"),
            "DELETE": OperationSupport(False, "BLOCKED",
                "DELETE /invoice → 409 (void/reversal manual)"),
        },
    ),
    "PAYMENTS": EntityCapability(
        key="PAYMENTS", label="Pembayaran", emoji="💳", source="B",
        supports={
            "CREATE": OperationSupport(False, "WORKFLOW",
                "POST /payment/ — record pembayaran ke kolom PEMBAYARAN"),
            "READ":   OperationSupport(True, "CRUD", "GET /payment/"),
            "UPDATE": OperationSupport(False, "BLOCKED", "PUT /payment → 409"),
            "DELETE": OperationSupport(False, "BLOCKED", "DELETE /payment → 409"),
        },
    ),
    "RECEIVABLES": EntityCapability(
        key="RECEIVABLES", label="Penerimaan (Piutang)", emoji="💰", source="derived",
        supports={
            "CREATE": OperationSupport(False, "DERIVED",
                "Diturunkan dari ledger B; tidak dapat dibuat manual"),
            "READ":   OperationSupport(True, "CRUD", "GET /receivable/"),
            "UPDATE": OperationSupport(False, "DERIVED", "Diturunkan dari ledger B"),
            "DELETE": OperationSupport(False, "DERIVED", "Diturunkan dari ledger B"),
        },
    ),
    "COMMISSIONS": EntityCapability(
        key="COMMISSIONS", label="Komisi", emoji="💵", source="B",
        supports={
            "CREATE": OperationSupport(False, "WORKFLOW",
                "POST /commission/{record_id}/pay — pencairan via workflow"),
            "READ":   OperationSupport(True, "CRUD", "GET /commission/"),
            "UPDATE": OperationSupport(False, "BLOCKED", "PUT /commission → 409"),
            "DELETE": OperationSupport(False, "BLOCKED", "DELETE /commission → 409"),
        },
    ),
    # ---------------- Operasional (schema operasional.*) ---------------
    "DELIVERIES": EntityCapability(
        key="DELIVERIES", label="Pengiriman", emoji="🚚", source="C",
        supports={
            "CREATE": OperationSupport(False, "BLOCKED",
                "POST /delivery/ → 409 (RULE 07/08, Spreadsheet C read-only)"),
            "READ":   OperationSupport(True, "CRUD", "GET /delivery/"),
            "UPDATE": OperationSupport(False, "BLOCKED", "PUT /delivery → 409"),
            "DELETE": OperationSupport(False, "BLOCKED", "DELETE /delivery → 409"),
        },
    ),
    "REJECTS": EntityCapability(
        key="REJECTS", label="Riject", emoji="❌", source="C",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "POST /reject/"),
            "READ":   OperationSupport(True, "CRUD", "GET /reject/"),
            "UPDATE": OperationSupport(True, "CRUD", "PUT /reject/{id}"),
            "DELETE": OperationSupport(False, "BLOCKED",
                "DELETE /reject → 409 (gunakan cancel)"),
        },
    ),
    "PRODUCTIONS": EntityCapability(
        key="PRODUCTIONS", label="Produksi", emoji="🏭", source="C",
        supports={
            "CREATE": OperationSupport(False, "WORKFLOW",
                "Workflow DRAFT → APPROVED → POSTED"),
            "READ":   OperationSupport(True, "CRUD", "GET /production/"),
            "UPDATE": OperationSupport(False, "BLOCKED",
                "PUT /production → 409 (workflow status)"),
            "DELETE": OperationSupport(False, "BLOCKED",
                "DELETE /production → 409 (reversal/cancel)"),
        },
    ),
    # ---------------- Audit / log --------------------------------------
    "REQUESTS": EntityCapability(
        key="REQUESTS", label="Request", emoji="📨", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "RequestRepository.create"),
            "READ":   OperationSupport(True, "CRUD", "RequestRepository.all"),
            "UPDATE": OperationSupport(True, "CRUD", "RequestRepository.update"),
            "DELETE": OperationSupport(True, "CRUD", "RequestRepository.delete"),
        },
    ),
    "OUTPUTS": EntityCapability(
        key="OUTPUTS", label="Output", emoji="📤", source="A",
        supports={
            "CREATE": OperationSupport(True, "CRUD", "OutputRepository.create"),
            "READ":   OperationSupport(True, "CRUD", "OutputRepository.all"),
            "UPDATE": OperationSupport(True, "CRUD", "OutputRepository.update"),
            "DELETE": OperationSupport(True, "CRUD", "OutputRepository.delete"),
        },
    ),
}


# ============================================================
# Public API — rekomendasi (filter)
# ============================================================
def recommend_for(operation: str) -> list[EntityCapability]:
    """Daftar entity yang MENDukung operasi tertentu (mode apa pun)."""
    op = str(operation or "").strip().upper()
    return [
        cap for cap in _REGISTRY.values()
        if cap.supports.get(op) and cap.supports[op].supported
    ]


def recommend_crud_for(operation: str) -> list[EntityCapability]:
    """Daftar entity yang mendukung operasi tsb dengan mode CRUD (bukan workflow)."""
    op = str(operation or "").strip().upper()
    return [
        cap for cap in _REGISTRY.values()
        if cap.supports.get(op)
        and cap.supports[op].supported
        and cap.supports[op].mode == "CRUD"
    ]


def blocked_for(operation: str) -> list[EntityCapability]:
    """Daftar entity yang operasinya diblokir / butuh workflow."""
    op = str(operation or "").strip().upper()
    return [
        cap for cap in _REGISTRY.values()
        if cap.supports.get(op) and not cap.supports[op].supported
    ]


def get(key: str) -> EntityCapability | None:
    return _REGISTRY.get(str(key or "").strip().upper())


# ============================================================
# Format untuk WhatsApp
# ============================================================
def _fmt_item(idx: int, cap: EntityCapability, op: str, note_override: str = "") -> str:
    op_u = op.upper()
    note = note_override or cap.note_for(op_u)
    line = f"{idx}. {cap.emoji} {cap.label}"
    if note:
        line += f"\n   └ _{note}_"
    return line


def _fmt_header(emoji: str, title: str, subtitle: str) -> list[str]:
    return [f"{emoji} *{title}*", SEPARATOR_LIGHT, subtitle, ""]


# ---------------- INPUT / CREATE --------------------------------------
def format_input_menu() -> str:
    """Menu operasional INPUT.

    Data-driven dari `command_handler._show_operasional_menu` +
    `wizards/*`: item di sini = yang benar-benar di-dispatch oleh
    `_handle_operational_menu`. Keterangan backend = mode aktual.
    """
    # Item berikut adalah yang di-dispatch `_handle_operational_menu`.
    # (nomor, emoji, label, keterangan backend)
    items = (
        ("1", "🏭", "Produksi", "Wizard 10 langkah → DRAFT (workflow C)"),
        ("2", "🛒", "Penjualan", "Wizard 7 langkah → ledger B (CRUD)"),
        ("3", "🚚", "Pengiriman", "Wizard 6 langkah → C (read-only; workflow)"),
        ("4", "📹", "Validasi Admin CCTV", "Wizard 2 langkah → POST /delivery/{id}/cctv-verification"),
        ("5", "❌", "Reject", "CRUD → POST /reject/ (langsung ke operasional.riject)"),
        ("6", "🧾", "Pembuatan Invoice", "Invoice Gate → POST /invoice/process"),
        ("7", "💳", "Pembayaran", "Workflow → POST /payment/ (kolom PEMBAYARAN)"),
        ("8", "💰", "Pencairan Komisi", "Workflow → POST /commission/{record_id}/pay"),
    )
    lines = _fmt_header("📥", "INPUT DATA OPERASIONAL",
                        "Berdasarkan backend, item berikut dapat diinput:")
    for num, emoji, label, note in items:
        lines.append(f"{num}. {emoji} {label}")
        lines.append(f"   └ _{note}_")
    lines += [
        "",
        SEPARATOR_LIGHT,
        "0. ◀️ Kembali ke Menu Utama",
        f"{ACTION_PROMPT}nomor 0–8",
    ]
    return "\n".join(lines)


# ---------------- READ / LAPORAN --------------------------------------
def format_read_menu() -> str:
    """Menu LIHAT LAPORAN — 9 item dari `report_menu_items()`.

    Data-driven dari `_handle_data_submenu(action="read_menu")`:
    item 1-7 diarahkan ke report generator kanonik; 8 = audit log; 9 = kelola.
    """
    items = (
        ("1", "🏭", "Laporan Produksi",  "GET /production/{date}/{shift}"),
        ("2", "🛒", "Laporan Penjualan", "GET /penjualan/ (ledger B)"),
        ("3", "🚚", "Laporan Pengiriman","GET /delivery/ (operasional C)"),
        ("4", "🧾", "Laporan Invoice",   "GET /invoice/ atau /invoice/{sheet}/{batch}"),
        ("5", "❌", "Laporan Riject",    "GET /reject/ (operasional.riject)"),
        ("6", "⏰", "Jatuh Tempo",       "GET /invoice/due-today (overdue)"),
        ("7", "💳", "Laporan Pembayaran","GET /payment/ (ledger B)"),
        ("8", "💰", "Laporan Komisi",    "GET /commission/ (ledger B)"),
        ("9", "📋", "Audit Log",         "GET /audit/ (security.audit_log)"),
    )
    lines = _fmt_header("📊", "LIHAT DATA LAPORAN",
                        "Berdasarkan backend, laporan berikut dapat diakses:")
    for num, emoji, label, note in items:
        lines.append(f"{num}. {emoji} {label}")
        lines.append(f"   └ _{note}_")
    lines += [
        "",
        SEPARATOR_LIGHT,
        "0. ◀️ Kembali ke Menu Utama",
        f"{ACTION_PROMPT}nomor 0–9",
    ]
    return "\n".join(lines)


# ---------------- UPDATE / KELOLA -------------------------------------
def format_kelola_menu() -> str:
    """Menu KELOLA DATA (UPDATE).

    Semua 19 entity ditampilkan (tidak mengurangi menu lama); entity
    yang UPDATE-nya didukung backend ditandai ✅; yang read-only/
    workflow ditandai ℹ️ dengan alasan.
    """
    return _format_entity_list(
        emoji="✏️", title="KELOLA DATA (UPDATE)", operation="UPDATE",
        subtitle="✅ = update langsung via CRUD · ℹ️ = read-only / workflow",
    )


# ---------------- DELETE / HAPUS --------------------------------------
def format_hapus_menu() -> str:
    """Menu HAPUS DATA (DELETE)."""
    return _format_entity_list(
        emoji="🗑️", title="HAPUS DATA (DELETE)", operation="DELETE",
        subtitle="✅ = hapus langsung via CRUD · ℹ️ = tidak bisa dihapus",
    )


def _format_entity_list(
    *,
    emoji: str,
    title: str,
    operation: str,
    subtitle: str,
) -> str:
    op = operation.upper()
    lines = _fmt_header(emoji, title, subtitle)

    # Semua 19 entity (tidak di-filter — agar nomor menu tetap sama
    # dengan yang tampil di menu lama). Yang direkomendasikan diberi
    # tanda ✅; yang tidak, tanda ℹ️ + alasan.
    idx = 0
    for cap in _REGISTRY.values():
        idx += 1
        sup = cap.supports.get(op)
        if sup is None:
            continue
        supported = sup.supported
        mark = "✅" if supported else "ℹ️"
        lines.append(f"{idx}. {cap.emoji} {cap.label} {mark}")
        if sup.note:
            lines.append(f"   └ _{sup.note}_")

    lines += [
        "",
        SEPARATOR_LIGHT,
        "0. ◀️ Kembali ke Menu Utama",
        f"{ACTION_PROMPT}nomor sesuai daftar",
    ]
    return "\n".join(lines)


__all__ = [
    "EntityCapability",
    "OperationSupport",
    "recommend_for",
    "recommend_crud_for",
    "blocked_for",
    "get",
    "format_input_menu",
    "format_read_menu",
    "format_kelola_menu",
    "format_hapus_menu",
]