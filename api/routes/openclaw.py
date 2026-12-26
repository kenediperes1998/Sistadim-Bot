# /home/nitesane98/Documents/Sistadim-ERP/api/routes/openclaw.py
"""DEPRECATED — namespace `/openclaw/*` dihapus.

Endpoint NLU hybrid kini berada di ``api.routes.nlu_hybrid`` dengan
prefix canonical ``/nlu``. File ini hanya menyediakan alias impor
untuk pemanggil lama (mis. ``src/main.py`` versi sebelumnya, script
verifikasi, dsb.). Router yang diekspor TIDAK didaftarkan di app —
pemanggil baru WAJIB memakai ``api.routes.nlu_hybrid.router``.

Lihat: api/routes/nlu_hybrid.py
"""
from __future__ import annotations

import warnings

from api.routes.nlu_hybrid import router  # noqa: F401

warnings.warn(
    "api.routes.openclaw is deprecated; use api.routes.nlu_hybrid instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = ["router"]