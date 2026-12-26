"""Wizard Input Pembayaran — tanggal-based + ONE-SHOT parser.

[ONE-SHOT-PAYMENT] Parsing kalimat perintah pembayaran satu-baris
didelegasikan ke `query_filter.parse_payment_one_shot()` — sesuai
prinsip [FIX-CENTRAL-QUERY-FILTER]:
    - Parsing PURE → `src.services.query_filter` (sentralisasi).
    - Application logic (I/O) → wizard.

Fungsi `try_execute_one_shot()` memanggil parser, lalu:
  1. Resolve `agen_hint` ke nama sheet via `InvoiceService.list_sheets()`.
  2. Cari baris via (sheet, tanggal, [customer]).
  3. Eksekusi `PaymentService.record_payment_by_id()`.

Fallback wizard 3-langkah TETAP dipertahankan untuk:
  - "input pembayaran" tanpa argumen → wizard start
  - field tidak lengkap → wizard step-by-step

Backend `record_payment_by_id` (unchanged, sudah diimplementasi pada
iterasi sebelumnya):
  → UPDATE staging_master.pembayaran
  → INSERT sync.outbox (target='pembayaran_column_J')
  → TunnelingService push HANYA sel J.

"""
from __future__ import annotations

from decimal import Decimal

from src.services import query_filter as qf
from src.services.derivasi import parse_date_loose
from src.services.invoice_service import InvoiceService
from src.services.pembayaran_service import PaymentService
from src.ui import (
    ERR, MENU_PROMPT_KEMBALI, SEPARATOR_LIGHT, format_idr,
)
from src.whatsapp.wizards.base import WizardSpec, register_wizard


# ============================================================================
# ONE-SHOT EXECUTION
# ============================================================================
def _resolve_sheet(
    agen_hint: str, all_sheets: list[str],
) -> tuple[str | None, str | None]:
    target = str(agen_hint or "").strip().lower()
    if not target:
        return None, "nama agen kosong"

    exact = [s for s in all_sheets if s.lower() == target]
    if len(exact) == 1:
        return exact[0], None

    partial = [s for s in all_sheets if target in s.lower()]
    if len(partial) == 1:
        return partial[0], None
    if len(partial) > 1:
        return None, (
            f"Agen '{agen_hint}' ambigu — kandidat: "
            f"{', '.join(sorted(partial))}. "
            "Sebutkan nama lebih spesifik."
        )
    return None, f"Agen '{agen_hint}' tidak ditemukan di ledger B."


