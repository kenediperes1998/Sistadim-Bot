"""Tool executor — deterministic handler per tool (A.5).

Satu-satunya tempat yang tahu "cara eksekusi" tool. Claude hanya
memilih tool + parameter; eksekusi deterministik di sini.

Kontrak keamanan (A.9):
    - `_TOOL_HANDLERS` adalah whitelist literal.
    - `execute()` menolak nama di luar whitelist (tanpa import dinamis).
    - Setiap handler melakukan `handler._authorize()` sebelum side-effect
      (`_dispatch_step_action` sudah authorize di wizard).
"""
from __future__ import annotations

import logging
from typing import Any, Callable

log = logging.getLogger(__name__)

ToolHandler = Callable[[Any, str, str, dict], dict]

_TOOL_HANDLERS: dict[str, ToolHandler] = {}


def register_tool(name: str):
    def decorator(fn: ToolHandler) -> ToolHandler:
        key = str(name or "").strip()
        if not key:
            raise ValueError("Nama tool wajib diisi.")
        if key in _TOOL_HANDLERS:
            raise ValueError(f"Tool '{key}' sudah terdaftar.")
        _TOOL_HANDLERS[key] = fn
        return fn
    return decorator


def _report(
    handler: Any, user_id: str, permission: str,
    report_factory: Callable[[], Any],
    args: dict,
    default_type: str | None = "today",
) -> dict:
    try:
        handler._authorize(user_id, permission)
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    try:
        report = report_factory()
        return report.generate(
            args.get("parameter"),
            args.get("parameter_type") or default_type,
            filters=dict(args.get("filters") or {}),
        )
    except Exception as exc:
        log.exception("tool report gagal")
        return {"status": "ERROR", "message": f"Laporan gagal: {exc}"}


# ---------- Navigasi ----------
@register_tool("menu")
def _menu(handler, sender, user_id, args):
    return handler._show_menu()


@register_tool("help")
def _help(handler, sender, user_id, args):
    return handler._show_help()


@register_tool("logout")
def _logout(handler, sender, user_id, args):
    return handler._handle_logout(sender)


@register_tool("whoami")
def _whoami(handler, sender, user_id, args):
    return handler._handle_whoami(user_id, sender)


# ---------- Laporan (read-only) ----------
@register_tool("laporan_penjualan")
def _penjualan(handler, sender, user_id, args):
    return _report(handler, user_id, "penjualan.read",
                   lambda: handler.penjualan_report, args)

@register_tool("laporan_invoice")
def _laporan_invoice(handler, sender, user_id, args):
    try:
        handler._authorize(user_id, "invoice.read")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    try:
        mode = str(args.get("mode") or "outstanding").strip().lower()
        if mode not in {"outstanding", "due_today", "due_soon"}:
            mode = "outstanding"
        return handler.invoice_report.list_due(
            mode,
            filters=dict(args.get("filters") or {}),
        )
    except Exception as exc:
        return {"status": "ERROR", "message": f"Gagal: {exc}"}

@register_tool("laporan_pengiriman")
def _pengiriman(handler, sender, user_id, args):
    return _report(handler, user_id, "pengiriman.read",
                   lambda: handler.delivery_report, args)


@register_tool("laporan_produksi")
def _produksi(handler, sender, user_id, args):
    return _report(handler, user_id, "produksi.read",
                   lambda: handler.production_report, args)


@register_tool("laporan_piutang")
def _piutang(handler, sender, user_id, args):
    return _report(handler, user_id, "invoice.read",
                   lambda: handler.piutang_report, args)


@register_tool("laporan_komisi")
def _komisi(handler, sender, user_id, args):
    return _report(handler, user_id, "komisi.read",
                   lambda: handler.komisi_report, args)


@register_tool("laporan_pembayaran")
def _pembayaran(handler, sender, user_id, args):
    return _report(handler, user_id, "pembayaran.read",
                   lambda: handler.pembayaran_report, args)


@register_tool("laporan_riject")
def _riject(handler, sender, user_id, args):
    return _report(handler, user_id, "riject.read",
                   lambda: handler.riject_report, args)


@register_tool("laporan_cctv")
def _cctv(handler, sender, user_id, args):
    return _report(handler, user_id, "pengiriman.verify",
                   lambda: handler.cctv_report, args)


@register_tool("laporan_penagihan")
def _penagihan(handler, sender, user_id, args):
    return _report(handler, user_id, "invoice.read",
                   lambda: handler.penagihan_report, args)


@register_tool("laporan_keterangan_agen")
def _keterangan_agen(handler, sender, user_id, args):
    return _report(handler, user_id, "invoice.read",
                   lambda: handler.keterangan_agen_report, args)


