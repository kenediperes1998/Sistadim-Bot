# /home/nitesane98/Documents/Sistadim-ERP/src/models/customer.py

from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Customer:
    """Domain model untuk dB_customer."""

    customer_id: str
    kode_pelanggan: str
    nama_customer: str
    jenis_customer: str
    alamat: str
    kota: str
    kontak_person: str
    nomor_whatsapp: str
    email: str
    latitude: str
    longitude: str
    limit_kredit: str
    termin_hari: str
    status: str
    catatan: str
    created_by: str
    updated_by: str
    created_at: str
    updated_at: str