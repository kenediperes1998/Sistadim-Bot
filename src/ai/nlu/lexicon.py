# /home/nitesane98/Documents/Sistadim-ERP/src/ai/nlu/lexicon.py
"""Kamus & knowledge base NLU SISTADIM.

Data murni — tidak ada logic eksekusi, tidak ada I/O.

[FIX LONG-MSG] Keyword `"dibayar"` ditambahkan ke intent
`laporan pembayaran` agar klausa lanjutan seperti "apakah sudah
dibayar?" dapat di-resolve oleh fuzzy L2 tanpa harus jatuh ke L4.

[FIX A.1] Perluasan cakupan NLU:
  - 5 intent baru: `input riject`, `input invoice`, `input pembayaran`,
    `input komisi`, `laporan audit`.
  - Augmentasi `laporan pembayaran` agar tidak bentrok dengan
    `input pembayaran` (frasa bernuansa aksi vs laporan).
"""
from __future__ import annotations

# Singkatan umum WhatsApp bahasa Indonesia (diperluas)
ABBREVIATIONS: dict[str, str] = {
    # Waktu
    "kmrn": "kemarin", "kemaren": "kemarin", "kmrin": "kemarin",
    "bsk": "besok", "bsok": "besok",
    "hr": "hari", "hrs": "harus",
    "tgl": "tanggal", "tgal": "tanggal", "tgll": "tanggal",
    "bln": "bulan", "thn": "tahun", "thun": "tahun",
    "mgg": "minggu", "mgu": "minggu",
    "skrg": "sekarang", "skrang": "sekarang", "skr": "sekarang",
    "td": "tadi", "tdi": "tadi",
    "dpn": "depan", "dpan": "depan",
    "blkg": "belakang", "blkg": "belakang",
    # Tanya
    "brp": "berapa", "brpa": "berapa", "brapa": "berapa", "bnyk": "banyak",
    "gmn": "bagaimana", "gimana": "bagaimana", "bgmn": "bagaimana",
    "knp": "kenapa", "kpn": "kapan",
    "dmn": "dimana", "dimn": "dimana",
    "jd": "jadi", "jdnya": "jadinya", "jdny": "jadinya",
    "tp": "tapi", "tpi": "tapi",
    # Negasi
    "tdk": "tidak", "gak": "tidak", "ga": "tidak", "gk": "tidak",
    "engga": "tidak", "enggak": "tidak", "nggak": "tidak", "ngga": "tidak",
    "blm": "belum", "blom": "belum",
    # Modal
    "udh": "sudah", "sdh": "sudah", "dah": "sudah", "udah": "sudah",
    "bs": "bisa", "bsa": "bisa",
    "pgn": "ingin", "pengen": "ingin", "pngn": "ingin",
    # Preposisi/kata hubung
    "yg": "yang", "dg": "dengan", "dgn": "dengan",
    "utk": "untuk", "untk": "untuk",
    "dri": "dari", "dr": "dari",
    "krn": "karena", "karna": "karena",
    "spt": "seperti", "sperti": "seperti",
    # Objek
    "no": "nomor", "nmr": "nomor", "nomer": "nomor", "no.": "nomor",
    "tsb": "tersebut",
    "inv": "invoice", "fkt": "faktur", "faktur": "faktur",
    "cust": "customer", "plg": "pelanggan", "pelanggan": "pelanggan",
    "prod": "produk", "prdk": "produk",
    "trx": "transaksi", "trns": "transaksi",
    # Panggilan
    "sy": "saya", "aq": "saya", "gue": "saya", "gw": "saya",
    "km": "kamu", "kmu": "kamu", "lu": "kamu", "lo": "kamu",
    "tau": "tahu", "tao": "tahu", "tw": "tahu",
}

