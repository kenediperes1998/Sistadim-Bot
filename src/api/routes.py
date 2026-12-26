# /home/nitesane98/Documents/Sistadim-ERP/src/api/routes.py
"""Canonical API router for the live release.

The old multi-worksheet CRUD router is intentionally no longer registered.
Use physical Spreadsheet A/B/C adapters through the routes in api.routes.core_live.
"""
from api.routes.core_live import router
