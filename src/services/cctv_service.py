# /home/nitesane98/Documents/Sistadim-ERP/src/services/cctv_service.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable
import hashlib

from src.core.exceptions import BusinessRuleError, ValidationError


TOLERANCE = 0.001


def _norm_product(value: Any) -> str:
    return " ".join(str(value or "").strip().upper().split())


def _qty(value: Any) -> float:
    if value in (None, ""):
        return 0.0
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0


def _product_map(products: Any) -> dict[str, float]:
    """Terima mapping {produk: qty} atau list [{product,name,...,qty}]. Duplikat -> ValueError."""
    out: dict[str, float] = {}
    raw: list[tuple[str, Any]]

    if isinstance(products, dict):
        raw = list(products.items())
    elif isinstance(products, Iterable) and not isinstance(products, (str, bytes)):
        raw = []
        for item in products:
            if not isinstance(item, dict):
                continue
            name = item.get("product") or item.get("product_name") or item.get("nama_product")
            qty = item.get("qty") or item.get("quantity") or item.get("jumlah")
            if name is None:
                continue
            raw.append((str(name), qty))
    else:
        return {}

    for name, value in raw:
        key = _norm_product(name)
        if key in out:
            raise BusinessRuleError(f"Data produk ganda untuk {name}.")
        out[key] = _qty(value)
    return out


@dataclass(frozen=True)
class ProductResult:
    product: str
    delivery_qty: float
    cctv_qty: float
    selisih: float
    status: str


DELIVERY_FLOW = (
    "DRAFT",
    "LOADING",
    "LOADED",
    "CCTV_PENDING",
    "VALIDATED",
    "DELIVERED",
    "CLOSED",
    "CANCELLED",
)

# ============================================================
# Business rules — validasi CCTV vs pengiriman
# ============================================================

TOLERANCE = 0.001


def compute_selisih(qty_cctv: float, qty_pengiriman: float) -> float:
    return (qty_cctv or 0.0) - (qty_pengiriman or 0.0)


def classify_status(selisih: float, *, tolerance: float = TOLERANCE) -> str:
    return "OK" if abs(selisih) < tolerance else "SELISIH"


def classify_verification_status(qty_verifikasi: float,
                                 qty_pengiriman: float,
                                 *, tolerance: float = TOLERANCE) -> str:
    selisih = qty_verifikasi - qty_pengiriman
    if abs(selisih) < tolerance:
        return "PASS"
    return "KURANG" if selisih < 0 else "LEBIH"


def cctv_catatan(qty_cctv: float, qty_pengiriman: float) -> str:
    if abs(qty_cctv - qty_pengiriman) < TOLERANCE:
        return ""
    return f"Selisih CCTV ({qty_cctv} vs {qty_pengiriman})"

class CCTVService:
    """Validasi CCTV terhadap delivery dengan toleransi business rule < 0.001."""

    TOLERANCE = TOLERANCE

    @classmethod
    def compare(cls, jumlah_cctv, jumlah_pengiriman):
        selisih = float(jumlah_cctv) - float(jumlah_pengiriman)
        status = "MATCH" if abs(selisih) < cls.TOLERANCE else "MISMATCH"
        return {
            "jumlah_cctv": float(jumlah_cctv),
            "jumlah_pengiriman": float(jumlah_pengiriman),
            "selisih": selisih,
            "status": status,
        }

    def validate(self, data):
        required = {
            "delivery_id",
            "tanggal",
            "shift",
            "no_mobil",
            "rit",
            "product_id",
            "jumlah_cctv",
            "jumlah_pengiriman",
        }
        missing = sorted(k for k in required if data.get(k) in (None, ""))
        if missing:
            raise ValidationError("CCTV: field wajib: " + ", ".join(missing))
        return {**data, **self.compare(data["jumlah_cctv"], data["jumlah_pengiriman"])}


