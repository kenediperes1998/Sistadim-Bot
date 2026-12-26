# /home/nitesane98/Documents/Sistadim-ERP/api/routes/whatsapp_live.py

from __future__ import annotations

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
import json
import logging
import hashlib
import queue
import threading
import time
import uuid
from collections import deque
from types import SimpleNamespace

from src.database.repository import GoogleSheetsRepository
from src.database.connection import get_database_client as get_client, circuit_is_open
from src.core.exceptions import GatewayError
from src.auth.runtime import (
    session_manager,
    authentication,
    auth_service,
    access_manager,
    cached_identity,
    set_identity,
)
from src.auth.rbac import rbac
from src.services.user_service import UserService
from src.ui import (
    GREETING_ACTIVE,
    IDENTITY_FAILED,
    greeting_block,
    greeting_by_time,
    is_time_greeting,
)
from src.whatsapp.webhook import WhatsAppWebhook
from src.whatsapp.sender import WhatsAppSender
from src.whatsapp.client import WhatsAppClient
from src.whatsapp.onboarding import OnboardingHandler
from src.whatsapp.command_handler import WhatsAppCommandHandler
from src.whatsapp.request_log import (
    enqueue_request_received,
    enqueue_request_processing,
    enqueue_request_final,
    find_request,
    record_interaction_error,
)
from src.config.settings import settings
from src.chatbot.conversation_state import ConversationState
from src.core.phone import (
    normalize_whatsapp_phone,
    is_lid,
    resolve_identity_phone,
)

router = APIRouter()
logger = logging.getLogger(__name__)
SOURCE_BUILD = "2026-09-23-step2-fast-ack-worker"
logger.info("=== SOURCE BUILD ACTIVE: %s ===", SOURCE_BUILD)

_GREETING_WORDS: frozenset[str] = frozenset({
    "hi", "hai", "halo", "hello", "hallo", "hei",
    "pagi", "siang", "sore", "malam",
    "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
    "assalamualaikum", "assalamu alaikum", "salam",
    "permisi",
})

_ERR_MSG_GATEWAY = (
    "Maaf, sistem sedang sibuk. Silakan coba beberapa saat lagi."
)
_ERR_MSG_GENERIC = (
    "Maaf, pesan Anda belum bisa diproses saat ini. "
    "Silakan coba lagi atau ketik *MENU* untuk melihat opsi yang tersedia."
)
_ERR_MSG_INACTIVE = (
    "Akun Anda belum aktif. Silakan hubungi administrator untuk proses aktivasi."
)


_WEBHOOK_DEDUP_TTL_SECONDS = 300
_WEBHOOK_SHORT_TTL_SECONDS = 120
_webhook_seen: dict[str, float] = {}
_webhook_seen_lock = threading.Lock()


_WORKER_QUEUE_MAX = 256
_worker_queue: queue.Queue | None = None
_worker_lock = threading.Lock()
_worker_started = False
_REAL_THREAD = threading.Thread

_DLQ_MAXLEN = 256
_dlq: deque[dict] = deque(maxlen=_DLQ_MAXLEN)
_dlq_lock = threading.Lock()


def _push_dlq(job: dict, error: str) -> None:
    """[E.1] Simpan job gagal agar tidak hilang diam-diam."""
    entry = {
        "request_id": str(job.get("request_id") or "") if isinstance(job, dict) else "",
        "error": str(error)[:500],
        "timestamp": time.time(),
        "job_keys": sorted(job.keys()) if isinstance(job, dict) else [],
    }
    with _dlq_lock:
        _dlq.append(entry)
    with _METRICS_LOCK:
        _METRICS["total_dlq"] += 1


def _dlq_snapshot() -> list[dict]:
    with _dlq_lock:
        return list(_dlq)

def _worker_disabled() -> bool:
    return threading.Thread is not _REAL_THREAD


