"""Dynamic Prompt & Context Injection + Lexical RAG (A.1).

Semua data bersumber dari infrastruktur yang SUDAH ADA:
  - user/role/permission : src.auth.runtime.authorization
  - katalog agen         : InvoiceService.list_sheets()
  - katalog produk       : ProductRepository.active()
  - RAG corpus           : security.lexicon (status='APPROVED', is_active=TRUE)
                           GIN trigram index sudah dibuat di
                           scripts/db/005_indexes.sql:
                             idx_lexicon_phrase_trgm USING gin (phrase gin_trgm_ops)
                           pg_trgm diaktifkan di scripts/db/002_security_tables.sql.

[FIX-TRGM-SCHEMA] `similarity()` milik ekstensi pg_trgm. Ekstensi dipasang
oleh 002_security_tables.sql SETELAH `SET search_path TO security, public;`
sehingga fungsi hidup di schema `security` (bukan `public`). Query WAJIB
schema-qualified + CAST parameter sebagai TEXT (psycopg3 tidak mengirim
`unknown` bila parameter di-cast eksplisit). Schema di-resolve runtime dari
`pg_extension.extnamespace` (bukan hard-coded) — sesuai constraint C.1.

Vector embedding TIDAK dipakai karena pgvector belum terverifikasi;
upgrade butuh CREATE EXTENSION pgvector (di luar scope A.1).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

_DEFAULT_RAG_LIMIT = 5
_DEFAULT_RAG_MIN_SIM = 0.30
_DEFAULT_CATALOG_TTL = 300

# Guard identifier — mencegah SQL injection dari nama schema.
_SCHEMA_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class InjectedContext:
    user: dict[str, Any]
    catalog: dict[str, Any]
    rag_snippets: tuple[dict[str, Any], ...]
    history: tuple[dict[str, str], ...]

    def to_prompt_block(
        self, *, max_rag: int = 5, max_history_chars: int = 800,
    ) -> str:
        parts: list[str] = []

        u = self.user
        if u:
            parts.append("USER KONTEKS:")
            if u.get("user_id"):
                parts.append(f"  - user_id: {u['user_id']}")
            if u.get("roles"):
                parts.append(f"  - roles: {', '.join(u['roles'])}")
            if u.get("permissions"):
                perms = u["permissions"][:20]
                extra = "" if len(u["permissions"]) <= 20 else (
                    f" (+{len(u['permissions']) - 20} lainnya)"
                )
                parts.append(f"  - permissions: {', '.join(perms)}{extra}")

        c = self.catalog
        if c:
            parts.append("KATALOG (nama sah — jangan mengarang di luar ini):")
            if c.get("sheets"):
                parts.append(f"  - agen/sheet: {', '.join(c['sheets'][:40])}")
            if c.get("products"):
                parts.append(f"  - produk: {', '.join(c['products'][:20])}")

        if self.rag_snippets:
            parts.append(
                "REFERENSI HISTORIS (frasa mirip yang pernah dipetakan):"
            )
            for s in self.rag_snippets[:max_rag]:
                parts.append(
                    f'  - "{s["phrase"]}" → intent="{s["intent"]}" '
                    f'(sim={s["similarity"]:.2f})'
                )

        if self.history:
            hist_lines: list[str] = []
            budget = max_history_chars
            for h in self.history[-20:]:
                role = "User" if h.get("role") != "assistant" else "Asisten"
                body = " ".join(str(h.get("text") or "").split())[:200]
                if not body:
                    continue
                line = f"  {role}: {body}"
                if len(line) > budget:
                    break
                hist_lines.append(line)
                budget -= len(line)
            if hist_lines:
                parts.append("RIWAYAT PERCAKAPAN:")
                parts.extend(hist_lines)

        return "\n".join(parts) if parts else ""


class ContextInjector:
    """Gather + format konteks dinamis untuk Claude."""

    def __init__(
        self,
        *,
        engine=None,
        authorization=None,
        invoice_service=None,
        product_repo=None,
        rag_limit: int = _DEFAULT_RAG_LIMIT,
        rag_min_similarity: float = _DEFAULT_RAG_MIN_SIM,
    ):
        self._engine = engine
        self._authz = authorization
        self._invoice_service = invoice_service
        self._product_repo = product_repo
        self._rag_limit = max(int(rag_limit), 1)
        self._rag_min_sim = max(0.0, min(float(rag_min_similarity), 1.0))
        self._catalog_cache: tuple[float, dict[str, Any]] | None = None
        self._catalog_ttl = _DEFAULT_CATALOG_TTL
        # [FIX-TRGM-SCHEMA] Cache nama schema pg_trgm (resolved lazily).
        self._trgm_schema: str | None = None

    # ------------------------------------------------------------------
    # Lazy resolvers
    # ------------------------------------------------------------------
    def _get_authz(self):
        if self._authz is not None:
            return self._authz
        try:
            from src.auth.runtime import authorization
            return authorization
        except Exception:
            return None

    def _get_invoice(self):
        if self._invoice_service is not None:
            return self._invoice_service
        try:
            from src.services.invoice_service import InvoiceService
            return InvoiceService()
        except Exception:
            return None

    def _get_product_repo(self):
        if self._product_repo is not None:
            return self._product_repo
        try:
            from src.database.connection import get_database_client
            from src.repositories.produk_repository import ProductRepository
            return ProductRepository(client=get_database_client())
        except Exception:
            return None

    def _get_engine(self):
        if self._engine is not None:
            return self._engine
        try:
            from src.database.connection import pg_engine
            return pg_engine
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------
    def build(
        self,
        *,
        user_id: str | None,
        text: str,
        history: list[dict[str, str]] | None = None,
        include_rag: bool = True,
    ) -> InjectedContext:
        user = self._build_user_context(user_id) if user_id else {}
        catalog = self._build_catalog()
        rag: tuple[dict[str, Any], ...] = ()
        if include_rag and str(text or "").strip():
            rag = self._retrieve_rag(text)
        return InjectedContext(
            user=user,
            catalog=catalog,
            rag_snippets=rag,
            history=tuple(history or ()),
        )

    # ------------------------------------------------------------------
    # User context
    # ------------------------------------------------------------------
    def _build_user_context(self, user_id: str) -> dict[str, Any]:
        authz = self._get_authz()
        if authz is None:
            return {}
        result: dict[str, Any] = {"user_id": user_id}
        try:
            roles = authz.roles(user_id) or []
            result["roles"] = sorted({
                str(r.get("role_name") or r.get("role_id") or "").strip()
                for r in roles
                if str(r.get("role_name") or r.get("role_id") or "").strip()
            })
        except Exception:
            result["roles"] = []
        try:
            codes = authz.permission_codes(user_id) or []
            result["permissions"] = sorted({str(c) for c in codes if c})
        except Exception:
            result["permissions"] = []
        return result

    # ------------------------------------------------------------------
    # Catalog
    # ------------------------------------------------------------------
    def _build_catalog(self) -> dict[str, Any]:
        now = time.monotonic()
        if self._catalog_cache is not None:
            ts, cat = self._catalog_cache
            if (now - ts) < self._catalog_ttl:
                return dict(cat)

        catalog: dict[str, Any] = {"sheets": [], "products": []}
        inv = self._get_invoice()
        if inv is not None:
            try:
                catalog["sheets"] = sorted({
                    str(s).strip() for s in inv.list_sheets() if str(s).strip()
                })
            except Exception:
                catalog["sheets"] = []
        repo = self._get_product_repo()
        if repo is not None:
            try:
                products = repo.active() or []
                catalog["products"] = sorted({
                    str(p.get("nama_product") or "").strip()
                    for p in products
                    if str(p.get("nama_product") or "").strip()
                })
            except Exception:
                catalog["products"] = []
        self._catalog_cache = (now, dict(catalog))
        return catalog

    # ------------------------------------------------------------------
    # [FIX-TRGM-SCHEMA] Schema resolver
    #
    # Ekstensi pg_trgm dipasang di schema `security` (dari
    # 002_security_tables.sql: SET search_path TO security, public;
    # lalu CREATE EXTENSION IF NOT EXISTS pg_trgm).
    #
    # pg_engine.connect() TIDAK mewarisi search_path itu → query
    # `similarity(...)` akan gagal resolve. Solusi: schema-qualify
    # `"{schema}".similarity(...)` dengan `schema` di-resolve runtime
    # dari `pg_extension.extnamespace` (bukan asumsi/hard-code).
    # ------------------------------------------------------------------
    def _resolve_trgm_schema(self) -> str:
        if self._trgm_schema is not None:
            return self._trgm_schema

        schema = "public"
        engine = self._get_engine()
        if engine is not None:
            try:
                from sqlalchemy import text as _sql
                with engine.connect() as conn:
                    row = conn.execute(_sql("""
                        SELECT n.nspname
                          FROM pg_extension e
                          JOIN pg_namespace n ON n.oid = e.extnamespace
                         WHERE e.extname = 'pg_trgm'
                         LIMIT 1
                    """)).fetchone()
                if row and row[0]:
                    schema = str(row[0]).strip()
            except Exception as exc:  # noqa: BLE001
                log.warning("resolve_trgm_schema gagal: %s", exc)

        # Guard identifier (constraint C.3 — anti injection).
        if not _SCHEMA_IDENT_RE.match(schema):
            log.warning(
                "schema pg_trgm tidak valid: %r — fallback ke 'public'",
                schema,
            )
            schema = "public"

        self._trgm_schema = schema
        log.info("pg_trgm schema resolved: %r", schema)
        return schema

    # ------------------------------------------------------------------
    # [FIX-TRGM-SCHEMA] RAG retrieval — schema-qualified + explicit CAST
    # ------------------------------------------------------------------
    def _retrieve_rag(self, text: str) -> tuple[dict[str, Any], ...]:
        engine = self._get_engine()
        if engine is None:
            return ()
        q = " ".join(str(text or "").lower().split())
        if not q:
            return ()

        schema = self._resolve_trgm_schema()

        try:
            from sqlalchemy import text as _sql
            with engine.connect() as conn:
                # CAST phrase AS text + CAST :q AS text → psycopg3
                # menginferensi kedua argumen sebagai `text`, sehingga
                # `security.similarity(text, text)` resolve.
                rows = conn.execute(_sql(f"""
                    SELECT phrase, intent, confidence,
                           "{schema}".similarity(
                               phrase::text, CAST(:q AS text)
                           ) AS sim
                      FROM security.lexicon
                     WHERE is_active = TRUE
                       AND status = 'APPROVED'
                       AND "{schema}".similarity(
                               phrase::text, CAST(:q AS text)
                           ) >= :min_sim
                     ORDER BY sim DESC
                     LIMIT :lim
                """), {
                    "q": q,
                    "min_sim": self._rag_min_sim,
                    "lim": self._rag_limit,
                }).fetchall()
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "RAG retrieve gagal (schema=%r, sim_func=similarity): %s",
                schema, exc,
            )
            return ()

        return tuple({
            "phrase": str(r[0]),
            "intent": str(r[1]),
            "confidence": float(r[2] or 0),
            "similarity": float(r[3] or 0),
        } for r in rows)


__all__ = ["ContextInjector", "InjectedContext"]