def try_execute_one_shot(
    handler, sender: str, user_id: str, raw: str,
) -> dict | None:
    text = str(raw or "").strip()
    if not text:
        return None

    # ---- Parsing (delegasi ke query_filter) ----
    parsed = qf.parse_payment_one_shot(text)
    if parsed is None:
        return None

    agen_hint = parsed["agen"]
    customer_hint = parsed["customer"]
    tanggal_norm = parsed["tanggal_date"]
    tanggal_raw = parsed["tanggal"]
    amount = parsed["amount"]

    # ---- Resolve sheet ----
    try:
        all_sheets = InvoiceService().list_sheets()
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "ERROR",
            "message": f"{ERR}Ledger Spreadsheet B tidak dapat diakses: {exc}",
        }

    sheet, err = _resolve_sheet(agen_hint, all_sheets)
    if sheet is None:
        return {"status": "ERROR", "message": f"{ERR}{err}"}

    # ---- Authorize ----
    try:
        handler._authorize(user_id, "pembayaran.create")
    except PermissionError as exc:
        return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "ERROR", "message": f"{ERR}Authorize gagal: {exc}"}

    # ---- Resolve rows ----
    service = PaymentService()
    try:
        rows = service._find_rows(sheet, tanggal_norm, customer_hint)
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "ERROR",
            "message": f"{ERR}Gagal membaca transaksi: {exc}",
        }

    if not rows:
        suffix = f" customer=`{customer_hint}`" if customer_hint else ""
        return {
            "status": "ERROR",
            "message": (
                f"{ERR}Tidak ada transaksi untuk sheet=`{sheet}` "
                f"tanggal={tanggal_norm.strftime('%d-%m-%Y')}{suffix}."
            ),
        }

    if len(rows) > 1 and not customer_hint:
        candidates = sorted({str(r["nama_customer"]) for r in rows})
        example = candidates[0] if candidates else "customer"
        retry = (
            f"pembayaran masuk agen {agen_hint} "
            f"customer {example} {tanggal_raw} sebesar Rp. "
            f"{int(amount):,}".replace(",", ".")
        )
        return {
            "status": "PROMPT",
            "message": (
                f"⚠️ Ditemukan {len(rows)} transaksi pada tanggal tsb "
                f"(customer: {candidates}).\n\n"
                "Ulangi dengan menyertakan customer, contoh:\n"
                f"  `{retry}`"
            ),
        }

    target = max(rows, key=lambda r: int(r["master_id"]))
    master_id = int(target["master_id"])

    # ---- Execute ----
    try:
        result = service.record_payment_by_id(
            sheet=sheet,
            master_id=master_id,
            amount=Decimal(str(amount)),
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "ERROR",
            "message": f"{ERR}Gagal mencatat pembayaran: {exc}",
        }

    try:
        if handler.context_manager.get(sender):
            handler.context_manager.clear(sender)
    except Exception:  # noqa: BLE001
        pass

    return {
        "status": "SUCCESS",
        "message": (
            "✅ *Pembayaran tercatat.*\n"
            f"{SEPARATOR_LIGHT}\n\n"
            f"📋 Sheet    : {sheet}\n"
            f"📅 Tanggal  : {tanggal_norm.strftime('%d-%m-%Y')}\n"
            f"👤 Customer : {result.get('nama_customer') or '-'}\n"
            f"💰 Jumlah   : {format_idr(amount)}\n"
            f"💵 Total    : {format_idr(result.get('payment', 0))}\n\n"
            "Data tersimpan di PostgreSQL "
            "(`transaksi.staging_master.pembayaran`). "
            "Push ke kolom J Spreadsheet B akan dijalankan oleh "
            f"{MENU_PROMPT_KEMBALI}"
        ),
    }


# ============================================================================
# WIZARD STEP-BY-STEP (FALLBACK — tidak berubah selain [FIX-B3])
# ============================================================================
def _start(handler, sender: str, user_id: str) -> dict:
    handler._authorize(user_id, "pembayaran.create")
    handler.context_manager.set(
        sender,
        {
            "action": "input_pembayaran",
            "step": 1,
            "data": {},
            "user_id": user_id,
        },
    )
    return {
        "status": "PROMPT",
        "message": (
            "📝 *Input Pembayaran - Langkah 1/3*\n"
            f"{SEPARATOR_LIGHT}\n\n"
            "Masukkan *Nama Sheet/Agen*.\n"
            "Contoh: CITRA\n\n"
            "Ketik *batal* untuk membatalkan."
        ),
    }