@register_tool("laporan_audit")
def _audit(handler, sender, user_id, args):
    try:
        handler._authorize(user_id, "audit_log.read")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    try:
        from src.services.audit_service import AuditService
        records = AuditService().list(limit=20)
    except Exception as exc:
        return {"status": "ERROR", "message": f"Audit gagal: {exc}"}
    if not records:
        from src.ui import empty_state
        return {"status": "SUCCESS",
                "message": empty_state("Audit log masih kosong.")}
    from src.ui import SEPARATOR_LIGHT
    lines = [
        f"📋 *AUDIT LOG* (menampilkan {len(records)} entri terbaru)",
        SEPARATOR_LIGHT, "",
    ]
    for r in records[-20:]:
        lines.append(
            f"• {str(r.get('timestamp', '-'))[:19]} · "
            f"{r.get('action', '-')} · "
            f"{r.get('entity_type', '-')}/{r.get('entity_id', '-')} "
            f"(actor={r.get('user_id', '-')})"
        )
    lines.append(SEPARATOR_LIGHT)
    return {"status": "SUCCESS", "message": "\n".join(lines)}


@register_tool("invoice_jatuh_tempo")
def _invoice_jatuh_tempo(handler, sender, user_id, args):
    try:
        handler._authorize(user_id, "invoice.read")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    mode = str(args.get("mode") or "due_soon").strip().lower()
    filters = dict(args.get("filters") or {})
    filters.setdefault("due", True)
    try:
        report = handler.invoice_report
        if mode == "overdue":
            return report.overdue_only()
        if mode == "due_today":
            return report.due_today()
        return report.generate(
            args.get("parameter"),
            args.get("parameter_type") or "due_soon",
            filters=filters,
        )
    except Exception as exc:
        log.exception("invoice_jatuh_tempo gagal")
        return {"status": "ERROR", "message": f"Gagal: {exc}"}


@register_tool("invoice_outstanding")
def _invoice_outstanding(handler, sender, user_id, args):
    try:
        handler._authorize(user_id, "invoice.read")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    try:
        return handler.invoice_report.list_due(
            "outstanding", filters=dict(args.get("filters") or {}),
        )
    except Exception as exc:
        return {"status": "ERROR", "message": f"Gagal: {exc}"}


@register_tool("invoice_find")
def _invoice_find(handler, sender, user_id, args):
    try:
        handler._authorize(user_id, "invoice.read")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": str(exc)}
    query = str(args.get("query") or "").strip()
    if not query:
        return {"status": "ERROR", "message": "query wajib diisi"}
    try:
        return handler.invoice_report.find_invoice(query)
    except Exception as exc:
        return {"status": "ERROR", "message": f"Gagal: {exc}"}


@register_tool("list_belum_pembayaran")
def _list_belum_pembayaran(handler, sender, user_id, args):
    return _report(handler, user_id, "pembayaran.read",
                   lambda: handler.penerimaan_report, args,
                   default_type=None)

@register_tool("input_produksi")
def _input_produksi(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "input_produksi", None)

@register_tool("input_penjualan")
def _input_penjualan(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "input_penjualan", None)

@register_tool("input_pengiriman")
def _input_pengiriman(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "input_pengiriman", None)

@register_tool("input_pembayaran")
def _input_pembayaran(handler, sender, user_id, args):
    from src.whatsapp.wizards.pembayaran import try_execute_one_shot
    raw = str(args.get("raw_text") or "")
    if raw:
        result = try_execute_one_shot(handler, sender, user_id, raw)
        if result is not None:
            return result
    return handler._dispatch_step_action(sender, "input_pembayaran", None)

@register_tool("input_komisi")
def _input_komisi(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "pencairan_komisi", None)

@register_tool("input_invoice")
def _input_invoice(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "pembuatan_invoice", None)

@register_tool("input_riject")
def _input_riject(handler, sender, user_id, args):
    from src.whatsapp.flows import start_generic_crud_flow
    return start_generic_crud_flow(
        handler, sender, user_id, "CREATE", "reject",
    )

@register_tool("validasi_cctv")
def _validasi_cctv(handler, sender, user_id, args):
    return handler._dispatch_step_action(sender, "validasi_cctv", None)


class ToolExecutor:
    def __init__(self, handler: Any):
        self.handler = handler

    def available_tools(self) -> list[str]:
        return sorted(_TOOL_HANDLERS.keys())

    def execute(
        self, name: str, *,
        sender: str, user_id: str, args: dict | None = None,
    ) -> dict:
        key = str(name or "").strip()
        fn = _TOOL_HANDLERS.get(key)
        if fn is None:
            log.warning("Tool '%s' tidak ada di whitelist", key)
            return {"status": "UNKNOWN_TOOL",
                    "message": f"Tool tidak dikenal: {key!r}"}
        try:
            result = fn(self.handler, sender, user_id, dict(args or {}))
            if not isinstance(result, dict):
                return {"status": "ERROR",
                        "message": f"Tool '{key}' tidak mengembalikan dict"}
            return result
        except PermissionError as exc:
            return {"status": "ACCESS_DENIED", "message": str(exc)}
        except Exception as exc:
            log.exception("tool '%s' gagal", key)
            return {"status": "ERROR", "message": str(exc)}

__all__ = ["ToolExecutor", "register_tool"]