# /home/nitesane98/Documents/Sistadim-ERP/src/models/user.py

from dataclasses import dataclass


@dataclass
class User:
    user_id: str
    username: str
    nama: str
    jabatan: str
    nomor_whatsapp: str
    role_id: str
    status: str = "AKTIF"
    password_hash: str = ""