NUMBER_WORDS: dict[str, int] = {
    "nol": 0, "kosong": 0,
    "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
    "sepuluh": 10, "sebelas": 11,
    "dua belas": 12, "duabelas": 12,
    "lima belas": 15, "limabelas": 15,
    "dua puluh": 20, "duapuluh": 20,
    "tiga puluh": 30, "tigapuluh": 30,
    "lima puluh": 50, "limapuluh": 50,
    "seratus": 100,
    "dua ratus": 200, "duaratus": 200,
    "lima ratus": 500, "limaratus": 500,
    "seribu": 1_000,
    "dua ribu": 2_000, "duaribu": 2_000,
    "lima ribu": 5_000, "limaribu": 5_000,
    "sepuluh ribu": 10_000, "sepuluhribu": 10_000,
    "seratus ribu": 100_000, "seratusribu": 100_000,
    "sejuta": 1_000_000, "satu juta": 1_000_000,
}

SUFFIX_MULTIPLIER: dict[str, int] = {
    "rb": 1_000, "ribu": 1_000, "k": 1_000,
    "jt": 1_000_000, "juta": 1_000_000, "mio": 1_000_000,
    "m": 1_000_000_000, "miliar": 1_000_000_000,
    "b": 1_000_000_000,
}

RELATIVE_DATES: dict[str, str] = {
    "hari ini": "today", "hr ini": "today", "hariini": "today",
    "tadi": "today", "sekarang": "today", "saat ini": "today",
    "skrg": "today", "today": "today",
    "kemarin": "yesterday", "kemaren": "yesterday", "kmrn": "yesterday",
    "kmrin": "yesterday", "yesterday": "yesterday",
    "minggu ini": "this_week", "pekan ini": "this_week",
    "minggu lalu": "last_week", "pekan lalu": "last_week",
    "bulan ini": "this_month", "bulan lalu": "last_month",
    "tahun ini": "this_year", "tahun lalu": "last_year",
}

GREETING_PREFIXES: tuple[str, ...] = (
    "halo", "hallo", "hai", "hei", "hi", "hello",
    "selamat pagi", "selamat siang", "selamat sore", "selamat malam",
    "pagi", "siang", "sore", "malam",
    "mas", "mbak", "pak", "bu", "bang", "kak",
    "mohon", "tolong", "silakan", "silahkan", "coba", "minta",
)

POLITE_PHRASES: frozenset[str] = frozenset({
    "ya", "iya", "dong", "nih", "sih", "lah", "kok", "deh",
    "tolong", "mohon", "silakan", "silahkan", "please", "kak", "bos",
    "pak", "bu", "mas", "mbak", "bang", "min", "admin", "gan", "bro",
})