def _persist_job_failure(job: dict, exc: BaseException, source: str) -> None:
    try:
        event = job.get("event") if isinstance(job, dict) else None
        sender = (
            str(getattr(event, "sender", "") or "")
            if event is not None else ""
        )
        request_id = (
            str(job.get("request_id") or "") if isinstance(job, dict) else ""
        )
        record_interaction_error(
            "webhook_job_failed",
            request_id=request_id,
            sender_phone=sender,
            module="whatsapp",
            action=source,
            error=f"{type(exc).__name__}: {exc}",
        )
    except Exception:
        logger.warning(
            "DLQ webhook_job_failed gagal source=%s request_id=%s",
            source,
            job.get("request_id") if isinstance(job, dict) else "",
            exc_info=True,
        )

def _ensure_worker() -> queue.Queue:
    global _worker_queue, _worker_started
    with _worker_lock:
        if _worker_queue is None:
            _worker_queue = queue.Queue(maxsize=_WORKER_QUEUE_MAX)
        if not _worker_started and threading.Thread is _REAL_THREAD:
            _worker_started = True
            worker = threading.Thread(
                target=_worker_loop,
                name="whatsapp-webhook-worker",
                daemon=True,
            )
            worker.start()
        return _worker_queue

def _worker_loop() -> None:
    worker = _worker_queue
    if worker is None:
        return
    while True:
        job = worker.get()
        try:
            _run_webhook_job(job)
        except Exception as exc:
            logger.error(
                "Webhook background job gagal tak terduga request_id=%s",
                job.get("request_id"), exc_info=True,
            )
            with _METRICS_LOCK:
                _METRICS["total_errors"] += 1
            _persist_job_failure(job, exc, source="worker")  # [E.1]
        finally:
            worker.task_done()

def _submit_webhook_job(job: dict) -> str:
    if _worker_disabled():
        _safe_run_webhook_job(job)
        return "inline"
    worker = _ensure_worker()
    try:
        worker.put_nowait(job)
        return "queued"
    except queue.Full:
        logger.warning(
            "Webhook worker queue penuh; proses inline request_id=%s",
            job.get("request_id"),
        )
        with _METRICS_LOCK:
            _METRICS["total_inline_fallback"] += 1
        _safe_run_webhook_job(job)
        return "inline"

def _safe_run_webhook_job(job: dict) -> None:
    try:
        _run_webhook_job(job)
    except Exception as exc:
        logger.error(
            "Webhook background job gagal (inline) request_id=%s: %s",
            job.get("request_id"), exc, exc_info=True,
        )
        with _METRICS_LOCK:
            _METRICS["total_errors"] += 1
        _persist_job_failure(job, exc, source="inline")


_METRICS_LOCK = threading.Lock()
_METRICS = {
    "webhook_ack_ms": deque(maxlen=256),
    "queue_wait_ms": deque(maxlen=256),
    "total_accepted": 0,
    "total_processed": 0,
    "total_errors": 0,
    "total_inline_fallback": 0,
    "total_dlq": 0,
}


def _record_accepted() -> None:
    with _METRICS_LOCK:
        _METRICS["total_accepted"] += 1


def _latency_summary(values):
    if not values:
        return {"count": 0}
    ordered = sorted(values)
    n = len(ordered)
    return {
        "count": n,
        "min_ms": round(ordered[0], 1),
        "p50_ms": round(ordered[min(n - 1, int(n * 0.50))], 1),
        "p95_ms": round(ordered[min(n - 1, int(n * 0.95))], 1),
        "max_ms": round(ordered[-1], 1),
    }

def _metrics_snapshot() -> dict:
    with _METRICS_LOCK:
        ack = list(_METRICS["webhook_ack_ms"])
        wait = list(_METRICS["queue_wait_ms"])
        accepted = _METRICS["total_accepted"]
        processed = _METRICS["total_processed"]
        errors = _METRICS["total_errors"]
        inline = _METRICS["total_inline_fallback"]
        dlq_count = _METRICS["total_dlq"]
    with _dlq_lock:
        dlq_size = len(_dlq)
    return {
        "webhook_ack_ms": _latency_summary(ack),
        "queue_wait_ms": _latency_summary(wait),
        "total_accepted": accepted,
        "total_processed": processed,
        "total_errors": errors,
        "total_inline_fallback": inline,
        "total_dlq": dlq_count,
        "dlq_size": dlq_size,
    }


