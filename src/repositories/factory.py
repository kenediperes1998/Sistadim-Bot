# /home/nitesane98/Documents/Sistadim-ERP/src/repositories/factory.py

from src.core.constants import WORKSHEETS, ID_COLUMNS
from src.database.repository import SheetsRepository

def repo(domain: str) -> SheetsRepository:
    if domain not in WORKSHEETS:
        raise KeyError(f"Domain tidak dikenal: {domain}")
    return SheetsRepository(WORKSHEETS[domain], ID_COLUMNS.get(domain))
