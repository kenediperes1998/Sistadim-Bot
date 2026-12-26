# /home/nitesane98/Documents/Sistadim-ERP/src/services/stock_service.py
from __future__ import annotations
from src.core.exceptions import BusinessRuleError

class StockCalculator:
    @staticmethod
    def ending(opening, production, good_return, outbound, waste, adjustment=0):
        result = (float(opening) + float(production) + float(good_return)
                  - float(outbound) - float(waste) + float(adjustment))
        if result < 0:
            raise BusinessRuleError("Transaksi ditolak: stok menjadi minus.")
        return result

    @staticmethod
    def variance(actual, expected):
        actual, expected = float(actual), float(expected)
        return {"actual": actual, "expected": expected,
                "variance": actual - expected,
                "status": "RECONCILED" if actual == expected else "INVESTIGATION"}