def _webhook_response(*, ok: bool, message: str = "", data: dict | None = None,
                      status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        {"ok": ok, "message": message, "data": data or {}},
        status_code=status_code,
    )


def _send_direct_error(recipient: str, message: str) -> bool:
    if not recipient:
        return False
    try:
        whatsapp_sender.send(recipient, message)
        return True
    except Exception as exc:
        logger.warning(
            "Gagal mengirim pesan error langsung ke WhatsApp recipient=%s: %s",
            recipient, exc, exc_info=True,
        )
        return False

def _dispatch_send(
    recipient: str,
    payload,
    *,
    context: dict | None = None,
) -> None:
    if isinstance(payload, dict):
        message = str(payload.get("message") or "")
        reply = None
        try:
            from src.whatsapp.keyboard_policy import resolve_reply
            reply = resolve_reply(payload, context=context)
        except Exception:
            logger.warning(
                "[CUSTOM-KEYBOARD] resolve_reply gagal; fallback teks.",
                exc_info=True,
            )
            reply = None
        if reply is not None:
            try:
                whatsapp_sender.send_reply(recipient, reply)
                return
            except Exception:
                logger.warning(
                    "[CUSTOM-KEYBOARD] send_reply gagal; fallback teks.",
                    exc_info=True,
                )
        if message:
            whatsapp_sender.send(recipient, message)
        return

    text = str(payload or "")
    if text:
        whatsapp_sender.send(recipient, text)


def _event_key(event) -> str:
    if event.message_id:
        return f"message_id:{event.message_id}"
    raw = event.raw or {}
    canonical = repr(sorted((str(k), repr(v)) for k, v in raw.items()))
    exact = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"payload:{exact}"


def _is_duplicate_event(event) -> bool:
    key = _event_key(event)
    now = time.monotonic()
    normalized = " ".join((event.text or "").strip().lower().split())
    short_key = None
    if normalized:
        short_source = f"{event.sender}|{normalized}"
        short_key = "short:" + hashlib.sha256(short_source.encode("utf-8")).hexdigest()
    with _webhook_seen_lock:
        expired = [k for k, expires_at in _webhook_seen.items() if expires_at <= now]
        for k in expired:
            _webhook_seen.pop(k, None)
        if key in _webhook_seen:
            return True
        if short_key and short_key in _webhook_seen:
            return True
        _webhook_seen[key] = now + _WEBHOOK_DEDUP_TTL_SECONDS
        if short_key:
            _webhook_seen[short_key] = now + _WEBHOOK_SHORT_TTL_SECONDS
        return False


class MultiWorksheetRepository:
    def __init__(self):
        self._cache = {}

    def get_worksheet_repo(self, worksheet_name: str):
        if worksheet_name not in self._cache:
            self._cache[worksheet_name] = GoogleSheetsRepository(worksheet_name)
        return self._cache[worksheet_name]

    def get_all(self, worksheet_name: str):
        return self.get_worksheet_repo(worksheet_name).all()

    def get_by_id(self, worksheet_name: str, id_column: str, id_value: str):
        return self.get_worksheet_repo(worksheet_name).get_by_id(id_column, id_value)

    def create(self, worksheet_name: str, data: dict):
        return self.get_worksheet_repo(worksheet_name).insert(data)

    def update(self, worksheet_name: str, id_column: str, id_value: str, data: dict):
        return self.get_worksheet_repo(worksheet_name).update_by_id(id_column, id_value, data)

    def delete(self, worksheet_name: str, id_column: str, id_value: str):
        return self.get_worksheet_repo(worksheet_name).delete_by_id(id_column, id_value)


repository = MultiWorksheetRepository()
user_service = UserService()

client = WhatsAppClient()
whatsapp_sender = WhatsAppSender(client=client)

onboarding_handler = OnboardingHandler(
    auth_service=auth_service,
    authentication=authentication,
    session_manager=session_manager,
    user_service=user_service,
    access_manager=access_manager,
)

