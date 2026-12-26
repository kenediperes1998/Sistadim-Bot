"""[FIX-SEPARATE-TUNNELING] TunnelingService dipindahkan ke proses
terpisah (`sistadim-tunneling.service`, lihat
`scripts/run_tunneling_service.py`) agar `chatbot-api.service` tidak
lagi berbagi GIL, connection pool PostgreSQL, dan jendela waktu HTTP
Sheets API dengan loop pull Spreadsheet B setiap 60 detik.

Prinsip "single yield" di `_lifespan` tetap berlaku; hanya
`DailyReminderScheduler` (jadwal harian, ringan) yang dijalankan di
proses API. Semua start SEBELUM `yield`, semua stop/close di
`finally` SETELAH `yield`.
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.cache import get_cache_client
from src.security.middleware import AuthenticationSecurityMiddleware

from api.routes.audit import router as audit_router
from api.routes.komisi import router as commission_router
from api.routes.core_live import router as core_router
from api.routes.pengiriman import router as delivery_router
from api.routes.invoice import router as invoice_router
from api.routes.pembayaran import router as payment_router
from api.routes.penjualan import router as penjualan_router
from api.routes.produksi import router as production_router
from api.routes.pendapatan import router as receivable_router
from api.routes.reject import router as reject_router
from api.routes.users import router as users_router
from api.routes.whatsapp_live import router as whatsapp_router
from api.routes.nlu_hybrid import router as nlu_hybrid_router
from api.routes.actions_gateway import router as actions_gateway_router
from api.routes.registration import router as registration_router
from api.routes.nlu_metrics import router as nlu_router
from api.routes.categories import router as categories_router
from api.routes.units import router as units_router
from api.routes.produk import router as products_router
from api.routes.customers import router as customers_router
from api.routes.health import router as health_router
from api.routes.mcp import router as mcp_router


_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=_LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    force=True,
)
_logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # ---------- Phase 1: cache & gateway warm-up ----------
    cache_client = get_cache_client()
    await cache_client.connect()

    try:
        from src.database.connection import get_database_client
        client = get_database_client()
        _logger.info("Gateway ready: %s", type(client).__name__)
        try:
            health = client.health()
            _logger.info("Gateway health: %s", health)
        except Exception as exc:  # noqa: BLE001
            _logger.warning("Gateway health check gagal saat startup: %s", exc)
    except Exception as exc:  # noqa: BLE001
        _logger.exception("Warm-up gateway gagal: %s", exc)

    from src.services.jadwal_reminder import DailyReminderScheduler
    reminder_scheduler = DailyReminderScheduler()
    try:
        reminder_scheduler.start()
        _logger.info("DailyReminderScheduler started.")
    except Exception as exc:  # noqa: BLE001
        _logger.exception("DailyReminderScheduler start gagal: %s", exc)

    # ---------- Phase 3: serve requests ----------
    try:
        yield
    finally:
        # ---------- Phase 4: stop background services, close cache ----------
        try:
            reminder_scheduler.stop()
            _logger.info("DailyReminderScheduler stopped.")
        except Exception as exc:  # noqa: BLE001
            _logger.warning("DailyReminderScheduler stop gagal: %s", exc)

        try:
            await cache_client.close()
        except Exception as exc:  # noqa: BLE001
            _logger.warning("cache client close gagal: %s", exc)


app = FastAPI(
    title="Sistadim-ERP",
    version="1.0.0",
    lifespan=_lifespan,
)

app.add_middleware(AuthenticationSecurityMiddleware)

_dashboard_dir = Path(__file__).resolve().parents[1] / "dashboard"
if _dashboard_dir.is_dir():
    app.mount(
        "/dashboard",
        StaticFiles(directory=_dashboard_dir, html=True),
        name="dashboard",
    )
else:
    _logger.info(
        "Folder dashboard tidak ditemukan di %s — mount /dashboard dilewati.",
        _dashboard_dir,
    )

app.include_router(health_router)

app.include_router(core_router)
app.include_router(registration_router)

app.include_router(
    whatsapp_router,
    prefix="/whatsapp",
    tags=["WhatsApp"],
)

app.include_router(nlu_hybrid_router)
app.include_router(actions_gateway_router)

app.include_router(audit_router)
app.include_router(commission_router)
app.include_router(delivery_router)
app.include_router(invoice_router)
app.include_router(payment_router)
app.include_router(penjualan_router)
app.include_router(production_router)
app.include_router(receivable_router)
app.include_router(reject_router)
app.include_router(users_router)
app.include_router(categories_router)
app.include_router(units_router)
app.include_router(products_router)
app.include_router(customers_router)

app.include_router(nlu_router)

app.include_router(mcp_router)