# ---------------------------------------------------------------
# INTENT_KEYWORDS — diperluas dari sinonim canonical:
#   - laporan produksi   : produksi, prodksi, pabrik, mesin, kristal, es
#   - laporan pengiriman : pengiriman, delivery, kirim, pickup, mobil, supir, rit
#   - laporan penjualan  : penjualan, jual, sales, transaksi, trx, agen
#   - laporan piutang    : piutang, receivable, tagihan, outstanding
#   - invoice jatuh tempo: invoice, faktur, tagihan, tempo, tenggang, due
#   - riject (pengembalian es)
#   - cctv (validasi cctv)
#
# [FIX LONG-MSG] `"dibayar"` ditambahkan ke laporan pembayaran.
#
# [FIX A.1] Perluasan cakupan NLU — 5 grup baru:
#   - input riject      : menutup menu operasional #5.
#   - input invoice     : menutup menu operasional #6 (Invoice Gate).
#   - input pembayaran  : menutup menu operasional #7.
#   - input komisi      : menutup menu operasional #8.
#   - laporan audit     : menutup menu laporan #9.
#   + augmentasi `laporan pembayaran` dengan frasa "riwayat pembayaran"
#     dan "daftar pembayaran" agar tidak tertukar dengan aksi input.
# ---------------------------------------------------------------
INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "laporan produksi": (
        "produksi", "prodksi", "prod", "pabrik", "mesin", "mesin1", "mesin2", "mesin3",
        "kristal", "serut", "es", "stok", "stock", "stokakhir", "stokawal",
        "m1", "m2", "m3", "susut", "pecah", "diserut",
    ),
    "laporan pengiriman": (
        "pengiriman", "pengirima", "kirim", "kiriman", "delivery",
        "antar", "muat", "loading", "pickup", "mobil", "supir", "plat", "rit",
        "kendaraan", "truk", "driver",
    ),
    "laporan penjualan": (
        "penjualan", "penjualn", "jual", "jualan", "sales",
        "transaksi", "trx", "agen", "subagen", "order", "pesanan",
    ),
    "laporan piutang": (
        "piutang", "receivable", "outstanding", "tagihan",
        "bayar", "penerimaan", "pendapatan",
        "terima", "diterima", "daya terima",
    ),
    "invoice jatuh tempo": (
        "invoice", "faktur", "tagihan",
        "tempo", "tenggang", "due", "jatuh tempo", "overdue",
    ),
    "list belum pembayaran": (
        "unpaid", "belum bayar", "belum lunas", "belum dibayar",
        "outstanding", "sisa tagihan",
    ),
    "laporan riject": (
        "riject", "reject", "retur", "pengembalian", "kembali",
    ),
    "laporan cctv": (
        "cctv", "validasi", "verifikasi", "kamera",
    ),
    "laporan komisi": (
        "komisi", "commission", "fee", "insentif",
    ),
    "laporan pembayaran": (
        "pembayaran", "bayar", "payment", "pelunasan",
        # [FIX LONG-MSG] klausa lanjutan "apakah sudah dibayar?"
        "dibayar",
        # [FIX A.1] frasa pelaporan agar tidak bentrok dengan input.
        "riwayat pembayaran", "daftar pembayaran",
    ),
    "input produksi": ("input", "catat", "tambah", "produksi"),
    "input penjualan": ("input", "catat", "tambah", "penjualan"),
    "input pengiriman": ("input", "catat", "tambah", "pengiriman"),
    "input cctv": ("input", "catat", "tambah", "cctv"),
    # ---------------------------------------------------------------
    # [FIX A.1] Intent baru — dicocokkan dengan aksi menu operasional
    # yang sudah ada di command_handler._execute_nlu_result.
    #
    # [FIX A.1-2] Frasa multi-kata WAJIB ada di sini agar
    # `pipeline._match_compound_intent()` dapat memprioritaskannya
    # sebelum fuzzy token matching. Tanpa frasa, kata umum `"input"`
    # (dipakai 4 intent input) selalu menang di `FuzzyMatcher` dan
    # `"input riject"` salah dirutekan ke `"input produksi"`.
    # ---------------------------------------------------------------
    "input riject": (
        # Frasa multi-kata — prioritas (dipanggil `_match_compound_intent`).
        "input riject", "input reject", "catat riject", "catat reject",
        # Single-token fallback (fuzzy).
        "riject", "reject", "retur", "pengembalian",
    ),
    "input invoice": (
        "input invoice", "pembuatan invoice", "terbitkan invoice",
        "buat invoice", "penerbitan invoice", "buat faktur",
        "terbitkan faktur", "pembuatan faktur",
    ),
    "input pembayaran": (
        "input pembayaran", "catat pembayaran", "bayar invoice",
        "pelunasan",
    ),
    "input komisi": (
        "input komisi", "pencairan komisi", "cairkan komisi", "bayar komisi",
    ),
    "laporan audit": (
        "laporan audit", "audit log", "log audit", "riwayat aktivitas",
        "audit",
    ),
}

GREETING_WORDS: frozenset[str] = frozenset({
    "halo", "hallo", "hai", "hei", "hi", "hello",
    "pagi", "siang", "sore", "malam",
    "selamat", "assalamualaikum", "salam",
})

QUERY_KEYWORDS: frozenset[str] = frozenset({
    "berapa", "tampilkan", "lihat", "tunjuk", "tunjukkan", "cek", "cari",
    "kasih", "beri", "berikan", "minta", "show", "list", "daftar", "data",
    "info", "informasi", "lihatkan", "buka",
})

__all__ = [
    "ABBREVIATIONS",
    "NUMBER_WORDS",
    "SUFFIX_MULTIPLIER",
    "RELATIVE_DATES",
    "GREETING_PREFIXES",
    "POLITE_PHRASES",
    "INTENT_KEYWORDS",
    "GREETING_WORDS",
    "QUERY_KEYWORDS",
]