command_handler = WhatsAppCommandHandler(
    repository=repository,
    user_service=user_service,
    access_manager=access_manager,
    session_manager=session_manager,
)

webhook = WhatsAppWebhook()


@router.post("/webhook")
async def whatsapp_webhook(request: Request):
    t0 = time.perf_counter()
    sender_for_recovery: str = ""
    try:
        raw_body = await request.body()
        webhook_secret = request.headers.get("X-Webhook-Secret")
        webhook_signature = request.headers.get("X-OpenWA-Signature")
        if not webhook.verify_signature(raw_body, webhook_secret, webhook_signature):
            logger.warning(
                "Rejected OpenWA webhook: invalid webhook authentication "
                "header_present=%s hmac_header_present=%s",
                bool(webhook_secret), bool(webhook_signature),
            )
            try:
                from src.whatsapp.request_log import record_interaction_error
                client_host = ""
                try:
                    client_host = str(getattr(request.client, "host", "") or "")
                except Exception:
                    client_host = ""
                record_interaction_error(
                    "webhook_rejected",
                    module="whatsapp",
                    action="webhook_auth",
                    sender_phone=client_host,
                    error="invalid_webhook_authentication",
                    payload={
                        "header_present": bool(webhook_secret),
                        "hmac_header_present": bool(webhook_signature),
                        "client": client_host,
                        "session_id": str(
                            request.headers.get("X-OpenWA-Session", "") or ""
                        ),
                        "user_agent": str(
                            request.headers.get("User-Agent", "") or ""
                        )[:200],
                    },
                )
            except Exception:
                logger.warning(
                    "Gagal mencatat rejected webhook ke interaction_error_log",
                    exc_info=True,
                )
            raise HTTPException(status_code=401, detail="Invalid webhook authentication")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

        event = webhook.parse(payload)
        if event is None:
            logger.info(
                "Event diabaikan (bukan pesan masuk) event=%s session=%s keys=%s",
                payload.get("event") if isinstance(payload, dict) else None,
                payload.get("sessionId") if isinstance(payload, dict) else None,
                list(payload.keys()) if isinstance(payload, dict) else None,
            )
            return _webhook_response(ok=True, message="ignored",
                                     data={"status": "ignored"})

        sender_for_recovery = str(
            getattr(event, "provider_sender", "")
            or getattr(event, "sender", "")
            or ""
        )

        logger.info(
            "Inbound WhatsApp event diterima event=%s session=%s sender=%s provider_sender=%s message_id=%s",
            payload.get("event"),
            event.session_id,
            event.sender,
            event.provider_sender,
            event.message_id,
        )

        normalized_event_text = " ".join((event.text or "").strip().lower().split())
        exact_replay_before_check = False
        if normalized_event_text in _GREETING_WORDS and event.message_id:
            with _webhook_seen_lock:
                exact_replay_before_check = f"message_id:{event.message_id}" in _webhook_seen

        if _is_duplicate_event(event):
            if normalized_event_text in _GREETING_WORDS and event.message_id and not exact_replay_before_check:
                logger.info(
                    "Greeting baru diproses meski sender+teks berada dalam short dedup window "
                    "sender=%s message_id=%s",
                    event.sender,
                    event.message_id,
                )
            else:
                logger.info(
                    "Duplicate webhook diabaikan sender=%s message_id=%s timestamp=%s",
                    event.sender, event.message_id, event.timestamp,
                )
                return _webhook_response(
                    ok=True, message="duplicate_ignored",
                    data={"status": "duplicate_ignored"},
                )

        configured_session = settings.openwa_session_id
        if configured_session and event.session_id and event.session_id != configured_session:
            logger.warning(
                "Ignoring webhook for unexpected OpenWA session=%s",
                event.session_id,
            )
            return _webhook_response(ok=True, message="ignored",
                                     data={"status": "ignored",
                                           "session_id": event.session_id})

        request_id = event.message_id or (
            "req-" + hashlib.sha256(
                f"{event.sender}|{event.timestamp}|{event.text or ''}".encode("utf-8")
            ).hexdigest()[:20]
        )

        _submit_webhook_job({
            "event": event,
            "request_id": request_id,
            "enqueued_at": time.monotonic(),
        })
        _record_accepted()
        return _webhook_response(
            ok=True, message="accepted",
            data={"status": "accepted", "request_id": request_id},
        )

    except HTTPException:
        raise
    except GatewayError as exc:
        logger.warning(
            "Gateway tidak tersedia; webhook diterima (accepted) "
            "sender=%s error=%s",
            sender_for_recovery,
            str(exc)[:500],
        )
        _send_direct_error(sender_for_recovery, _ERR_MSG_GATEWAY)
        return JSONResponse(status_code=200, content={"status": "accepted"})
    except Exception as e:
        logger.error(f"Error processing webhook: {str(e)}", exc_info=True)
        error_message = _ERR_MSG_GENERIC
        return _webhook_response(
            ok=False, message=error_message,
            data={"status": "ERROR",
                  "result": {"status": "ERROR", "message": error_message}},
        )
    finally:
        with _METRICS_LOCK:
            _METRICS["webhook_ack_ms"].append((time.perf_counter() - t0) * 1000.0)


