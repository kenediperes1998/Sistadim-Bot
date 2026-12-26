Direktori src/actions berisi implementasi Deterministic Action Gateway untuk ChatBot-MPA. Gateway ini menerima usulan action dari klien eksternal/internal, memvalidasi parameter, memeriksa permission dan scope, menangani konfirmasi untuk action mutasi, mengeksekusi handler yang sudah terdaftar, lalu menulis audit.

Prinsip utama:
1. FastAPI adalah satu-satunya otoritas eksekusi.
2. Klien hanya mengusulkan action.
3. Action tidak dijalankan lewat eval, dynamic import, atau fungsi arbitrer.
4. Handler hanya boleh memanggil service/report yang sudah ada.
5. Mutation action harus melewati konfirmasi jika requires_confirmation=True.
6. Audit bersifat fail-closed pada jalur mutasi.