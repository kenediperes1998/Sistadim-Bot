# /home/nitesane98/Documents/Sistadim-ERP/src/models/output.py

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class OutputResponse:
    report_type: str
    content: str
    data: Any = None