class CCTVValidationService:
    """Pair validation CCTV ↔ delivery sesuai toleransi < 0.001."""

    TOLERANCE = TOLERANCE
    REQUIRED_FIELDS = ("tanggal", "shift", "kendaraan", "rit", "produk", "jumlah")

    def compare(self, delivery: dict, cctv: dict) -> dict:
        if not isinstance(delivery, dict) or not isinstance(cctv, dict):
            raise ValueError("Data delivery dan CCTV harus dictionary.")

        missing = [
            f
            for f in self.REQUIRED_FIELDS
            if delivery.get(f) in (None, "") or cctv.get(f) in (None, "")
        ]
        if missing:
            raise ValueError("CCTV: field wajib: " + ", ".join(sorted(set(missing))))

        mismatches = {}
        for field in self.REQUIRED_FIELDS[:-1]:
            if str(delivery.get(field)).strip() != str(cctv.get(field)).strip():
                mismatches[field] = {
                    "delivery": delivery.get(field),
                    "cctv": cctv.get(field),
                }

        a = _qty(delivery.get("jumlah"))
        b = _qty(cctv.get("jumlah"))
        diff = b - a
        if abs(diff) >= self.TOLERANCE:
            mismatches["jumlah"] = {
                "delivery": a,
                "cctv": b,
                "selisih": diff,
            }

        return {
            "valid": not mismatches,
            "mismatches": mismatches,
            "status": "MATCH" if not mismatches else "MISMATCH",
            "selisih": diff,
        }

    def require_match(self, delivery, cctv):
        result = self.compare(delivery, cctv)
        if not result["valid"]:
            raise ValueError("CCTV dan delivery MISMATCH.")
        return True

    def compare_product(self, delivery: dict[str, Any], cctv: dict[str, Any]) -> ProductResult:
        product = str(
            delivery.get("product")
            if delivery.get("product") is not None
            else delivery.get("name") or ""
        )
        d_qty = _qty(
            delivery.get("qty")
            if delivery.get("qty") is not None
            else delivery.get("quantity")
        )
        c_qty = _qty(
            cctv.get("qty")
            if cctv.get("qty") is not None
            else cctv.get("quantity")
        )
        selisih = round(c_qty - d_qty, 3)
        status = "MATCH" if abs(selisih) < self.TOLERANCE else "MISMATCH"
        return ProductResult(
            product=_norm_product(product) or "?",
            delivery_qty=d_qty,
            cctv_qty=c_qty,
            selisih=selisih,
            status=status,
        )

    def validate(self, delivery: dict[str, Any], cctv: dict[str, Any]) -> dict[str, Any]:
        delivery = dict(delivery or {})
        cctv = dict(cctv or {})

        key_aliases = {
            "date": ("date", "tanggal"),
            "shift": ("shift",),
            "vehicle": ("vehicle", "kendaraan", "no_mobil"),
            "rit": ("rit",),
        }

        base = {}
        for canonical, aliases in key_aliases.items():
            val = ""
            for alias in aliases:
                if delivery.get(alias) not in (None, ""):
                    val = delivery.get(alias)
                    break
                if cctv.get(alias) not in (None, ""):
                    val = cctv.get(alias)
                    break
            base[canonical] = str(val or "").strip()

        raw_id = "|".join(f"{k}={base[k]}" for k in sorted(base))
        digest = hashlib.sha1(raw_id.encode("utf-8")).hexdigest()[:6]
        validation_id = f"CCTV/{date.today():%Y%m%d}/{digest}"

        reasons: list[str] = []
        for canonical, aliases in key_aliases.items():
            d = ""
            c = ""
            for alias in aliases:
                if delivery.get(alias) not in (None, ""):
                    d = str(delivery.get(alias)).strip()
                    break
            for alias in aliases:
                if cctv.get(alias) not in (None, ""):
                    c = str(cctv.get(alias)).strip()
                    break
            if d and c and d.lower() != c.lower():
                reasons.append(f"{canonical} berbeda: delivery={d}, cctv={c}.")

        if reasons:
            return {
                "validation_id": validation_id,
                "status": "INVALID",
                "delivery_status": "CCTV_PENDING",
                "invoice_status": "HOLD",
                "results": [],
                "reasons": reasons,
                "base": base,
                "cctv": {},
            }

        try:
            delivery_products = _product_map(delivery.get("products"))
            cctv_products = _product_map(cctv.get("products"))
        except BusinessRuleError as exc:
            return {
                "validation_id": validation_id,
                "status": "DUPLICATE",
                "delivery_status": "CCTV_PENDING",
                "invoice_status": "HOLD",
                "results": [],
                "reasons": [str(exc)],
                "base": base,
                "cctv": {},
            }

        if not cctv_products:
            return {
                "validation_id": validation_id,
                "status": "PENDING",
                "delivery_status": "CCTV_PENDING",
                "invoice_status": "HOLD",
                "results": [],
                "reasons": ["Data CCTV belum tersedia."],
                "base": base,
                "cctv": {},
            }

        all_products = sorted(set(delivery_products) | set(cctv_products))
        results = [
            ProductResult(
                product=p,
                delivery_qty=delivery_products.get(p, 0.0),
                cctv_qty=cctv_products.get(p, 0.0),
                selisih=round(cctv_products.get(p, 0.0) - delivery_products.get(p, 0.0), 3),
                status="MATCH"
                if abs(cctv_products.get(p, 0.0) - delivery_products.get(p, 0.0)) < self.TOLERANCE
                else "MISMATCH",
            )
            for p in all_products
        ]

        mismatch = [r for r in results if r.status == "MISMATCH"]
        reasons = [
            f"{r.product}: cctv={r.cctv_qty:g}, delivery={r.delivery_qty:g}, "
            f"selisih={r.selisih:g}."
            for r in mismatch
        ]
        overall = "MATCH" if not mismatch else "MISMATCH"

        return {
            "validation_id": validation_id,
            "status": overall,
            "delivery_status": "VALIDATED" if overall == "MATCH" else "CCTV_PENDING",
            "invoice_status": "READY" if overall == "MATCH" else "HOLD",
            "results": [
                {
                    "product": r.product,
                    "delivery_qty": r.delivery_qty,
                    "cctv_qty": r.cctv_qty,
                    "selisih": r.selisih,
                    "status": r.status,
                }
                for r in results
            ],
            "reasons": reasons,
            "base": base,
            "cctv": cctv_products,
        }