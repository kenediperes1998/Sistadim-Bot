"""[FASE 3 — SELESAI] Seluruh wizard step-by-step sudah dipindah ke
`src.whatsapp.wizards`. File ini TIDAK lagi memuat wizard inline.

Invariant (data-driven, bukan asumsi):
  - `_STEP_ACTIONS = all_wizard_names()` — sumber tunggal dari registry
    `src/whatsapp/wizards/__init__.py`. Tidak ada konstanta hardcoded.
  - `_dispatch_step_action` hanya memakai registry; TIDAK ada fallback
    inline karena semua wizard sudah terdaftar.
  - Registry wizard memuat action:
      produksi          → input_produksi       (10 langkah)
      penjualan         → input_penjualan      (7 langkah)
      pengiriman        → input_pengiriman     (6 langkah)
      pembayaran        → input_pembayaran     (3 langkah)
      cctv_validasi     → validasi_cctv        (2 langkah)
      invoice_gate      → pembuatan_invoice    (3 langkah)
      komisi_pencairan  → pencairan_komisi     (2 langkah)

Side-effect service (create/update) tetap di dalam wizard atau method
handler — permission diperiksa sebelum action.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import threading
from src.ai.nlg import NLGGenerator, NLGContext

from src.core.context import ContextManager
from src.reports.pengiriman_report import DeliveryReport
from src.reports.produksi_report import ProductionReport
from src.reports.pendapatan_report import PenerimaanReport
from src.reports.piutang_report import PiutangReport
from src.reports.komisi_report import KomisiReport
from src.reports.pembayaran_report import PembayaranReport
from src.reports.invoice_report import InvoiceReport
from src.reports.penjualan_report import PenjualanReport
from src.reports.penagihan_report import PenagihanReport
from src.reports.riject_report import RijectReport
from src.reports.cctv_report import CCTVReport
from src.reports.penagihan_report import PenagihanReport
from src.reports.agen_report import KeteranganAgenReport
from src.services.user_service import UserService
from src.services import query_filter as qf
from src.whatsapp.crud import WhatsAppCrud
from src.whatsapp.flows import (
    handle_generic_crud_context,
    start_generic_crud_flow,
)
from src.whatsapp.wizards import (
    WizardSpec,
    all_wizard_names,
    get_wizard,
)
from src.auth.session import SessionManager
from src.auth.access import AccessManager
from src.ai.intent_parser import IntentParser
from src.ai.command_interpreter import CommandInterpreter
from src.ai.intent_pattern_resolver import IntentPatternResolver
from src.whatsapp.natural_language.intent_parser import (
    IntentParser as RuleIntentParser,
)
from src.whatsapp.ui import WhatsAppUI
from src.ai.nlu import NLUPipeline
from src.whatsapp import klarifikasi as _klr
from src.ui import (
    CANCEL_MSG, ERR, GREETING_ACTIVE, LOGOUT_MSG,
    MENU_PROMPT_KEMBALI, MENU_PROMPT_LOGIN, SEPARATOR_LIGHT,
    SESSION_INVALID, detail_renderer, empty_state, format_idr,
    generic_list_renderer, greeting_block, greeting_by_time,
    is_time_greeting, list_renderer, report_menu_items,
)

logger = logging.getLogger(__name__)

_INFO_VERBS: frozenset[str] = frozenset({
    "update", "info", "informasi", "kabari", "kabar",
    "cek", "check", "lihat", "tampilkan", "tampil",
    "kasih tahu", "kasih tau", "beri tahu", "beri tau",
    "mau tahu", "mau tau", "ingin tahu", "pengen tahu",
    "minta info", "minta update", "minta tahu",
})

_GREETING_WORDS: frozenset[str] = frozenset({
    "hi", "hai", "halo", "hello", "hallo", "hei",
    "pagi", "siang", "sore", "malam",
    "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
    "assalamualaikum", "assalamu alaikum", "salam",
    "permisi",
})

_STEP_ACTIONS: frozenset[str] = all_wizard_names()
_HISTORY_REDIS_PREFIX = "chatbot:conv:"
_HISTORY_REDIS_TTL_SECONDS = 3600

_SKIP_LEARN_INTENTS: frozenset[str] = frozenset({
    "greeting", "help", "menu", "logout", "whoami", "laporan",
    "unknown", "",
})

_LEARN_OPERATION_MAP: dict[str, str] = {
    "READ": "READ", "CREATE": "CREATE",
    "UPDATE": "UPDATE", "DELETE": "DELETE",
    "INPUT": "CREATE",
}

_LEARN_ENTITY_ALIAS: dict[str, str] = {
    "faktur": "invoice",
    "jatuh tempo": "invoice",
    "penerimaan": "piutang",
    "reject": "riject",
}

_FALLBACK_ASSISTANT_REPLY = (
    "Saya siap membantu. Ketik *MENU* untuk melihat pilihan, "
    "atau tuliskan pertanyaan Anda secara bebas."
)

class WhatsAppCommandHandler:
    """Command handler V04 — wizard di registry, dispatcher di sini."""

    def __init__(self, repository, user_service=None, access_manager=None,
                 session_manager=None):
        self.repository = repository
        self.user_service = user_service or UserService()
        self.access_manager = access_manager or AccessManager()
        self.session_manager = session_manager or SessionManager()
        self.context_manager = ContextManager()

        self._intent_parser = None
        self._command_interpreter = None
        self._memory_manager = None
        self._intent_pattern_resolver = None
        self._nlu_pipeline = None

        self._delivery_report = None
        self._production_report = None
        self._penerimaan_report = None
        self._invoice_report = None
        self._penjualan_report = None
        self._piutang_report = None
        self._pembayaran_report = None
        self._komisi_report = None
        self._riject_report = None
        self._cctv_report = None
        self._penagihan_report = None
        self._keterangan_agen_report = None
        
        _HISTORY_REDIS_TTL_SECONDS = 3600
        _HISTORY_REDIS_PREFIX = "chatbot:conv:"
        
        self._conversation_history: dict[str, list[dict[str, str]]] = {}
        self._history_lock = threading.RLock()
        self._nlg_generator: NLGGenerator | None = None
        self._paused_wizards: dict[str, dict] = {}

        self.crud = WhatsAppCrud(
            user_service=self.user_service,
            access_manager=self.access_manager,
        )

    # ============================================================
    # PROPERTIES
    # ============================================================
    @property
    def delivery_report(self):
        if self._delivery_report is None:
            self._delivery_report = DeliveryReport()
        return self._delivery_report

    @property
    def production_report(self):
        if self._production_report is None:
            self._production_report = ProductionReport()
        return self._production_report

    @property
    def penerimaan_report(self):
        if self._penerimaan_report is None:
            self._penerimaan_report = PenerimaanReport()
        return self._penerimaan_report

    @property
    def invoice_report(self):
        if self._invoice_report is None:
            self._invoice_report = InvoiceReport()
        return self._invoice_report

    @property
    def piutang_report(self):
        if self._piutang_report is None:
            self._piutang_report = PiutangReport()
        return self._piutang_report

    @property
    def receivable_report(self):
        return self.piutang_report

    @property
    def penjualan_report(self):
        if self._penjualan_report is None:
            self._penjualan_report = PenjualanReport()
        return self._penjualan_report

    @property
    def pembayaran_report(self):
        if self._pembayaran_report is None:
            self._pembayaran_report = PembayaranReport()
        return self._pembayaran_report

    @property
    def komisi_report(self):
        if self._komisi_report is None:
            self._komisi_report = KomisiReport()
        return self._komisi_report

    @property
    def riject_report(self):
        if self._riject_report is None:
            self._riject_report = RijectReport()
        return self._riject_report

    @property
    def cctv_report(self):
        if self._cctv_report is None:
            self._cctv_report = CCTVReport()
        return self._cctv_report
    
    @property
    def penagihan_report(self):
        if self._penagihan_report is None:
            self._penagihan_report = PenagihanReport()
        return self._penagihan_report
    
    @property
    def keterangan_agen_report(self):
        if self._keterangan_agen_report is None:
            self._keterangan_agen_report = KeteranganAgenReport()
        return self._keterangan_agen_report

    # ============================================================
    # IDENTITY / HELPERS
    # ============================================================
    def check_identity(self, sender: str):
        sender = str(sender or "").strip()
        if not sender:
            raise ValueError("Wajib untuk mengisi Nomor WhatsApp.")
        return self.user_service.get_user_by_whatsapp(sender)

    def _get_user_id(self, sender: str) -> str:
        context = self.context_manager.get(sender) or {}
        user_id = str(context.get("user_id") or "").strip()
        if user_id:
            return user_id
        session = self.session_manager.get_by_sender(sender)
        user_id = str(getattr(session, "user_id", "") or "").strip()
        if not user_id:
            raise PermissionError(
                "Akses ditolak: session user_id tidak tersedia."
            )
        return user_id

    def _resolve_active_user_id(self, sender: str) -> str:
        sender = str(sender or "").strip()
        if not sender:
            return ""
        try:
            session = self.session_manager.get_by_sender(sender)
            if session is not None:
                uid = str(getattr(session, "user_id", "") or "").strip()
                if uid:
                    return uid
        except Exception:
            logger.exception(
                "Gagal resolve user_id dari session untuk sender=%s", sender
            )
        return ""

    def _authorize(self, user_id: str, permission_code: str) -> None:
        if not str(user_id or "").strip():
            raise PermissionError("Akses ditolak: session user_id tidak tersedia.")
        authorization = getattr(self.access_manager, "authorization", None)
        if authorization is None:
            raise PermissionError(
                "Akses ditolak: authorization canonical tidak tersedia."
            )
        try:
            authorization.check(
                user_id=user_id,
                permission_code=permission_code,
            )
        except PermissionError:
            raise
        except Exception as exc:
            raise PermissionError(
                f"Akses ditolak: authorization gagal: {exc}"
            ) from exc
            
    def _is_finance_admin(self, user_id: str) -> bool:
        try:
            from src.config.settings import settings
            from src.core.phone import normalize_whatsapp_phone
            finance_phone = normalize_whatsapp_phone(
                getattr(settings, "finance_admin_phone", "") or ""
            )
            if not finance_phone:
                return False

            user = self.user_service.get_user_by_id(user_id) or {}
            user_phone = normalize_whatsapp_phone(
                user.get("nomor_whatsapp") or ""
            )
            return bool(user_phone) and user_phone == finance_phone
        except Exception as exc:
            logger.warning(
                "_is_finance_admin gagal user=%s: %s",
                user_id, type(exc).__name__,
            )
        return False


    def _finance_outstanding_block(self, user_id: str) -> str:
        if not self._is_finance_admin(user_id):
            return ""
        try:
            payload = self.penagihan_report.service.get_outstanding(
                parameter=None, parameter_type=None, filters={},
                page=1, page_size=1,
            )
            total_count = int(payload.get("total_count") or 0)
            total_sisa = float(payload.get("total_sisa") or 0.0)
            total_agens = int(payload.get("total_agens") or 0)
            if total_count <= 0:
                return (
                    f"{SEPARATOR_LIGHT}\n"
                    "✅ *Tidak ada tagihan outstanding.*\n"
                    f"{SEPARATOR_LIGHT}"
                )
            return (
                f"{SEPARATOR_LIGHT}\n"
                "📊 *TAGIHAN OUTSTANDING*\n"
                f"• Invoice : {total_count}\n"
                f"• Agen    : {total_agens}\n"
                f"• Sisa    : {format_idr(total_sisa)}\n"
                "Ketik *laporan penagihan* untuk detail.\n"
                f"{SEPARATOR_LIGHT}"
            )
        except Exception:
            logger.exception(
                "_finance_outstanding_block gagal user=%s", user_id,
            )
            return ""

    def _greeting_response(self, sender, raw, *, clear_context=False) -> dict:
        if clear_context and sender and self.context_manager.get(sender):
            self.context_manager.clear(sender)
            
        outstanding_block = ""
        session = self.session_manager.get_by_sender(sender) if sender else None
        if session is not None:
            outstanding_block = self._finance_outstanding_block(
                str(session.user_id or "")
            )

        if is_time_greeting(raw):
            message = greeting_by_time()
            if outstanding_block:
                message = f"{message}\n\n{outstanding_block}"
            return {"status": "GREETING", "message": message}

        if session and self.user_service:
            try:
                user = self.user_service.get_user(session.user_id)
                if user:
                    nama = str(user.get("nama") or user.get("username") or "Pengguna")
                    role = str(
                        user.get("role_name")
                        or user.get("jabatan")
                        or user.get("role_id")
                        or "-"
                    )
                    message = greeting_block(nama, session.user_id, role)
                    if outstanding_block:
                        message = f"{message}\n\n{outstanding_block}"
                    return {"status": "GREETING", "message": message}
            except Exception:
                logger.exception("Gagal memuat user saat greeting")

        if outstanding_block:
            return {
                "status": "GREETING",
                "message": f"{GREETING_ACTIVE}\n\n{outstanding_block}",
            }
        return {"status": "GREETING", "message": GREETING_ACTIVE}
    
    def _get_nlu_pipeline(self) -> NLUPipeline:
        if self._nlu_pipeline is None:
            _sheet_provider = None
            try:
                from src.services.invoice_service import InvoiceService
                _inv_svc = InvoiceService()
                _sheet_provider = lambda: _inv_svc.list_sheets()
            except Exception:
                _sheet_provider = None
            self._nlu_pipeline = NLUPipeline(sheet_provider=_sheet_provider)
        return self._nlu_pipeline

    # ============================================================
    # [INTENT-PATTERN-LEARNING]
    # ============================================================
    @staticmethod
    def _infer_operation_from_intent(intent: str) -> str:
        low = str(intent or "").strip().lower()
        if not low:
            return "READ"
        if low.startswith(("input ", "create ", "tambah ")):
            return "CREATE"
        if low.startswith(("update ", "edit ", "ubah ")):
            return "UPDATE"
        if low.startswith(("delete ", "hapus ", "cancel ")):
            return "DELETE"
        return "READ"

    @classmethod
    def _intent_from_rule_result(
        cls, parsed,
    ) -> tuple[str, str]:
        action = str(getattr(parsed, "action", "") or "").strip().upper()
        entity = str(getattr(parsed, "entity", "") or "").strip().lower()
        entity = _LEARN_ENTITY_ALIAS.get(entity, entity)

        if action == "INVOICE_DUE":
            return "invoice jatuh tempo", "READ"
        if action == "UNPAID_LIST":
            return "list belum pembayaran", "READ"

        if action == "REPORT" and entity:
            if entity == "invoice":
                return "invoice jatuh tempo", "READ"
            if entity in {
                "penjualan", "pengiriman", "produksi", "piutang",
                "komisi", "pembayaran", "riject", "cctv", "keterangan",
            }:
                return f"laporan {entity}", "READ"
            return "", ""

        if action == "INPUT" and entity in {
            "penjualan", "produksi", "pengiriman",
        }:
            return f"input {entity}", "CREATE"

        if action in {"CREATE", "READ", "UPDATE", "DELETE"} and entity:
            return f"{action.lower()} {entity}", action

        return "", ""

    def _record_intent_learning(
        self,
        *,
        phrase: str,
        intent: str,
        operation: str = "READ",
        entity: str = "",
        action: str = "",
        confidence: float = 1.0,
        operation_source: str = "AI",
    ) -> None:
        try:
            phrase_clean = " ".join(str(phrase or "").strip().lower().split())
            intent_clean = str(intent or "").strip().lower()
            if not phrase_clean or not intent_clean:
                return
            if intent_clean in _SKIP_LEARN_INTENTS:
                return
            op = _LEARN_OPERATION_MAP.get(
                str(operation or "").upper(), "READ",
            )
            self._get_intent_pattern_resolver().record_if_new(
                phrase=phrase_clean,
                intent=intent_clean,
                operation=op,
                entity=str(entity or ""),
                action=str(action or ""),
                confidence=float(confidence or 1.0),
                operation_source=str(operation_source or "AI"),
            )
        except Exception:
            logger.warning(
                "[INTENT-PATTERN-LEARNING] Gagal rekam phrase=%r intent=%r",
                phrase, intent, exc_info=True,
            )

    # ============================================================
    # Personal-assistant helpers
    # ============================================================
    def _get_nlg_generator(self) -> NLGGenerator:
        if self._nlg_generator is None:
            self._nlg_generator = NLGGenerator()
        return self._nlg_generator
    
    def _get_history(self, sender: str) -> list[dict[str, str]]:
        """[PATCH-1] Ambil history: Redis (L2) → in-memory (L1) → []."""
        key = str(sender or "").strip()
        if not key:
            return []
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if client.enabled():
                cached = client.get_sync(f"{_HISTORY_REDIS_PREFIX}{key}")
                if isinstance(cached, list):
                    with self._history_lock:
                        self._conversation_history[key] = list(cached)
                    return list(cached)
        except Exception:
            logger.debug(
                "[PATCH-1] Redis history lookup gagal sender=%s",
                key, exc_info=True,
            )
        with self._history_lock:
            return list(self._conversation_history.get(key, []))
    
    def _append_history(self, sender: str, role: str, text: str) -> None:
        """[PATCH-1] Simpan history: L1 in-memory + L2 Redis (best-effort)."""
        key = str(sender or "").strip()
        body = " ".join(str(text or "").split())
        if not key or not body:
            return
        try:
            from src.config.settings import settings
            max_turns = int(getattr(settings, "claude_max_history_turns", 20))
        except Exception:
            max_turns = 20
        max_turns = max(1, min(max_turns, 50))
        with self._history_lock:
            bucket = self._conversation_history.setdefault(key, [])
            bucket.append({
                "role": "assistant" if role == "assistant" else "user",
                "text": body[:400],
            })
            limit = max_turns * 2
            if len(bucket) > limit:
                del bucket[: len(bucket) - limit]
            snapshot = list(bucket)
        try:
            from src.cache import get_cache_client
            client = get_cache_client()
            if client.enabled():
                client.set_sync(
                    f"{_HISTORY_REDIS_PREFIX}{key}",
                    snapshot,
                    _HISTORY_REDIS_TTL_SECONDS,
                )
        except Exception:
            logger.debug(
                "[PATCH-1] Redis history persist gagal sender=%s",
                key, exc_info=True,
            )
    
    def _assistant_reply_result(
        self,
        sender: str,
        user_text: str,
        *,
        reply_from_claude: str | None = None,
    ) -> dict:
        text = str(reply_from_claude or "").strip()
        if not text:
            try:
                nlg = self._get_nlg_generator()
                result = nlg.assistant_reply(
                    user_text,
                    context={"user_id": self._resolve_active_user_id(sender) or ""},
                    history=self._get_history(sender),
                )
                text = result.text
            except Exception:
                logger.exception("NLG assistant_reply gagal")
                text = _FALLBACK_ASSISTANT_REPLY              
        if not text:
            text = _FALLBACK_ASSISTANT_REPLY    
        text = NLGGenerator.limit_assistant_reply(text)
        return {"status": "ASSISTANT", "message": text}
    
    # ============================================================
    # [DYNAMIC-NLG] Helper pembuka dinamis
    # ============================================================
    def _informational_opening_for(
        self, raw: str, nlu_result=None,
    ) -> str | None:
        low = " ".join(str(raw or "").lower().split())
        if not low:
            return None
        if not any(v in low for v in _INFO_VERBS):
            return None
        entity = None
        if nlu_result is not None:
            entity = getattr(nlu_result, "entity", None)
        if not entity:
            for candidate in (
                "invoice", "faktur", "tagihan", "piutang",
                "penjualan", "pengiriman", "produksi", "komisi",
                "pembayaran",
            ):
                if candidate in low:
                    entity = candidate
                    break
        if not entity:
            return None
        waktu: str | None = None
        if "jatuh tempo" in low:
            waktu = "jatuh tempo"
        elif "hari ini" in low:
            waktu = "hari ini"
        elif "kemarin" in low:
            waktu = "kemarin"
        elif "bulan ini" in low:
            waktu = "bulan ini"
        try:
            return self._get_nlg_generator().dynamic_opening(
                entity=entity, waktu=waktu,
            )
        except Exception:
            logger.warning(
                "[DYNAMIC-NLG] dynamic_opening gagal",
                exc_info=True,
            )
            return None
    
    def _with_opening(self, result, raw: str, nlu_result=None):
        if not isinstance(result, dict):
            return result
        if result.get("_opening_applied"):
            return result
        message = str(result.get("message") or "")
        if not message:
            return result
        opening = self._informational_opening_for(raw, nlu_result)
        if not opening:
            return result
        return {
            **result,
            "message": f"{opening}\n\n{message}",
            "_opening_applied": True,
        }

    # ============================================================
    # [FIX-KLARIFIKASI-SPLIT] Handler klarifikasi
    # ============================================================
    def _handle_klarifikasi(
        self,
        sender: str,
        raw: str,
        context: dict,
    ) -> dict:
        choice = str(raw or "").strip()
        lower_choice = choice.lower()

        # ---------------- Cancel ----------------
        if lower_choice in {"batal", "cancel"}:
            self.context_manager.clear(sender)
            return {
                "status": "INFO",
                "message": "↩️ Klarifikasi dibatalkan. Ketik *MENU* untuk kembali.",
            }

        # ---------------- Back to main menu ----------------
        if choice == "0" or lower_choice in {"back", "kembali", "menu"}:
            self.context_manager.clear(sender)
            return self._show_menu()

        # ---------------- Labels ----------------
        labels: list[str] = list(context.get("labels") or [])
        if not labels:
            self.context_manager.clear(sender)
            return {
                "status": "ERROR",
                "message": f"{ERR}State klarifikasi tidak valid.",
            }

        attempts = int(context.get("attempts") or 0)
        
        # ---------------- Selection ----------------
        selected_label: str | None = None
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(labels):
                selected_label = labels[idx]
        
        if selected_label is None and choice and not choice.isdigit():
            norm_choice = " ".join(choice.lower().split())
            if norm_choice:
                exact = [
                    lbl for lbl in labels
                    if " ".join(lbl.lower().split()) == norm_choice
                ]
                if len(exact) == 1:
                    selected_label = exact[0]
                else:
                    partial = [
                        lbl for lbl in labels
                        if norm_choice in " ".join(lbl.lower().split())
                        or " ".join(lbl.lower().split()) in norm_choice
                    ]
                    if len(partial) == 1:
                        selected_label = partial[0]
                    elif not partial:
                        try:
                            from src.ai.nlu.fuzzy import levenshtein as _lev
                        except Exception:  # noqa: BLE001
                            _lev = None
                        if _lev is not None:
                            _choice_tokens = norm_choice.split()
                            _best_lbl: str | None = None
                            _best_score = 0.0
                            for _lbl in labels:
                                _lbl_tokens = " ".join(
                                    _lbl.lower().split()
                                ).split()
                                if not _lbl_tokens:
                                    continue
                                _matched = 0
                                for _ct in _choice_tokens:
                                    for _lt in _lbl_tokens:
                                        _ml = max(len(_ct), len(_lt))
                                        if _ml == 0:
                                            continue
                                        _dist = _lev(
                                            _ct, _lt, max_distance=3,
                                        )
                                        if (
                                            _dist <= 3
                                            and (1 - _dist / _ml) >= 0.7
                                        ):
                                            _matched += 1
                                            break
                                if _matched > 0:
                                    _score = _matched / len(_lbl_tokens)
                                    if _score > _best_score:
                                        _best_score = _score
                                        _best_lbl = _lbl
                            if _best_lbl and _best_score >= 0.5:
                                selected_label = _best_lbl

        # ---------------- Invalid choice ----------------
        if selected_label is None:
            attempts += 1
            if attempts >= _klr.MAX_CLARIFICATION_ATTEMPTS:
                self.context_manager.clear(sender)
                return {
                    "status": "INFO",
                    "message": _klr.format_max_attempts_exceeded(),
                }
            context["attempts"] = attempts
            self.context_manager.set(sender, context)
            return {
                "status": "CLARIFICATION",
                "message": _klr.format_invalid_choice(labels, attempts),
            }

        _original_raw = str(context.get("raw") or "").strip()
        if _original_raw and selected_label:
            self._record_intent_learning(
                phrase=_original_raw,
                intent=selected_label,
                operation=self._infer_operation_from_intent(selected_label),
                confidence=1.0,
                operation_source="KLARIFIKASI",
            )
        self.context_manager.clear(sender)

        meta = _klr.registry_label_lookup(selected_label)
        if meta is None:
            logger.warning(
                "[KLARIFIKASI] label %r tidak ada di registry — "
                "diteruskan apa adanya ke handle().",
                selected_label,
            )

        user_id = (
            str(context.get("user_id") or "").strip()
            or self._resolve_active_user_id(sender)
            or sender
        )
        new_command = SimpleNamespace(
            raw_text=selected_label,
            command=selected_label,
            user_id=user_id,
            sender=sender,
        )
        return self.handle(new_command)

    # ============================================================
    # [INVOICE-COMPACT-NAV] Context persistence + dispatch
    # ============================================================
    def _store_invoice_compact_context(
        self, sender: str, user_id: str, result: dict,
    ) -> None:
        if not isinstance(result, dict):
            return
        pag = result.get("compact_pagination")
        if not pag:
            return
        self.context_manager.set(sender, {
            "action":       "invoice_compact_pending",
            "user_id":      user_id,
            "page":         int(pag.get("page") or 1),
            "page_size":    int(pag.get("page_size") or 10),
            "total_items":  int(pag.get("total") or 0),
            "total_pages":  int(pag.get("total_pages") or 1),
            "mode":         result.get("compact_mode") or "outstanding",
            "filters":      dict(result.get("compact_filters") or {}),
        })
    
    def _store_penjualan_pagination_context(
        self, sender, user_id, result, *,
        parameter=None, parameter_type=None, filters=None,
    ):
        """[FIX-REQUEST01-PENJUALAN-PAGE] Simpan state paginasi penjualan agar
        user dapat mengetik nomor halaman pada pesan berikutnya. Hanya aktif
        bila `page_pagination.total_pages > 1`."""
        if not isinstance(result, dict):
            return
        pag = result.get("page_pagination")
        if not pag:
            return
        total_pages = int(pag.get("total_pages") or 1)
        if total_pages <= 1:
            return
        self.context_manager.set(sender, {
            "action":         "penjualan_pagination_pending",
            "user_id":        user_id,
            "page":           int(pag.get("page") or 1),
            "page_size":      int(pag.get("page_size") or 10),
            "total_pages":    total_pages,
            "parameter":      parameter,
            "parameter_type": parameter_type,
            "filters":        dict(filters or {}),
        })

    def _handle_penjualan_pagination(self, sender, raw, context):
        """[FIX-REQUEST01-PENJUALAN-PAGE] Navigasi halaman pada laporan
        penjualan. Mendukung "2", "hal 2", "page 2". Input lain → clear
        context dan fall-through."""
        value = str(raw or "").strip()
        if not value:
            return None
        lower = value.lower()

        if lower in {"batal", "cancel", "kembali", "back", "menu"} or value == "0":
            self.context_manager.clear(sender)
            return self._show_menu()
        if lower == "logout":
            return self._handle_logout(sender)

        page_m = re.match(r"^(?:hal(?:aman)?|page|p)\.?\s*(\d+)$", lower)
        target_page = None
        if page_m:
            target_page = int(page_m.group(1))
        elif value.isdigit():
            target_page = int(value)

        if target_page is None:
            self.context_manager.clear(sender)
            return None

        total_pages = int(context.get("total_pages") or 1)
        if target_page < 1 or target_page > total_pages:
            return {
                "status": "INFO",
                "message": f"{ERR}Halaman tidak valid. Tersedia: 1-{total_pages}.",
            }

        user_id = (context.get("user_id")
                or self._resolve_active_user_id(sender) or sender)
        parameter = context.get("parameter")
        parameter_type = context.get("parameter_type")
        filters = dict(context.get("filters") or {})
        filters["page"] = target_page

        try:
            self._authorize(user_id, "penjualan.read")
            result = self.penjualan_report.generate(
                parameter, parameter_type, filters=filters,
            )
        except PermissionError as exc:
            self.context_manager.clear(sender)
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
        except Exception as exc:
            self.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{ERR}{exc}"}

        self._store_penjualan_pagination_context(
            sender, user_id, result,
            parameter=parameter, parameter_type=parameter_type, filters=filters,
        )
        return result

    def _handle_invoice_compact_pending(
        self, sender: str, raw: str, context: dict,
    ) -> dict | None:
        value = str(raw or "").strip()
        if not value:
            return None
        lower = value.lower()

        if lower in {"batal", "cancel", "kembali", "back", "menu"} or value == "0":
            self.context_manager.clear(sender)
            return self._show_menu()
        if lower == "logout":
            return self._handle_logout(sender)

        user_id = (
            context.get("user_id")
            or self._resolve_active_user_id(sender)
            or sender
        )
        try:
            self._authorize(user_id, "invoice.read")
        except PermissionError as exc:
            return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}

        mode         = str(context.get("mode") or "outstanding")
        filters      = dict(context.get("filters") or {})
        page_size    = int(context.get("page_size") or 10)
        total_items  = int(context.get("total_items") or 0)

        page_m = re.match(
            r"^(?:hal(?:aman)?|page|p)\.?\s*(\d+)$", lower,
        )
        item_m = re.match(
            r"^(?:detail|item|inv|invoice|#)\.?\s*(\d+)$", lower,
        )

        if page_m:
            return self._invoice_show_page(
                sender, user_id, mode, filters,
                int(page_m.group(1)), page_size,
            )
        if item_m:
            return self._invoice_show_detail(
                sender, user_id, mode, filters,
                int(item_m.group(1)),
            )
        if value.isdigit():
            n = int(value)
            if total_items > page_size:
                return self._invoice_show_page(
                    sender, user_id, mode, filters, n, page_size,
                )
            return self._invoice_show_detail(
                sender, user_id, mode, filters, n,
            )

        self.context_manager.clear(sender)
        return None

    def _invoice_show_page(self, sender, user_id, mode, filters, page, page_size):
        try:
            if mode == "outstanding_by_agent":
                result = self.invoice_report.outstanding_by_agent(
                    page=page, page_size=page_size,
                )
            else:
                result = self.invoice_report.list_due(
                    mode, filters=filters, page=page, page_size=page_size,
                )
        except Exception as exc:
            logger.exception("Gagal render halaman invoice")
            return {"status": "ERROR", "message": f"{ERR}{exc}"}
        self._store_invoice_compact_context(sender, user_id, result)
        return result

    def _invoice_show_detail(
        self, sender: str, user_id: str,
        mode: str, filters: dict,
        item_number: int,
    ) -> dict:
        if mode == "outstanding_by_agent":
            return {
                "status": "INFO",
                "message": (
                    "ℹ️ Detail per agen tidak tersedia di view ini.\n"
                    "Gunakan `piutang <nama agen>` untuk detail agen tertentu."
                ),
            }
        try:
            filtered = self.invoice_report._invoice_filtered_rows(mode, filters)
        except Exception as exc:
            logger.exception("Gagal fetch detail invoice")
            return {"status": "ERROR", "message": f"{ERR}{exc}"}

        if item_number < 1 or item_number > len(filtered):
            return {
                "status": "INFO",
                "message": (
                    f"❌ Nomor item tidak valid. Tersedia: "
                    f"1-{len(filtered)}.\n\nKetik *MENU* untuk kembali."
                ),
            }

        row = filtered[item_number - 1]
        try:
            from src.reports.invoice_report import _resolve_base_url
            base_url = _resolve_base_url()
        except Exception:
            base_url = ""
        lines = [
            f"🧾 *DETAIL INVOICE #{item_number}*",
            SEPARATOR_LIGHT,
            "",
        ]
        lines.extend(self.invoice_report._render_row(row, base_url=base_url))
        return {"status": "SUCCESS", "message": "\n".join(lines).rstrip()}
    
    # ============================================================
    # WIZARD DISPATCH — registry sebagai sumber tunggal
    # ============================================================
    def _dispatch_step_action(
        self, sender: str, action: str, text: str | None
    ) -> dict:
        spec: WizardSpec | None = get_wizard(action)
        if spec is None:
            return {
                "status": "ERROR",
                "message": f"{ERR}Wizard '{action}' tidak tersedia.",
            }
        context = self.context_manager.get(sender)
        if text is None or not (
            context and context.get("action") == action
        ):
            user_id = self._resolve_active_user_id(sender) or sender
            try:
                return spec.start(self, sender, user_id)
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{exc}",
                }
        return spec.step(self, sender, text, context)
    
    def _try_claude_tool_use(
        self, sender: str, raw: str, command,
    ) -> dict | None:
        try:
            _custom_range = qf.parse_invoice_custom_range(raw)
        except Exception:
            _custom_range = None
        if _custom_range is not None:
            logger.info(
                "[FIX-REQUEST01] skip Claude tool_use; custom-range invoice "
                "dideteksi deterministik (agen=%r, periode=%s s/d %s). "
                "Delegasi ke InvoiceReport._render_custom_range().",
                _custom_range.get("agen"),
                _custom_range.get("start"),
                _custom_range.get("end"),
            )
            return None
        try:
            from src.config.settings import settings
        except Exception:
            return None
        if not str(getattr(settings, "claude_api_key", "") or "").strip():
            return None

        try:
            from src.ai.claude_client import ClaudeClient
            from src.ai.tools import TOOL_DEFINITIONS
            from src.ai.tool_executor import ToolExecutor
        except Exception:
            logger.warning("[A.1] import Claude tool_use gagal", exc_info=True)
            return None

        try:
            client = ClaudeClient()
        except Exception:
            return None
        
        user_id = (
            getattr(command, "user_id", None)
            or self._resolve_active_user_id(sender)
            or sender
        )

        user_context = ""
        try:
            authorization = getattr(self.access_manager, "authorization", None)
            if authorization and user_id:
                roles = authorization.roles(user_id) or []
                role_names = sorted({
                    str(r.get("role_name") or r.get("role_id") or "").strip()
                    for r in roles
                    if str(r.get("role_name") or r.get("role_id") or "").strip()
                })
                if role_names:
                    user_context = (
                        f"\nKONTEKS USER: user_id={user_id}, "
                        f"roles={', '.join(role_names)}"
                    )
        except Exception:
            logger.debug(
                "[FIX-GENAI-CONTEXT] gagal ambil role user=%s",
                user_id, exc_info=True,
            )

        history = self._get_history(sender)
        prompt_lines: list[str] = []
        
        system_prompt = (
            "Anda adalah asisten AI Sistadim-ERP dengan pemahaman "
            "bahasa alami. Tugas: pilih SATU tool dari daftar untuk "
            "menjawab pesan user.\n"
            f"{user_context}\n"
            "ATURAN PILIH TOOL:\n"
            "1. Pilih satu tool. JANGAN mengarang data atau nama "
            "agen/produk/invoice.\n"
            "2. 'laporan penjualan' / 'penjualan' / 'sales' → "
            "tool `laporan_penjualan`.\n"
            "3. 'laporan invoice' / 'laporan faktur' / 'daftar invoice' "
            "→ tool `laporan_invoice`. JANGAN pakai `laporan_penjualan`.\n"
            "4. 'invoice jatuh tempo' / 'overdue' → `invoice_jatuh_tempo`.\n"
            "5. 'outstanding' / 'belum lunas' / 'belum dibayar' → "
            "`invoice_outstanding`.\n"
            "6. 'buat/input/catat <entitas>' → tool `input_*`.\n"
            "7. Menu/help/logout/whoami → tool yang sesuai.\n"
            "8. Tidak ada tool cocok → isi `assistant_reply` "
            "(jangan panggil tool).\n"
            "\n"
            "PARAMETER PERIODE (parameter_type):\n"
            "- Preset (parameter boleh null): today, yesterday, "
            "this_week, last_week, this_month, last_month, "
            "this_year, last_year.\n"
            "- Butuh parameter: date='DD-MM-YYYY', month='MM-YYYY', "
            "year='YYYY', range='DD-DD|MM-YYYY', last_days=N, "
            "latest=N, name='<nama>'.\n"
            "- Bila user menyebut 'bulan ini' → parameter_type='this_month'.\n"
            "- Bila user menyebut 'bulan lalu' → parameter_type='last_month'.\n"
            "- Bila user menyebut 'minggu ini' → parameter_type='this_week'.\n"
            "- Bila user menyebut 'tahun ini' → parameter_type='this_year'.\n"
            "- Bila periode TIDAK disebut → parameter_type='today'.\n"
            "\n"
            "FILTERS (opsional, object):\n"
            "- nama_customer / agen: 'nama agen/customer'.\n"
            "- produk / mobil / supir / shift: nilai apa adanya.\n"
            "- min_total_invoice / max_total_invoice / "
            "min_outstanding / max_outstanding / "
            "min_pembayaran / max_pembayaran: angka tanpa titik/koma. "
            "Contoh '5 juta' → 5000000.\n"
            "- hanya_belum_lunas: true/false.\n"
            "- date_preset: sama dengan nilai preset periode di atas "
            "(alternatif parameter_type).\n"
        )

        try:
            response = client.generate_with_tools(
                raw, TOOL_DEFINITIONS,
                system=system_prompt, max_tokens=2048,
            )
        except Exception as exc:
            logger.warning("[A.1] Claude tool_use gagal: %s", exc)
            return None

        tool_uses = response.get("tool_uses") or []
        text_reply = response.get("text")

        if not tool_uses:
            if text_reply:
                reply = self._assistant_reply_result(
                    sender, raw, reply_from_claude=text_reply,
                )
                self._append_history(
                    sender, "assistant", str(reply.get("message") or ""),
                )
                return reply
            return None

        executor = ToolExecutor(self)
        final_result: dict | None = None

        for tu in tool_uses[:1]:
            name = str(tu.get("name") or "").strip()
            args = dict(tu.get("input") or {})

            if name == "input_pembayaran":
                args.setdefault("raw_text", raw)

            result = executor.execute(
                name, sender=sender, user_id=user_id, args=args,
            )
            final_result = result

            logger.info(
                "[A.1] Claude-tool tool=%s sender=%s user=%s status=%s",
                name, sender, user_id, result.get("status"),
            )
            self._record_intent_learning(
                phrase=raw,
                intent=name,
                operation=self._infer_operation_from_intent(name),
                confidence=0.95,
                operation_source="CLAUDE_TOOL",
            )
            break

        if final_result is None:
            return None
        if final_result.get("status") == "UNKNOWN_TOOL":
            logger.warning(
                "[A.1] Tool %r tidak ada di whitelist tool_executor; "
                "fallback ke pipeline normal.", name,
            )
            return None

        if (isinstance(final_result, dict)
                and final_result.get("page_pagination")
                and name == "laporan_penjualan"):
            self._store_penjualan_pagination_context(
                sender, user_id, final_result,
                parameter=args.get("parameter"),
                parameter_type=args.get("parameter_type"),
                filters=dict(args.get("filters") or {}),
            )

        self._append_history(
            sender, "assistant", str(final_result.get("message") or ""),
        )
        return self._with_opening(final_result, raw)

    # ============================================================
    # EVENT ENTRY POINT
    # ============================================================
    def handle_event(self, event):
        sender = self._event_value(event, "sender")
        message = (
            self._event_value(event, "message")
            or self._event_value(event, "text")
        )
        user = self.check_identity(sender)
        if user is None:
            return {
                "status": "ONBOARDING",
                "sender": sender,
                "message": WhatsAppUI.welcome(),
            }
        return {
            "status": "AUTHENTICATION_REQUIRED",
            "sender": sender,
            "user": user,
            "message": message,
        }

    @staticmethod
    def _event_value(event, key):
        if event is None:
            return None
        if isinstance(event, dict):
            return event.get(key)
        return getattr(event, key, None)

    # ============================================================
    # COMMAND DISPATCH
    # ============================================================
    _REPORT_ENTITIES = {
        "produksi", "penjualan", "pengiriman", "piutang", "invoice",
        "komisi", "penagihan", "faktur", "jatuh tempo",
        "pembayaran", "keterangan", "riject", "reject", "cctv",
        "penerimaan",
    }
    
    def _handle_piutang_compact_drilldown(
        self, sender: str, raw: str, context: dict,
    ) -> dict | None:
        compact_list = context.get("compact_list") or []
        user_id = (
            context.get("user_id")
            or self._resolve_active_user_id(sender)
            or sender
        )

        if raw == "0" or raw.lower() in {
            "batal", "cancel", "back", "kembali", "menu",
        }:
            self.context_manager.clear(sender)
            return self._show_menu()

        if raw.isdigit():
            idx = int(raw)
            match = next(
                (x for x in compact_list
                 if int(x.get("index", 0)) == idx),
                None,
            )
            if match is None:
                return {
                    "status": "ERROR",
                    "message": (
                        f"{ERR}Pilihan tidak valid. Balas 1-"
                        f"{len(compact_list)}, *piutang <nama>*, "
                        f"atau *MENU*."
                    ),
                }
            self.context_manager.clear(sender)
            try:
                self._authorize(user_id, "invoice.read")
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{exc}",
                }
            agen = str(match.get("agen") or "").strip()
            return self.piutang_report.generate(
                agen, "drill_down",
                filters={"nama_customer": agen.lower()},
            )

        _param, _ptype = qf.find_parameter(raw)
        if _ptype in {"name", "drill_down"} and _param:
            self.context_manager.clear(sender)
            try:
                self._authorize(user_id, "invoice.read")
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{exc}",
                }
            return self.piutang_report.generate(
                _param, "drill_down",
                filters={"nama_customer": str(_param).lower()},
            )

        self.context_manager.clear(sender)
        return None

    @staticmethod
    def _command_name(command) -> str:
        raw = getattr(command, "raw_text", None) or getattr(command, "command", "")
        name = " ".join(str(raw or "").strip().lower().split())
        if not name:
            return name
        try:
            parsed = RuleIntentParser().parse(name)
        except Exception:
            logger.exception("RuleIntentParser gagal untuk: %s", name)
            return name
        if parsed is None:
            return name

        if parsed.action in {"REPORT", "INVOICE_DUE"}:
            try:
                if parsed.parameter:
                    setattr(command, "parameter", parsed.parameter)
                    setattr(command, "parameter_type", parsed.parameter_type)
                if getattr(parsed, "filters", None):
                    setattr(command, "filters", parsed.filters)
            except Exception:
                logger.exception("Gagal set attribute pada command")

        if parsed.action == "REPORT" and parsed.entity == "invoice":
            return "invoice report"
        if parsed.action == "INVOICE_DUE":
            try:
                setattr(command, "is_due_request", True)
            except Exception:
                pass
            return "invoice report"
        if (
            parsed.action == "REPORT"
            and parsed.entity in WhatsAppCommandHandler._REPORT_ENTITIES
        ):
            return (
                "invoice report"
                if parsed.entity == "invoice"
                else f"laporan {parsed.entity}"
            )
        return name

    def handle(self, command):
        if command is None:
            return self._show_menu()

        sender = (
            getattr(command, "sender", None)
            or getattr(command, "user_id", None)
        )
        raw_text = (
            getattr(command, "raw_text", None)
            or getattr(command, "command", "")
        )
        raw = raw_text.strip() if raw_text else ""

        if sender and raw:
            self._append_history(sender, "user", raw)

        if sender:
            klarifikasi_ctx = self.context_manager.get(sender)
            if klarifikasi_ctx and (
                klarifikasi_ctx.get("action") == _klr.KLARIFIKASI_STATE
            ):
                return self._handle_klarifikasi(
                    sender, raw, klarifikasi_ctx
                )

        _klarifikasi_labels = _klr.detect_klarifikasi_labels(raw)
        command_name = self._command_name(command)
        
        if raw and raw.lower() in _GREETING_WORDS:
            try:
                self._get_nlu_pipeline().resolve(raw)
            except Exception:
                logger.exception(
                    "NLU pipeline gagal saat greeting fast-path: %s", raw
                )
            return self._greeting_response(sender, raw, clear_context=True)

        if sender:
            context = self.context_manager.get(sender)
            if context and context.get("action") in _STEP_ACTIONS:
                raw_low = raw.lower().strip()
                if raw_low in {"batal", "cancel"}:
                    self.context_manager.clear(sender)
                    self._paused_wizards.pop(sender, None)
                    return {"status": "INFO", "message": CANCEL_MSG}
                if raw_low in {"menu", "pause", "jeda"}:
                    self._paused_wizards[sender] = dict(context)
                    self.context_manager.clear(sender)
                    return self._show_menu()
                return self._dispatch_step_action(
                    sender, context["action"], raw
                )
            if not context:
                paused = self._paused_wizards.get(sender)
                if paused and raw.lower().strip() in {
                    "lanjut", "resume", "kembali", "continue",
                }:
                    self._paused_wizards.pop(sender, None)
                    self.context_manager.set(sender, paused)
                    return {
                        "status": "INFO",
                        "message": (
                            "▶️ Melanjutkan wizard "
                            f"`{paused.get('action')}`.\n"
                            "Kirim input untuk langkah berikutnya, "
                            "atau ketik *batal* untuk membatalkan."
                        ),
                    }

        if sender:
            context = self.context_manager.get(sender)
            action = context.get("action") if context else None
            
            if action == "operasional_menu":
                return self._handle_operational_menu(sender, raw, context)
            
            if action in {"read_menu", "update_menu", "delete_menu"}:
                _submenu_result = self._handle_data_submenu(sender, raw, context)
                if _submenu_result is not None:
                    return _submenu_result
            
            if action in {
                "generic_create", "generic_read",
                "generic_update", "generic_delete",
            }:
                return handle_generic_crud_context(
                    self, sender, raw, context
                )

            if action == "piutang_compact_pending":
                result = self._handle_piutang_compact_drilldown(
                    sender, raw, context,
                )
                if result is not None:
                    return result
            
            if action == "invoice_compact_pending":
                result = self._handle_invoice_compact_pending(sender, raw, context)
                if result is not None:
                    return result

            if action == "penjualan_pagination_pending":
                result = self._handle_penjualan_pagination(sender, raw, context)
                if result is not None:
                    return result
                        
        # ============================================================
        # [KLARIFIKASI-PRIORITY] Klarifikasi ambigu.
        # ============================================================
        if sender and _klarifikasi_labels:
            _user_id = (
                getattr(command, "user_id", None)
                or self._resolve_active_user_id(sender)
                or sender
            )
            self.context_manager.set(sender, {
                "action": _klr.KLARIFIKASI_STATE,
                "user_id": _user_id,
                "labels": list(_klarifikasi_labels),
                "raw": raw,
                "attempts": 0,
            })
            return {
                "status": "CLARIFICATION",
                "message": _klr.format_menu(_klarifikasi_labels),
            }

        if raw == "1":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "operasional_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return {"status": "MENU", "message": self._show_operasional_menu()}
        if raw == "2":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "read_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_laporan_menu()
        if raw == "3":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "update_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_kelola_menu()
        if raw == "4":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "delete_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_hapus_menu()
        if raw == "5":
            return self._show_help()
        if raw.lower() == "logout":
            return self._handle_logout(sender)
        
        # ============================================================
        # [AGEN-CLARIFY]
        # ============================================================
        if sender and " ".join(raw.lower().split()) == "laporan agen":
            _agen_user = (
                getattr(command, "user_id", None)
                or self._resolve_active_user_id(sender)
            )
            if not _agen_user:
                return {
                    "status": "ERROR",
                    "message": f"{SESSION_INVALID}",
                }
            _agen_labels = [
                "laporan penjualan",
                "laporan komisi",
                "laporan piutang",
            ]
            self.context_manager.set(sender, {
                "action": _klr.KLARIFIKASI_STATE,
                "user_id": _agen_user,
                "labels": _agen_labels,
                "raw": raw,
                "attempts": 0,
            })
            return {
                "status": "CLARIFICATION",
                "message": _klr.format_menu(_agen_labels),
            }

        if command_name in ["help", "bantuan"]:
            return self._show_help()
        if command_name in ["menu", "crud", "menu crud"]:
            return self._show_menu()
        if command_name == "laporan":
            return self._show_laporan_menu()
        
        if sender and raw:
            try:
                _tool_result = self._try_claude_tool_use(sender, raw, command)
            except Exception:
                logger.exception("[A.1] Claude tool_use entry gagal")
                _tool_result = None
            if _tool_result is not None:
                return _tool_result
            
        if sender and raw:
            _scenario_uid = (
                getattr(command, "user_id", None)
                or self._resolve_active_user_id(sender)
                or sender
            )
            try:
                _scenario_result = self._dispatch_chat_scenario(
                    raw, sender, _scenario_uid,
                )
            except Exception:
                logger.exception("[SCENARIO-DB] dispatch error")
                _scenario_result = None
            if _scenario_result is not None:
                _scenario_result = self._with_opening(
                    _scenario_result, raw, None,
                )
                return _scenario_result

        if raw and re.fullmatch(
            r"(?:laporan|report|lapor)\s+(?:laporan\s+)?terbaru"
            r"(?:\s+hari\s+ini)?",
            raw.strip().lower(),
        ):
            try:
                user_id_rl = getattr(command, "user_id", None) or sender
                self._authorize(user_id_rl, "invoice.read")
                piutang_msg = self.piutang_report.generate(
                    None, None, filters={},
                ).get("message", "")
                invoice_msg = self.invoice_report.generate(
                    None, "due_today", filters={"due": True},
                ).get("message", "")
                combined = (
                    f"{piutang_msg}\n\n{SEPARATOR_LIGHT}\n\n{invoice_msg}"
                )
                return {"status": "SUCCESS", "message": combined}
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{exc}"}

        nlu_result = None
        try:
            nlu_result = self._get_nlu_pipeline().resolve(
                raw,
                history=self._get_history(sender),
            )
        except Exception:
            logger.exception("NLU pipeline gagal untuk: %s", raw)

        if (
            nlu_result is not None
            and getattr(nlu_result, "layer", "") == "claude_assistant"
            and nlu_result.assistant_reply
            and not _klarifikasi_labels
        ):
            reply = self._assistant_reply_result(
                sender, raw,
                reply_from_claude=nlu_result.assistant_reply,
            )
            self._append_history(sender, "assistant", reply.get("message", ""))
            return reply

        if (
            nlu_result is not None
            and not nlu_result.is_unknown
            and not (
                _klarifikasi_labels
                and getattr(nlu_result, "assistant_reply", None)
            )
        ):
            try:
                executed = self._execute_nlu_result(
                    command, sender, raw, nlu_result
                )
            except Exception:
                logger.exception("Eksekusi hasil NLU gagal")
                executed = None
            if executed is not None:
                executed = self._with_opening(executed, raw, nlu_result)
                _intent_str = str(
                    getattr(nlu_result, "intent", "") or ""
                ).strip().lower()
                if _intent_str:
                    self._record_intent_learning(
                        phrase=raw,
                        intent=_intent_str,
                        operation=self._infer_operation_from_intent(_intent_str),
                        entity=str(getattr(nlu_result, "entity", "") or ""),
                        confidence=float(
                            getattr(nlu_result, "confidence", 0.0) or 0.0
                        ),
                        operation_source=(
                            f"NLU:{getattr(nlu_result, 'layer', '')}"
                        ),
                    )
                self._append_history(
                    sender, "assistant",
                    str(executed.get("message") or ""),
                )
                return executed

        if (
            nlu_result is not None
            and nlu_result.assistant_reply
            and not _klarifikasi_labels
        ):
            reply = self._assistant_reply_result(
                sender, raw,
                reply_from_claude=nlu_result.assistant_reply,
            )
            self._append_history(sender, "assistant", reply.get("message", ""))
            return reply
        # disini
        if (
            command_name.startswith("laporan riject")
            or command_name.startswith("laporan reject")
        ):
            try:
                self._authorize(
                    getattr(command, "user_id", None) or sender,
                    "riject.read",
                )
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
            _riject_result = self.riject_report.generate(
                getattr(command, "parameter", None),
                getattr(command, "parameter_type", None),
                filters=getattr(command, "filters", None) or {},
            )
            _riject_result = self._with_opening(_riject_result, raw)
            return _riject_result

        if (
            command_name.startswith("laporan cctv")
            or command_name.startswith("laporan validasi cctv")
        ):
            try:
                self._authorize(
                    getattr(command, "user_id", None) or sender,
                    "pengiriman.verify",
                )
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
            _cctv_result = self.cctv_report.generate(
                getattr(command, "parameter", None),
                getattr(command, "parameter_type", None),
                filters=getattr(command, "filters", None) or {},
            )
            _cctv_result = self._with_opening(_cctv_result, raw)
            return _cctv_result

        if command_name in {"input penjualan", "input data penjualan"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "input_penjualan", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name in {"input produksi", "input data produksi"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "input_produksi", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name in {"input pengiriman", "input data pengiriman"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "input_pengiriman", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        
        if command_name in {"input invoice", "pembuatan invoice"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "pembuatan_invoice", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name == "input pembayaran":
            if sender:
                return self._dispatch_step_action(
                    sender, "input_pembayaran", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name in {"input komisi", "pencairan komisi"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "pencairan_komisi", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name in {"validasi cctv", "input cctv"}:
            if sender:
                return self._dispatch_step_action(
                    sender, "validasi_cctv", None
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if command_name in {"input riject", "input reject"}:
            if sender:
                user_id = (
                    getattr(command, "user_id", None)
                    or self._resolve_active_user_id(sender)
                    or sender
                )
                return start_generic_crud_flow(
                    self, sender, user_id, "CREATE", "reject"
                )
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}

        if command_name in ["kelola data", "update"]:
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "update_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_kelola_menu()
        if command_name in ["hapus data", "delete"]:
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "delete_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_hapus_menu()
        
        crud_action = WhatsAppCrud.resolve_action(command_name)
        if crud_action in {"CREATE", "READ", "UPDATE", "DELETE"}:
            return self._handle_crud(command)
        
        rule_result = None
        
        try:
            rule_result = self._resolve_rule_intent(raw)
        except Exception:
            logger.exception("Deterministic natural-language resolver gagal")
        if rule_result:
            executed_rule = self._execute_rule_intent(
                command, sender, raw, rule_result
            )
            if executed_rule is not None:
                executed_rule = self._with_opening(executed_rule, raw)
                _intent_key, _op = self._intent_from_rule_result(
                    rule_result
                )
                if _intent_key:
                    self._record_intent_learning(
                        phrase=raw,
                        intent=_intent_key,
                        operation=_op,
                        entity=str(
                            getattr(rule_result, "entity", "") or ""
                        ),
                        action=str(
                            getattr(rule_result, "action", "") or ""
                        ).lower(),
                        confidence=0.9,
                        operation_source="RULE",
                    )
            return executed_rule

        pattern_result = None
        try:
            pattern_result = self._get_intent_pattern_resolver().resolve(raw)
        except Exception:
            logger.exception("IntentPatternResolver gagal untuk: %s", raw)

        if pattern_result:
            intent = pattern_result.get("intent", "")
            intent_map = {
                "laporan penjualan": "laporan penjualan",
                "laporan pengiriman": "laporan pengiriman",
                "laporan produksi": "laporan produksi",
                "laporan piutang": "laporan piutang",
                "piutang": "laporan piutang",
                "list belum pembayaran": "list belum pembayaran",
                "invoice jatuh tempo": "invoice jatuh tempo",
                "laporan": "laporan",
            }
            mapped = intent_map.get(intent)
            if mapped == "laporan":
                return self._show_laporan_menu()
            if mapped:
                pc = SimpleNamespace(
                    command=mapped,
                    raw_text=mapped,
                    parameter=pattern_result.get("parameter"),
                    parameter_type=pattern_result.get("parameter_type"),
                    user_id=getattr(command, "user_id", None) or sender,
                    filters=pattern_result.get("filters") or {},
                )
                return self.handle(pc)

        if sender and raw:
            try:
                from src.config.settings import settings
                assistant_on = bool(
                    getattr(settings, "claude_assistant_enabled", True)
                )
            except Exception:  # noqa: BLE001
                assistant_on = True
            if assistant_on:
                reply = self._assistant_reply_result(sender, raw)
                if reply.get("message"):
                    self._append_history(
                        sender, "assistant", reply.get("message", ""),
                    )
                    self._remember_unrecognized(sender, raw)
                    return reply
        # ============================================================
        # [SMART-SUGGESTION] Fallback terakhir
        # ============================================================
        if (
            nlu_result is not None
            and nlu_result.is_unknown
            and sender
            and not _klarifikasi_labels
        ):
            try:
                smart_labels = _klr.detect_klarifikasi_labels_smart(
                    raw, nlu_result=nlu_result,
                )
            except Exception:
                logger.exception("Smart clarify detection gagal")
                smart_labels = []

            if smart_labels:
                _user_id = (
                    getattr(command, "user_id", None)
                    or self._resolve_active_user_id(sender)
                    or sender
                )
                self.context_manager.set(sender, {
                    "action": _klr.KLARIFIKASI_STATE,
                    "user_id": _user_id,
                    "labels": list(smart_labels),
                    "raw": raw,
                    "attempts": 0,
                })
                return {
                    "status": "CLARIFICATION",
                    "message": _klr.format_menu(smart_labels),
                }

        if sender:
            self._remember_unrecognized(sender, raw)
        return self._unknown_command()
    # ============================================================
    # [CHAT-SCENARIO-DB] DB-driven scenario dispatch — method
    # ============================================================
    def _dispatch_chat_scenario(
        self, raw: str, sender: str, user_id: str,
    ) -> dict | None:
        if not raw:
            return None
        try:
            from src.services.intent_registry import get_registry
            from src.services.query_filter import find_filters as _qf_filters
        except Exception:
            logger.warning(
                "[SCENARIO-DB] import registry gagal; fallback ke hook lama",
            )
            return None
        
        import re as _re
        _raw_clean = " ".join(
            _re.sub(r"[^\w\s]", " ", str(raw).lower()).split()
        )
        try:
            registry = get_registry()
            result = (
                registry.get_parameter(_raw_clean)
                or registry.get_parameter(raw)
            )
        except Exception:
            logger.exception(
                "[SCENARIO-DB] get_parameter gagal untuk raw=%r", raw,
            )
            return None
        
        if result is None:
            return None
        param, ptype = result
        if not ptype:
            return None

        if ptype in {
            "today", "yesterday", "date", "month", "year", "last_days",
            "range", "latest", "name", "due_today", "due_date",
            "due_day", "due_soon", "day",
        }:
            return None

        try:
            spec = registry.get_command(ptype)
        except Exception:
            logger.exception(
                "[SCENARIO-DB] get_command(%s) gagal", ptype,
            )
            return None
        if spec is None:
            return None

        if spec.permission_code:
            try:
                self._authorize(user_id, spec.permission_code)
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{exc}",
                }
        # disni
        try:
            filters = _qf_filters(raw) or {}
        except Exception:
            filters = {}

        _q_raw = str(filters.get("q") or "").strip()
        if _q_raw and " ".join(_q_raw.lower().split()) == " ".join(raw.lower().split()):
            filters.pop("q", None)

        try:
            invoked = spec.invoke(
                raw_text=raw,
                parameter=param,
                parameter_type=ptype,
                filters=filters,
            )
        except Exception:
            logger.exception(
                "[SCENARIO-DB] invoke(%s) gagal", spec.intent_key,
            )
            return None
        if invoked is None:
            return None

        logger.info(
            "[SCENARIO-DB] dispatch OK code=%s user=%s param=%r",
            spec.intent_key, user_id, param,
        )
        self._record_intent_learning(
            phrase=raw,
            intent=spec.intent_key,
            operation="READ",
            confidence=0.95,
            operation_source="SCENARIO_DB",
        )

        self._store_invoice_compact_context(sender, user_id, invoked)
        if spec.intent_key == "laporan_penjualan":
            self._store_penjualan_pagination_context(
                sender, user_id, invoked,
                parameter=param, parameter_type=ptype, filters=filters,
            )
        return invoked

    # ============================================================
    # OPERATIONAL SUBMENU
    # ============================================================
    def _handle_operational_menu(
        self, sender: str, raw: str, context: dict
    ) -> dict:
        sender = str(sender or "").strip()
        user_id = self._resolve_active_user_id(sender)
        if not user_id:
            ctx_uid = str(context.get("user_id") or "").strip()
            if ctx_uid and not ctx_uid.isdigit():
                user_id = ctx_uid

        if not user_id:
            self.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        if raw == "1":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "input_produksi", None)
        if raw == "2":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "input_penjualan", None)
        if raw == "3":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "input_pengiriman", None)
        if raw == "4":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "validasi_cctv", None)
        if raw == "5":
            self.context_manager.clear(sender)
            return start_generic_crud_flow(
                self, sender, user_id, "CREATE", "reject"
            )
        if raw == "6":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "pembuatan_invoice", None)
        if raw == "7":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "input_pembayaran", None)
        if raw == "8":
            self.context_manager.clear(sender)
            return self._dispatch_step_action(sender, "pencairan_komisi", None)
        if raw == "0" or raw.lower() in {"menu", "back", "kembali"}:
            self.context_manager.clear(sender)
            return self._show_menu()
        if raw.lower() in {"batal", "cancel"}:
            self.context_manager.clear(sender)
            return self._show_menu()
        if raw.lower() == "logout":
            return self._handle_logout(sender)
        return {"status": "MENU", "message": self._show_operasional_menu()}

    # ============================================================
    # NLU RESULT → ACTION
    # ============================================================
    def _execute_nlu_result(self, command, sender, raw, result) -> dict | None:
        assistant_reply = getattr(result, "assistant_reply", None)
        layer = str(getattr(result, "layer", "") or "").lower()

        intent = str(getattr(result, "intent", "") or "").strip()

        if layer == "claude_assistant" and assistant_reply:
            return self._assistant_reply_result(
                sender, raw, reply_from_claude=assistant_reply,
            )

        if not intent:
            if assistant_reply:
                return self._assistant_reply_result(
                    sender, raw, reply_from_claude=assistant_reply,
                )
            return None
        normalized = intent.lower()
        user_id = (
            getattr(command, "user_id", None)
            or self._resolve_active_user_id(sender)
            or sender
        )
        slots = getattr(result, "slots", None)
        
        filters: dict[str, Any] = {}
        if slots is not None:
            if getattr(slots, "date_preset", None):
                filters.setdefault("date_preset", slots.date_preset)
            if getattr(slots, "sheet", None):
                filters["sheet"] = slots.sheet
                filters.setdefault("nama_customer", slots.sheet)
            if getattr(slots, "shift", None):
                filters["shift"] = slots.shift
            if getattr(slots, "product", None):
                filters["produk"] = slots.product
            if getattr(slots, "vehicle", None):
                filters["mobil"] = slots.vehicle
            if getattr(slots, "status", None):
                filters["status"] = slots.status
            _mesin = getattr(slots, "machine", None) or getattr(slots, "mesin", None)
            if _mesin:
                filters["mesin"] = _mesin
            _supir = getattr(slots, "driver", None) or getattr(slots, "supir", None)
            if _supir:
                filters["supir"] = _supir

        det_parameter: Any = None
        det_parameter_type: Any = None
        try:
            det = RuleIntentParser().parse(raw)
            if det is not None:
                det_parameter = getattr(det, "parameter", None)
                det_parameter_type = getattr(det, "parameter_type", None)
                for k, v in (getattr(det, "filters", None) or {}).items():
                    filters.setdefault(k, v)
        except Exception:
            logger.exception(
                "RuleIntentParser fallback gagal di _execute_nlu_result "
                "(raw=%r)", raw,
            )
        
        _q_raw = str(filters.get("q") or "").strip()
        if _q_raw and " ".join(_q_raw.lower().split()) == " ".join(raw.lower().split()):
            filters.pop("q", None)

        if det_parameter_type is None and slots is not None:
            dp = str(getattr(slots, "date_preset", "") or "").strip().lower()
            if dp in {"today", "yesterday"}:
                det_parameter_type = dp

        if normalized == "greeting":
            return self._greeting_response(sender, raw, clear_context=False)
        if normalized == "help":
            return self._show_help()
        if normalized == "laporan":
            return self._show_laporan_menu()
        if normalized == "logout":
            return self._handle_logout(sender)

        if normalized == "kelola":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "update_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_kelola_menu()
        if normalized == "hapus":
            if sender:
                self.context_manager.set(
                    sender,
                    {
                        "action": "delete_menu",
                        "user_id": self._resolve_active_user_id(sender) or sender,
                    },
                )
            return self._show_hapus_menu()

        if normalized == "laporan audit":
            try:
                self._authorize(user_id, "audit_log.read")
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
            try:
                from src.services.audit_service import AuditService
                records = AuditService().list(limit=20)
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{exc}"}
            if not records:
                return {
                    "status": "SUCCESS",
                    "message": empty_state("Audit log masih kosong."),
                }
            lines = [
                f"📋 *AUDIT LOG* (menampilkan {len(records)} entri terbaru)",
                SEPARATOR_LIGHT,
                "",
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

        # ============================================================
        # [GENAI-DB-ONLY]
        # ============================================================
        if det_parameter_type is None and raw:
            try:
                from src.services import query_filter as _qf
                _qp, _qf_ptype = _qf.find_parameter(raw)
                if _qf_ptype:
                    det_parameter = _qp
                    det_parameter_type = _qf_ptype
            except Exception:
                logger.debug(
                    "qf.find_parameter fallback gagal (raw=%r)", raw,
                    exc_info=True,
                )

        # ============================================================
        # [INTENT-REGISTRY] DB-first dispatch (single source of truth).
        # ============================================================
        try:
            from src.services.intent_registry import get_registry as _get_reg
            _registry = _get_reg()
            _spec = _registry.get_command(normalized)
        except Exception:
            _spec = None

        if _spec is not None:
            try:
                if _spec.permission_code:
                    self._authorize(user_id, _spec.permission_code)
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}

            _db_result = _spec.invoke(
                raw_text=raw,
                parameter=det_parameter,
                parameter_type=det_parameter_type,
                filters=filters,
            )
            
            if _db_result is not None:
                if (
                    normalized == "laporan piutang"
                    and isinstance(_db_result, dict)
                    and _db_result.get("compact_list")
                ):
                    self.context_manager.set(sender, {
                        "action": "piutang_compact_pending",
                        "user_id": user_id,
                        "compact_list": _db_result["compact_list"],
                    })
                # [FIX-REQUEST01-PENJUALAN-PAGE]
                if normalized == "laporan penjualan" and isinstance(_db_result, dict):
                    self._store_penjualan_pagination_context(
                        sender, user_id, _db_result,
                        parameter=det_parameter,
                        parameter_type=det_parameter_type,
                        filters=filters,
                    )
                return _db_result
            
        return None
    
    # ============================================================
    # CRUD HANDLER
    # ============================================================
    def _handle_crud(self, command):
        try:
            raw_text = (
                getattr(command, "raw_text", None)
                or getattr(command, "command", "")
            )
            crud_cmd = WhatsAppCrud.parse(raw_text)
            if crud_cmd is None:
                return self._show_menu()
            user_id = getattr(command, "user_id", None)
            if not user_id:
                return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
            result = self.crud.execute(crud_cmd, user_id=user_id)
            if result.get("status") in ("HELP", "MENU"):
                return {
                    "status": result["status"],
                    "message": result.get("message", ""),
                }
            if result.get("status") == "SUCCESS":
                data = result.get("data")
                if data is None:
                    message = (
                        f"✅ {result.get('operation')} "
                        f"{result.get('entity')} berhasil!"
                    )
                elif isinstance(data, list):
                    message = (
                        self._format_daftar(result.get("entity"), data)
                        if data
                        else empty_state(
                            f"Tidak ada data {result.get('entity')} ditemukan."
                        )
                    )
                    if message is None:
                        message = self._format_crud_data(data)
                else:
                    message = self._format_crud_data(data)
                return {
                    "status": "SUCCESS",
                    "message": message,
                    "data": data,
                }
            return {
                "status": "ERROR",
                "message": result.get(
                    "message", "Terjadi kesalahan pada CRUD."
                ),
            }
        except PermissionError as e:
            return {"status": "ERROR", "message": f"{ERR}{str(e)}"}
        except ValueError as e:
            return {
                "status": "ERROR",
                "message": f"{ERR}{str(e)}\n\n{self._show_menu()['message']}",
            }
        except Exception as e:
            logger.exception("CRUD handler gagal")
            return {
                "status": "ERROR",
                "message": f"{ERR}Terjadi kesalahan: {str(e)}",
            }

    # ============================================================
    # LOGOUT
    # ============================================================
    def _handle_logout(self, sender: str):
        sender = str(sender or "").strip()
        if sender:
            self.context_manager.clear(sender)
            try:
                session = self.session_manager.get_by_sender(sender)
                if session is not None:
                    self.session_manager.revoke(session.session_id)
            except Exception:
                logger.exception(
                    "Gagal revoke session user=%s saat logout", sender
                )
        return {"status": "LOGOUT", "message": LOGOUT_MSG}

    # ============================================================
    # MENU & HELP
    # ============================================================
    def _show_menu(self) -> dict:
        return {"status": "MENU", "message": WhatsAppUI.main_menu()}

    def _show_operasional_menu(self) -> str:
        from src.whatsapp import entity_recommendations as _rec
        return _rec.format_input_menu()

    @staticmethod
    def _data_menu(title: str, items: list[str]) -> dict:
        return {
            "status": "MENU",
            "message": WhatsAppUI.data_menu(title, items),
        }

    def _show_laporan_menu(self) -> dict:
        from src.whatsapp import entity_recommendations as _rec
        return {
            "status": "MENU",
            "message": _rec.format_read_menu(),
        }

    def _show_kelola_menu(self) -> dict:
        from src.whatsapp import entity_recommendations as _rec
        return {
            "status": "MENU",
            "message": _rec.format_kelola_menu(),
        }

    def _show_hapus_menu(self) -> dict:
        from src.whatsapp import entity_recommendations as _rec
        return {
            "status": "MENU",
            "message": _rec.format_hapus_menu(),
        }

    def _authorize_report(self, user_id: str, permission_code: str) -> None:
        self._authorize(user_id, permission_code)

    # ============================================================
    # [MENU-ORDER] Submenu data (LIHAT / KELOLA / HAPUS)
    # ============================================================
    def _handle_data_submenu(
        self, sender: str, raw: str, context: dict
    ) -> dict:
        action = context.get("action")
        user_id = self._resolve_active_user_id(sender)
        if not user_id:
            ctx_uid = str(context.get("user_id") or "").strip()
            if ctx_uid and not ctx_uid.isdigit():
                user_id = ctx_uid
        if not user_id:
            self.context_manager.clear(sender)
            return {"status": "ERROR", "message": f"{SESSION_INVALID}"}
        
        if raw.lower() == "logout":
            return self._handle_logout(sender)
        if raw == "0" or raw.lower() in {"menu", "back", "kembali"}:
            self.context_manager.clear(sender)
            return self._show_menu()
        if raw.lower() in {"batal", "cancel"}:
            self.context_manager.clear(sender)
            return self._show_menu()

        maps = {
            "read_menu": {
                "1": "production",  "2": "penjualan",   "3": "delivery",
                "4": "invoice",     "5": "reject",      "6": "receivable",
                "7": "payment",     "8": "commission",  "9": "audit_log",
            },
            "update_menu": {
                "1":  "user",        "2":  "role",        "3":  "permission",
                "4":  "user_role",   "5":  "user_scope",  "6":  "category",
                "7":  "unit",        "8":  "customer",    "9":  "product",
                "10": "penjualan",   "11": "invoice",     "12": "payment",
                "13": "penerimaan",  "14": "commission",  "15": "delivery",
                "16": "reject",      "17": "production",  "18": "request",
                "19": "output",
            },
            "delete_menu": {
                "1":  "user",        "2":  "role",        "3":  "permission",
                "4":  "user_role",   "5":  "user_scope",  "6":  "category",
                "7":  "unit",        "8":  "customer",    "9":  "product",
                "10": "penjualan",   "11": "invoice",     "12": "payment",
                "13": "penerimaan",  "14": "commission",  "15": "delivery",
                "16": "reject",      "17": "production",  "18": "request",
                "19": "output",
            },
        }
        
        entity = maps[action].get(raw)
        if not entity:
            if not str(raw).strip().isdigit():
                self.context_manager.clear(sender)
                return None
            menu = (
                self._show_laporan_menu()
                if action == "read_menu"
                else self._show_kelola_menu()
                if action == "update_menu"
                else self._show_hapus_menu()
            )
            return {
                "status": "MENU",
                "message": f"{ERR}Pilihan tidak valid.\n\n" + menu["message"],
            }

        if action == "read_menu" and entity == "receivable":
            self.context_manager.clear(sender)
            try:
                self._authorize_report(user_id, "invoice.read")
                return self.invoice_report.due_today()
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

        if action == "read_menu" and entity == "payment":
            self.context_manager.clear(sender)
            try:
                self._authorize_report(user_id, "pembayaran.read")
                return self.pembayaran_report.generate(
                    None, None, filters={}
                )
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

        if action == "read_menu" and entity == "audit_log":
            self.context_manager.clear(sender)
            try:
                self._authorize_report(user_id, "audit_log.read")
                from src.services.audit_service import AuditService
                records = AuditService().list(limit=20)
                if not records:
                    return {
                        "status": "SUCCESS",
                        "message": empty_state("Audit log masih kosong."),
                    }
                lines = [
                    f"📋 *AUDIT LOG* (menampilkan {len(records)} entri terbaru)",
                    SEPARATOR_LIGHT,
                    "",
                ]
                for r in records[-20:]:
                    lines.append(
                        f"• {r.get('timestamp', '-')[:19]} · "
                        f"{r.get('action', '-')} · "
                        f"{r.get('entity_type', '-')}/"
                        f"{r.get('entity_id', '-')} "
                        f"(actor={r.get('user_id', '-')})"
                    )
                lines.append(SEPARATOR_LIGHT)
                return {"status": "SUCCESS", "message": "\n".join(lines)}
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

        if action == "read_menu":
            self.context_manager.clear(sender)
            report_handlers: dict[str, tuple[str, Any]] = {
                "production": (
                    "produksi.read",
                    lambda: self.production_report.generate(
                        None, None, filters={}
                    ),
                ),
                "penjualan": (
                    "penjualan.read",
                    lambda: self.penjualan_report.generate(
                        None, None, filters={}
                    ),
                ),
                "delivery": (
                    "pengiriman.read",
                    lambda: self.delivery_report.generate(
                        None, None, filters={}
                    ),
                ),
                "invoice": (
                    "invoice.read",
                    lambda: self.invoice_report.generate(
                        None, None, filters={}
                    ),
                ),
                "reject": (
                    "riject.read",
                    lambda: self.riject_report.generate(
                        None, None, filters={}
                    ),
                ),
                "commission": (
                    "komisi.read",
                    lambda: self.komisi_report.generate(
                        None, None, filters={}
                    ),
                ),
            }
            handler = report_handlers.get(entity)
            if handler is None:
                return {
                    "status": "ERROR",
                    "message": (
                        f"{ERR}Jenis laporan tidak dikenali: {entity}"
                    ),
                }
            permission, generate = handler
            try:
                self._authorize_report(user_id, permission)
                return generate()
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{str(exc)}",
                }
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}

        operation = "UPDATE" if action == "update_menu" else "DELETE"
        return start_generic_crud_flow(
            self, sender, user_id, operation, entity
        )

    def _start_generic_crud_flow(self, sender, user_id, operation, entity):
        return start_generic_crud_flow(
            self, sender, user_id, operation, entity
        )

    def _handle_generic_crud_context(self, sender, raw, context):
        return handle_generic_crud_context(self, sender, raw, context)

    @staticmethod
    def _format_crud_data(data) -> str:
        if data is None:
            return "Tidak ada data tambahan."
        rendered = detail_renderer(data)
        if rendered is not None:
            return rendered
        if isinstance(data, list):
            return generic_list_renderer(data)
        return str(data)

    @staticmethod
    def _format_daftar(entity: str, data) -> str | None:
        return list_renderer(entity, data)

    def _show_help(self) -> dict:
        return {
            "status": "HELP",
            "message": (
                "*❓ BANTUAN SISTEM SISTADIM*\n"
                f"{SEPARATOR_LIGHT}\n\n"
                "*📋 PERINTAH YANG TERSEDIA:*\n\n"
                "*1. LAPORAN*\n"
                "   HALLO / SIAPA SAYA / ROLE SAYA / PERMISSION SAYA\n"
                "   DAFTAR PRODUK / DAFTAR CUSTOMER\n"
                "   LAPORAN PENGIRIMAN [hari ini/DD-MM-YYYY]\n"
                "   LAPORAN PRODUKSI [hari ini/DD-MM-YYYY]\n"
                "   LAPORAN PRODUKSI [hari ini] PER SHIFT/PRODUK\n"
                "   LAPORAN PIUTANG [bulan MM-YYYY/tahun YYYY]\n"
                "   LAPORAN RIJECT / LAPORAN CCTV\n"
                "   LIST BELUM PEMBAYARAN\n"
                "   INVOICE JATUH TEMPO / LAPORAN INVOICE JATUH TEMPO\n"
                "   INVOICE REPORT [summary/detail/custom:field1,field2]\n\n"
                "*2. MENU DATA*\n"
                "   1️⃣ Input Data Operasional = CREATE\n"
                "   2️⃣ Lihat Laporan = READ\n"
                "   3️⃣ Kelola Data = UPDATE\n"
                "   4️⃣ Hapus Data = DELETE\n\n"
                "   Data operasional: Produksi, Penjualan, Pengiriman,\n"
                "   Validasi Admin CCTV, Riject, Pembuatan Invoice,\n"
                "   Pembayaran, Pencairan Komisi.\n\n"
                "   Laporan: Produksi, Penjualan, Pengiriman, Invoice,\n"
                "   Riject, Jatuh tempo, Pembayaran, Komisi, Audit Log.\n\n"
                "   Kelola/Hapus data (19 item): User, Role, Permission,\n"
                "   User Role, User Scope, Kategori, Satuan, Customer,\n"
                "   Produk, Penjualan, Invoice, Pembayaran, Penerimaan,\n"
                "   Komisi, Pengiriman, Riject, Produksi, Request, Output.\n\n"
                "*3. NAVIGASI*\n"
                "   MENU   - Tampilkan menu utama\n"
                "   HELP   - Tampilkan bantuan ini\n"
                "   LOGOUT - Keluar dari sistem\n\n"
                f"{SEPARATOR_LIGHT}\n"
                "💡 Contoh: READ customer"
            )
        }

    def _handle_whoami(self, user_id: str, sender: str) -> dict:
        if not str(user_id or "").strip() and self.session_manager is not None:
            try:
                session = self.session_manager.get_by_sender(sender)
                user_id = session.user_id if session else None
            except Exception:
                logger.exception("Gagal resolve user_id untuk whoami")
                user_id = None
        if not str(user_id or "").strip():
            return {
                "status": "AUTHENTICATION_REQUIRED",
                "message": (
                    f"🔒 Anda belum terautentikasi. {MENU_PROMPT_LOGIN}"
                ),
            }
        user = self.user_service.get_user_by_id(user_id) or {}
        nama = (
            user.get("nama")
            or user.get("nama_lengkap")
            or user.get("name")
            or "-"
        )
        username = user.get("username") or "-"
        role_names: list[str] = []
        permission_codes: list[str] = []
        role_lookup_failed = False
        permission_lookup_failed = False
        authorization = getattr(self.access_manager, "authorization", None)
        if authorization is not None:
            try:
                role_names = [
                    str(
                        r.get("role_name")
                        or r.get("nama_role")
                        or r.get("role_id")
                        or ""
                    )
                    for r in (authorization.roles(user_id) or [])
                ]
            except Exception:
                logger.exception(
                    "Gagal memuat roles untuk whoami user=%s", user_id
                )
                role_lookup_failed = True
            try:
                permission_codes = [
                    str(c)
                    for c in (authorization.permission_codes(user_id) or [])
                ]
            except Exception:
                logger.exception(
                    "Gagal memuat permissions untuk whoami user=%s", user_id
                )
                permission_lookup_failed = True
        if role_names:
            role_txt = ", ".join([n for n in role_names if n]) or "-"
        elif role_lookup_failed:
            role_txt = "(gagal memuat)"
        else:
            role_txt = "-"
        if permission_codes:
            perm_txt = "\n".join(
                f"• {p}" for p in sorted(set(permission_codes))
            )
        elif permission_lookup_failed:
            perm_txt = "• (gagal memuat — silakan coba lagi)"
        else:
            perm_txt = "• (tidak ada)"
        return {
            "status": "IDENTITY",
            "user_id": str(user_id),
            "message": (
                "🪪 INFO AKUN\n"
                f"{SEPARATOR_LIGHT}\n"
                f"Nama     : {nama}\n"
                f"Username : {username}\n"
                f"ID User  : {user_id}\n"
                f"Role     : {role_txt}\n\n"
                "🛡️ PERMISSION:\n"
                f"{perm_txt}"
            ),
        }

    def _resolve_rule_intent(self, raw_text: str):
        return RuleIntentParser().parse(raw_text)

    def _execute_rule_intent(self, command, sender: str, raw: str, parsed):
        action = parsed.action
        entity = parsed.entity
        parameter = parsed.parameter
        parameter_type = parsed.parameter_type
        user_id = (
            getattr(command, "user_id", None)
            or self._resolve_active_user_id(sender)
            or sender
        )
        pc = SimpleNamespace(
            raw_text=raw,
            parameter=parameter,
            parameter_type=parameter_type,
            user_id=user_id,
            filters=getattr(parsed, "filters", None) or {},
        )

        if action == "GREETING":
            return self._greeting_response(sender, raw, clear_context=False)
        if action == "MENU":
            return self._show_menu()
        if action == "HELP":
            return self._show_help()
        if action == "LOGOUT":
            return self._handle_logout(sender)
        if action == "WHOAMI":
            return self._handle_whoami(user_id, sender)
        if action == "INPUT" and entity:
            if entity == "penjualan":
                return self._dispatch_step_action(
                    sender, "input_penjualan", None
                )
            if entity == "produksi":
                return self._dispatch_step_action(
                    sender, "input_produksi", None
                )
            if entity == "pengiriman":
                return self._dispatch_step_action(
                    sender, "input_pengiriman", None
                )
        if action in {"CREATE", "READ", "UPDATE", "DELETE"} and entity:
            from src.whatsapp.crud import CrudCommand
            if action == "DELETE" and not parsed.record_id:
                return {
                    "status": "ERROR",
                    "message": (
                        f"{ERR}ID data wajib disebutkan untuk DELETE."
                    ),
                }
            if action == "UPDATE" and (
                not parsed.record_id or not parsed.data
            ):
                return {
                    "status": "ERROR",
                    "message": (
                        f"{ERR}UPDATE membutuhkan ID dan minimal satu "
                        "perubahan."
                    ),
                }
            if action == "CREATE" and not parsed.data:
                return start_generic_crud_flow(
                    self, sender, user_id, "CREATE", entity
                )
            try:
                if action == "DELETE":
                    self.context_manager.set(
                        sender,
                        {
                            "action": "generic_delete",
                            "user_id": user_id,
                            "operation": "DELETE",
                            "entity": entity,
                            "stage": "delete_confirm",
                            "record_id": parsed.record_id,
                        },
                    )
                    return {
                        "status": "CRUD_DELETE_CONFIRM",
                        "message": (
                            f"⚠️ Yakin menghapus {entity.upper()} "
                            f"dengan ID {parsed.record_id}?\n"
                            "Balas YA untuk konfirmasi, TIDAK untuk batal."
                        ),
                    }
                result = self.crud.execute(
                    CrudCommand(
                        action,
                        entity,
                        record_id=parsed.record_id,
                        data=parsed.data,
                        filters=getattr(parsed, "filters", None) or {},
                    ),
                    user_id=user_id,
                )
                self.context_manager.clear(sender)
                payload = result.get("data")
                if action == "READ" and not parsed.record_id:
                    daftar = self._format_daftar(entity, payload)
                    if daftar is not None:
                        return {
                            "status": "SUCCESS",
                            "message": daftar,
                            "data": payload,
                        }
                return {
                    "status": "SUCCESS",
                    "message": (
                        f"✅ {action} {entity.upper()} berhasil.\n\n"
                        f"{self._format_crud_data(payload)}"
                    ),
                    "data": payload,
                }
            except PermissionError as exc:
                return {
                    "status": "ACCESS_DENIED",
                    "message": f"{ERR}{str(exc)}",
                }
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{str(exc)}"}
        if action == "INVOICE_DUE":
            filters = dict(getattr(parsed, "filters", None) or {})
            filters.setdefault("due", True)

            ptype = parameter_type

            has_name_filter = bool(
                filters.get("nama_customer")
                or filters.get("customer")
                or filters.get("agen")
                or filters.get("sheet")
                or filters.get("q")
            )
            if ptype in (None, "", "today", "due_today") and not has_name_filter:
                try:
                    return self.invoice_report.due_window()
                except AttributeError:
                    return self.invoice_report.generate(
                        None, "due_today", filters=filters,
                    )

            if ptype in (None, "", "today"):
                ptype = "due_today"
                parameter = None
            elif ptype == "yesterday":
                ptype = "due_date"
                parameter = (
                    datetime.now() - timedelta(days=1)
                ).strftime("%d-%m-%Y")
            elif ptype == "date" and parameter:
                ptype = "due_date"

            return self.invoice_report.generate(
                parameter, ptype, filters=filters
            )
        if action == "UNPAID_LIST":
            pc.command = "list belum pembayaran"
            pc.raw_text = pc.command
            pc.filters = getattr(parsed, "filters", None) or {}
            return self.handle(pc)
        
        if action in {"REPORT", "DAILY_REPORT"} and entity:
            if entity == "invoice":
                try:
                    self._authorize(user_id, "invoice.read")
                except PermissionError as exc:
                    return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
                return self.invoice_report.generate(
                    parameter, parameter_type,
                    filters=getattr(parsed, "filters", None) or {},
                )

            pc.command = f"laporan {entity}"
            pc.raw_text = raw
            pc.parameter = parameter
            pc.parameter_type = parameter_type
            pc.filters = getattr(parsed, "filters", None) or {}
            return self.handle(pc)
        
        
        
        if action == "REPORT_LATEST":
            try:
                uid = user_id or sender
                self._authorize(uid, "invoice.read")
                piutang_msg = self.piutang_report.generate(
                    None, None, filters={},
                ).get("message", "")
                try:
                    invoice_msg = self.invoice_report.due_window().get(
                        "message", "",
                    )
                except AttributeError:
                    invoice_msg = self.invoice_report.generate(
                        None, "due_today", filters={},
                    ).get("message", "")
                combined = (
                    f"{piutang_msg}\n\n{SEPARATOR_LIGHT}\n\n{invoice_msg}"
                )
                return {"status": "SUCCESS", "message": combined}
            except PermissionError as exc:
                return {"status": "ACCESS_DENIED", "message": f"{ERR}{exc}"}
            except Exception as exc:
                return {"status": "ERROR", "message": f"{ERR}{exc}"}
        if action == "REPORT_MENU":
            return self._show_laporan_menu()
        return None

    # ============================================================
    # LEARNING CHATBOT
    # ============================================================
    def _get_intent_pattern_resolver(self) -> IntentPatternResolver:
        if self._intent_pattern_resolver is None:
            self._intent_pattern_resolver = IntentPatternResolver()
        return self._intent_pattern_resolver

    def _get_intent_parser(self) -> IntentParser:
        if self._intent_parser is None:
            self._intent_parser = IntentParser()
        return self._intent_parser

    def _get_command_interpreter(self) -> CommandInterpreter:
        if self._command_interpreter is None:
            self._command_interpreter = CommandInterpreter()
        return self._command_interpreter

    def _get_memory_manager(self):
        if self._memory_manager is None:
            from src.chatbot.memory import MemoryManager
            self._memory_manager = MemoryManager()
        return self._memory_manager

    def _remember_unrecognized(self, sender: str, raw: str) -> None:
        sender = str(sender or "").strip()
        raw = " ".join(str(raw or "").strip().split())
        if not sender or not raw:
            return
        try:
            memory = self._get_memory_manager().get_user_memory(sender)
            previous = memory.get("unrecognized_messages", [])
            messages = list(previous) if isinstance(previous, list) else []
            messages.append(raw)
            self._get_memory_manager().update_memory(
                sender, {"unrecognized_messages": messages[-10:]}
            )
        except Exception:
            logger.warning(
                "Gagal menyimpan konteks perintah tidak dikenali sender=%s",
                sender,
                exc_info=True,
            )

    def _unknown_command(self) -> dict:
        return {
            "status": "UNKNOWN",
            "message": (
                f"{ERR}Perintah tidak dikenali.\n\n"
                "Gunakan *MENU* untuk melihat daftar perintah, "
                "atau *HELP* untuk bantuan."
            ),
        }


__all__ = ["WhatsAppCommandHandler"]