def _run_webhook_job(job: dict) -> None:
    with _METRICS_LOCK:
        wait_ms = (time.monotonic() - float(job.get("enqueued_at") or time.monotonic())) * 1000.0
        _METRICS["queue_wait_ms"].append(wait_ms)

    event = job["event"]
    request_id = job["request_id"]
    transport_sender = ""
    auth_sender = event.sender
    text = event.text
    try:
        transport_sender = event.provider_sender or event.sender
        resolved_phone = resolve_identity_phone(
            phone_number=event.phone_number,
            sender=event.sender,
            provider_sender=event.provider_sender,
        )

        if not resolved_phone and is_lid(transport_sender):
            try:
                resolved_phone = normalize_whatsapp_phone(
                    client.resolve_contact_phone(transport_sender) or ""
                )
            except Exception as exc:
                logger.warning("Gagal resolve @lid=%s ke nomor WhatsApp: %s", transport_sender, exc)

        auth_sender = resolved_phone or transport_sender

        if request_id:
            if str(request_id).startswith("false_"):
                logger.debug(
                    "Skip persistent idempotency lookup (invalid request_id format): %s",
                    request_id,
                )
                previous = None
            else:
                try:
                    previous = find_request(request_id)
                except Exception as exc:
                    logger.warning(
                        "Persistent request idempotency lookup gagal request_id=%s: %s",
                        request_id, exc,
                    )
                    previous = None
            if previous:
                logger.info(
                    "Persistent PROCESSING fence: request aktif/terminal "
                    "request_id=%s status=%s -> tidak diproses ulang",
                    request_id,
                    str(previous.get("status") or "").strip().upper(),
                )
                return

        enqueue_request_received(
            request_id=request_id,
            sender_phone=auth_sender or transport_sender,
            message_id=event.message_id or "",
            text=text or ""
        )
        enqueue_request_processing(request_id=request_id,
                                   sender_phone=auth_sender or transport_sender,
                                   text=text or "")

        def _trace(*, module: str, action: str, status: str,
                   response_text: str = "", user_id: str = "", error: str = "") -> None:
            enqueue_request_final(
                request_id=request_id,
                sender_phone=auth_sender or transport_sender,
                user_id=user_id,
                module=module,
                action=action,
                status=status,
                text=text or "",
                response_text=response_text,
                error=error,
            )

        normalized_text = " ".join((text or "").strip().lower().split())

        registered_user = None
        auto_login_sent = False
        if resolved_phone and not onboarding_handler.is_authenticated(auth_sender):
            try:
                result = onboarding_handler.auto_login_registered_user(
                    auth_sender,
                    None,
                    nomor_whatsapp=resolved_phone,
                )
                if result and result.get("status") == "AUTHENTICATED":
                    active = session_manager.get_by_sender(auth_sender)
                    if active is not None:
                        registered_user = auth_service.get_user(active.user_id)
                        if transport_sender != auth_sender:
                            session_manager.bind_sender(transport_sender, active.session_id)
                    logger.info(
                        "Auto login berhasil untuk user_id=%s sender=%s",
                        getattr(active, "user_id", None) if active else None,
                        auth_sender,
                    )
                    response_text = result.get("message", "")
                    # [FIX-BOT-NATURAL] _GREETING_WORDS terpusat.
                    if response_text and normalized_text not in _GREETING_WORDS:
                        # [INTERACTIVE-BUTTON] via policy
                        _dispatch_send(
                            transport_sender,
                            {"status": "AUTHENTICATED", "message": response_text},
                        )
                        auto_login_sent = True
                        _trace(
                            module="identity", action="auto_login", status="SUCCESS",
                            response_text=response_text,
                            user_id=(registered_user or {}).get("user_id", ""),
                        )
            except PermissionError:
                registered_user = None
            except RuntimeError as exc:
                if circuit_is_open():
                    logger.warning(
                        "Identity lookup gagal (gateway circuit OPEN), "
                        "accepted: %s",
                        exc,
                    )
                    _send_direct_error(transport_sender, _ERR_MSG_GATEWAY)
                    return
                logger.error("Identity lookup gagal: %s", exc)
                error_message = IDENTITY_FAILED
                _send_direct_error(transport_sender, error_message)
                _trace(
                    module="identity", action="auto_login", status="FAILED",
                    response_text=error_message, error=str(exc),
                )
                return

        if normalized_text in _GREETING_WORDS:
            if auto_login_sent:
                return

            if is_time_greeting(text):
                greeting_message = greeting_by_time()
                _dispatch_send(transport_sender, greeting_message)
                _trace(
                    module="greeting", action="greeting", status="SUCCESS",
                    response_text=greeting_message,
                )
                return

            if onboarding_handler.is_authenticated(auth_sender):
                active_session = session_manager.get_by_sender(auth_sender)
                greeting_message = GREETING_ACTIVE
                greeting_user_id = ""
                if active_session is not None:
                    greeting_user_id = str(active_session.user_id or "")
                    user = None
                    try:
                        user = user_service.get_user(active_session.user_id)
                    except Exception:
                        user = None
                    if user:
                        nama = str(user.get("nama") or user.get("username") or "Pengguna")
                        role = str(
                            user.get("role_name")
                            or user.get("jabatan")
                            or user.get("role_id")
                            or "-"
                        )
                        greeting_message = greeting_block(
                            nama, active_session.user_id, role
                        )
                _dispatch_send(transport_sender, greeting_message)
                _trace(
                    module="greeting", action="greeting", status="SUCCESS",
                    response_text=greeting_message,
                    user_id=greeting_user_id,
                )
                return

        state = onboarding_handler.get_state(auth_sender)
        if state is None or state == ConversationState.NEW:
            welcome_msg = onboarding_handler.start(auth_sender)
            _dispatch_send(
                transport_sender,
                {"status": "MENU", "message": welcome_msg},
            )
            _trace(
                module="onboarding", action="start", status="SUCCESS",
                response_text=welcome_msg,
            )
            logger.info(
                "Onboarding greeting started for %s transport=%s registered=%s",
                auth_sender, transport_sender, registered_user is not None,
            )
            return

        if not onboarding_handler.is_authenticated(auth_sender):
            result = onboarding_handler.handle(auth_sender, text)
            logger.info(f"=== ONBOARDING RESULT === {result}")
            response_text = ""
            if result and isinstance(result, dict):
                response_text = result.get('message', '')
                if response_text:
                    _dispatch_send(
                        transport_sender,
                        result,
                    )
            _trace(
                module="onboarding", action="handle", status="SUCCESS",
                response_text=response_text,
            )
            return

        command = SimpleNamespace()
        command.sender = auth_sender
        active_session = session_manager.get_by_sender(auth_sender)
        command.user_id = active_session.user_id if active_session else None
        command.raw_text = text
        command.command = text

        if command.user_id:
            user = None
            lookup_blocked = False
            user = cached_identity(command.user_id)
            if user is None:
                try:
                    user = user_service.get_user(command.user_id)
                    if user:
                        set_identity(command.user_id, user)
                except Exception:
                    lookup_blocked = True
                    logger.warning(
                        "Verifikasi status user %s gagal transien; command TETAP dieksekusi.",
                        command.user_id,
                        exc_info=True,
                    )
                    _trace(
                        module="command", action="identity_check", status="SUCCESS",
                        response_text="",
                        user_id=str(command.user_id or ""), error="identity_lookup_transient",
                    )
            if not lookup_blocked and not rbac.is_active_user(user):
                onboarding_handler.reset(auth_sender)
                if active_session is not None:
                    try:
                        session_manager.revoke(active_session.session_id)
                    except Exception:
                        logger.exception("Gagal revoke session user non-aktif")
                inactive_message = _ERR_MSG_INACTIVE
                _send_direct_error(transport_sender, inactive_message)
                _trace(
                    module="command", action="identity_check", status="REJECTED",
                    response_text=inactive_message,
                    user_id=str(command.user_id or ""), error="user_inactive",
                )
                return

        result = command_handler.handle(command)
        logger.info(f"=== COMMAND RESULT === {result}")

        response_text = ""
        if result and isinstance(result, dict):
            response_text = result.get('message', '')
            if result.get('status') == 'LOGOUT':
                onboarding_handler.reset(auth_sender)
            if response_text:
                ctx = None
                try:
                    ctx = command_handler.context_manager.get(auth_sender)
                except Exception:
                    ctx = None
                _dispatch_send(
                    transport_sender,
                    result,
                    context=ctx,
                )

        _trace(
            module="command", action=result.get("action", "command") if isinstance(result, dict) else "command",
            status="SUCCESS" if response_text else "FAILED",
            response_text=response_text,
            user_id=str(command.user_id or ""),
        )

        with _METRICS_LOCK:
            _METRICS["total_processed"] += 1
    except GatewayError as exc:
        logger.warning(
            "Gateway tidak tersedia saat proses webhook; pesan "
            "pemulihan dikirim langsung sender=%s error=%s",
            transport_sender or auth_sender,
            str(exc)[:500],
        )
        _send_direct_error(transport_sender or auth_sender, _ERR_MSG_GATEWAY)
        with _METRICS_LOCK:
            _METRICS["total_errors"] += 1
    except Exception as exc:
        logger.error(
            "Error webhook background request_id=%s: %s", request_id, exc,
            exc_info=True,
        )
        error_message = _ERR_MSG_GENERIC
        try:
            if transport_sender:
                _send_direct_error(transport_sender, error_message)
            if request_id:
                enqueue_request_final(
                    request_id=request_id,
                    sender_phone=auth_sender or transport_sender,
                    module="system", action="webhook_error", status="FAILED",
                    text=text or "",
                    response_text=error_message,
                    error=str(exc),
                )
        except Exception as send_exc:
            logger.warning("Gagal mengirim error ke WhatsApp: %s", send_exc, exc_info=True)
        with _METRICS_LOCK:
            _METRICS["total_errors"] += 1


@router.get("/metrics")
async def whatsapp_metrics():
    """Metrik latency & kesehatan webhook (additive; tidak mengubah /health)."""
    data = _metrics_snapshot()
    circuit_state = "unknown"
    gateway_stats = {}
    try:
        gateway_stats = get_client().get_stats()
        circuit_state = get_client().circuit_state()
    except Exception:
        pass
    with _worker_lock:
        qsize = _worker_queue.qsize() if _worker_queue is not None else 0
    data["queue_depth"] = qsize
    data["circuit_state"] = circuit_state
    data["circuit_open"] = circuit_state == "open"
    data["gateway_stats"] = gateway_stats
    return {"ok": True, "message": "ok", "data": data}


@router.get("/health")
async def health():
    return {"status": "ok"}