def _step(handler, sender: str, text: str, context: dict) -> dict:
    step = context.get("step", 1)
    data = context.setdefault("data", {})
    value = str(text or "").strip()
    if not value:
        return {
            "status": "ERROR",
            "message": f"{ERR}Input tidak boleh kosong.",
        }

    # ---------------- Step 1: sheet/agen ----------------
    if step == 1:
        try:
            all_sheets = InvoiceService().list_sheets()
        except Exception as exc:  # noqa: BLE001
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Ledger Spreadsheet B tidak dapat diakses: {exc}"
                ),
            }

        canonical_sheet, resolve_err = _resolve_sheet(value, all_sheets)
        if canonical_sheet is None:
            return {
                "status": "ERROR",
                "message": f"{ERR}{resolve_err}",
            }

        data["sheet"] = canonical_sheet
        context["step"] = 2
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                f"✅ Sheet: {canonical_sheet}\n\n"
                "📝 *Langkah 2/3 - Tanggal Transaksi*\n"
                "Masukkan *tanggal* (DD-MM-YYYY).\n"
                "Contoh: 15-01-2026"
            ),
        }

    # ---------------- Step 2: tanggal (disambiguasi) ----------------
    if step == 2:
        tanggal_norm = parse_date_loose(value)
        if tanggal_norm is None:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Format tanggal tidak valid. Gunakan DD-MM-YYYY."
                ),
            }
        data["tanggal"] = tanggal_norm

        try:
            service = PaymentService()
            rows = service._find_rows(
                data["sheet"], tanggal_norm, None,
            )
        except Exception as exc:  # noqa: BLE001
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}Gagal cek transaksi: {exc}",
            }

        if not rows:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Tidak ada transaksi untuk sheet="
                    f"{data['sheet']} tanggal="
                    f"{tanggal_norm.strftime('%d-%m-%Y')}."
                ),
            }

        context["matching_rows"] = [
            {
                "master_id": int(r["master_id"]),
                "nama_customer": str(r["nama_customer"] or ""),
            }
            for r in rows
        ]

        if len(rows) == 1:
            context["selected_master_id"] = int(rows[0]["master_id"])
            context["step"] = 3
            handler.context_manager.set(sender, context)
            return {
                "status": "PROMPT",
                "message": (
                    "📝 *Langkah 3/3 - Jumlah Pembayaran*\n"
                    "Masukkan jumlah (Rp).\n"
                    "Contoh: 500000"
                ),
            }

        customers = sorted({
            str(r["nama_customer"] or "") for r in rows
        })
        context["step"] = 2.5
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                f"⚠️ Ditemukan *{len(rows)} transaksi* pada tanggal tsb:\n"
                + "\n".join(f"- {c}" for c in customers)
                + "\n\n📝 *Langkah 2b - Pilih Customer* "
                "(ketik nama persis)."
            ),
        }

    # ---------------- Step 2b (kondisional): customer ----------------
    if step == 2.5:
        target = value.strip().lower()
        candidates = [
            r for r in context.get("matching_rows", [])
            if str(r["nama_customer"]).strip().lower() == target
        ]
        if not candidates:
            return {
                "status": "ERROR",
                "message": (
                    f"{ERR}Customer tidak ditemukan. Coba lagi persis."
                ),
            }
        context["selected_master_id"] = int(
            max(candidates, key=lambda r: r["master_id"])["master_id"]
        )
        context["step"] = 3
        handler.context_manager.set(sender, context)
        return {
            "status": "PROMPT",
            "message": (
                "📝 *Langkah 3/3 - Jumlah Pembayaran*\n"
                "Masukkan jumlah (Rp)."
            ),
        }

    # ---------------- Step 3: amount ----------------
    if step == 3:
        parsed_amount = qf.to_number(value)
        if parsed_amount is None or float(parsed_amount) <= 0:
            return {
                "status": "ERROR",
                "message": f"{ERR}Jumlah harus angka > 0.",
            }
        amount = float(parsed_amount)

        try:
            handler._authorize(
                context.get("user_id") or handler._get_user_id(sender),
                "pembayaran.create",
            )
        except PermissionError as exc:
            handler.context_manager.clear(sender)
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}

        try:
            service = PaymentService()
            result = service.record_payment_by_id(
                sheet=data["sheet"],
                master_id=int(context["selected_master_id"]),
                amount=Decimal(str(amount)),
            )
        except Exception as exc:
            handler.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}Gagal mencatat pembayaran: {exc}",
            }

        handler.context_manager.clear(sender)
        return {
            "status": "SUCCESS",
            "message": (
                "✅ *Pembayaran tercatat.*\n"
                f"{SEPARATOR_LIGHT}\n\n"
                f"📋 Sheet    : {data['sheet']}\n"
                f"📅 Tanggal  : "
                f"{data['tanggal'].strftime('%d-%m-%Y')}\n"
                f"👤 Customer : "
                f"{result.get('nama_customer') or '-'}\n"
                f"💰 Jumlah   : {format_idr(amount)}\n"
                f"💵 Total    : "
                f"{format_idr(result.get('payment', 0))}\n\n"
                "Data tersimpan di PostgreSQL "
                "(`transaksi.staging_master.pembayaran`). "
                "Push ke kolom J Spreadsheet B akan dijalankan "
                f"{MENU_PROMPT_KEMBALI}"
            ),
        }

    handler.context_manager.clear(sender)
    return {
        "status": "ERROR",
        "message": f"{ERR}State input pembayaran tidak valid.",
    }


register_wizard(WizardSpec(
    name="input_pembayaran",
    total_steps=3,
    start=_start,
    step=_step,
    description=(
        "Input pembayaran (tanggal-based) → staging_master.pembayaran "
        "+ outbox push kolom J. Mendukung one-shot via "
        "`try_execute_one_shot()`."
    ),
))


__all__ = ["try_execute_one_shot"]