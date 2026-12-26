# /home/nitesane98/Documents/Sistadim-ERP/api/routes/openclaw_actions.py
"""DEPRECATED — namespace `/openclaw/*` dihapus.

Endpoint Action Gateway kini berada di ``api.routes.actions_gateway``
dengan prefix canonical ``/actions``. File ini hanya menyediakan alias
impor untuk pemanggil lama. Router yang diekspor TIDAK didaftarkan di
app — pemanggil baru WAJIB memakai
``api.routes.actions_gateway.router``.

Lihat: api/routes/actions_gateway.py
"""
from __future__ import annotations

import warnings

from api.routes.actions_gateway import router  # noqa: F401

warnings.warn(
    "api.routes.openclaw_actions is deprecated; "
    "use api.routes.actions_gateway instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = ["router"]