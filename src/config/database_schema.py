# /home/nitesane98/Documents/Sistadim-ERP/src/config/database_schema.py
"""Physical schema registry for Spreadsheet A plus B/C adapter contracts.

B and C are intentionally not represented as fictional dB_* worksheets.
"""
A_SCHEMA = {
'dB_users':['user_id','username','nama','jabatan','nomor_whatsapp','role_id','status','password_hash','last_login_at','failed_login_count','locked_until','scope_required','email','tanggal_masuk','tanggal_keluar','catatan','created_at','updated_at'],
'dB_audit_log':['audit_id','timestamp','request_id','user_id','entity_type','entity_id','action','before_data','after_data','reason','ip_address','user_agent'],
'dB_role':['role_id','role_code','role_name','description','status','created_at','updated_at','full_access'],
'dB_permission':['permission_id','module','action','permission_code','description','status'],
'dB_role_permission':['role_permission_id','role_id','permission_id','status','created_at'],
'dB_user_scope':['scope_id','user_id','scope_type','scope_key','scope_value','status','created_at','updated_at'],
'dB_request':['request_id','timestamp','user_id','nomor_whatsapp','request_type','module','action','payload','status','response_id','error_message','created_at','updated_at'],
'dB_output':['output_id','request_id','user_id','output_type','format_code','content','status','created_at'],
'dB_chat_log':['chat_log_id','timestamp','user_id','nomor_whatsapp','direction','message_id','message_type','message_text','request_id','status','created_at'],
'dB_setting':['setting_id','setting_group','setting_key','setting_value','value_type','description','is_active','updated_by','updated_at'],
'dB_reference':['reference_id','reference_type','reference_code','reference_name','reference_value','description','sort_order','status','created_at','updated_at'],
'dB_action_matrix':['role_id','role_name','module','action','permission_id'],
'dB_api_action':['module','action','command_whatsapp','permission_code','audit_required'],
'dB_user_role':['user_role_id','user_id','role_id','is_primary','status','start_date','end_date','created_by','created_at','updated_at'],
'dB_security_model':['component','rule','implementation'],
'dB_import_mapping':['source_sheet','source_field','final_table','final_field','note'],
'dB_data_dictionary':['table','field','key_type','reference_table','description'],
'dB_intent_pattern':['phrase','intent','operation','entity','action','confidence','is_correct','frequency','operation_source','created_at','updated_at'],
'dB_constraint':['constraint_id','table_name','field_name','constraint_type','rule','enforced_by'],
'dB_source_registry':['source_code','domain','logical_name','physical_source','adapter','write_policy','notes','status'],
}

# Isi default dB_source_registry (selaras dengan header fisik Spreadsheet A
# dan pemetaan domain B/C): setiap baris menjelaskan di mana entitas/proses
# Chat & Request Processing serta Transaction Processing benar-benar tersimpan.
# A memegang master/security/log; B ledger komersial; C transaksi operasional.
SOURCE_REGISTRY = [
    # --- A: master, security, dan log proses chat/request ---
    {'source_code': 'A_USER', 'domain': 'security', 'logical_name': 'users',
     'physical_source': 'A:dB_users', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': 'identity & RBAC; tidak boleh berisi password_hash publik', 'status': 'AKTIF'},
    {'source_code': 'A_ROLE', 'domain': 'security', 'logical_name': 'roles',
     'physical_source': 'A:dB_role', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': '', 'status': 'AKTIF'},
    {'source_code': 'A_PERMISSION', 'domain': 'security', 'logical_name': 'permissions',
     'physical_source': 'A:dB_permission', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': '', 'status': 'AKTIF'},
    {'source_code': 'A_SCOPE', 'domain': 'security', 'logical_name': 'user_scopes',
     'physical_source': 'A:dB_user_scope', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': 'scope akses per user', 'status': 'AKTIF'},
    {'source_code': 'A_REQUEST', 'domain': 'chat', 'logical_name': 'requests',
     'physical_source': 'A:dB_request', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': 'log request WhatsApp', 'status': 'AKTIF'},
    {'source_code': 'A_OUTPUT', 'domain': 'chat', 'logical_name': 'outputs',
     'physical_source': 'A:dB_output', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': '', 'status': 'AKTIF'},
    {'source_code': 'A_CHAT_LOG', 'domain': 'chat', 'logical_name': 'chat_logs',
     'physical_source': 'A:dB_chat_log', 'adapter': 'GenericRepository', 'write_policy': 'RW',
     'notes': '', 'status': 'AKTIF'},
    # --- B: master customer/product (derivasi) + transaksi komersial ---
    {'source_code': 'B_CUSTOMER', 'domain': 'catalog', 'logical_name': 'customers',
     'physical_source': 'B:LIST_SHEETS (sheet = agen = customer)', 'adapter': 'BSheetDiscovery/BCustomerLedger',
     'write_policy': 'R',
     'notes': 'tidak ada worksheet dB_customer di A; daftar = LIST_SHEETS B', 'status': 'AKTIF'},
    {'source_code': 'B_PRODUCT', 'domain': 'catalog', 'logical_name': 'products',
     'physical_source': 'B:kolom KRISTAL/SERUT + C:label produksi', 'adapter': 'BInvoiceLedgerAdapter/COperationalAdapter',
     'write_policy': 'R',
     'notes': 'tidak ada worksheet dB_produk di A; katalog runtime = aliases C/B + KNOWN_PRODUCTS', 'status': 'AKTIF'},
    {'source_code': 'B_PENJUALAN', 'domain': 'transaction', 'logical_name': 'sales (ledger harian)',
     'physical_source': 'B:sheet agen (row = transaksi)', 'adapter': 'BSalesLedgerAdapter', 'write_policy': 'R',
     'notes': 'TANGGAL/AGEN/KRISTAL/SERUT/HARGA/JUMLAH; kolom B = sub-agen', 'status': 'AKTIF'},
    {'source_code': 'B_INVOICE', 'domain': 'finance', 'logical_name': 'invoices (batch 7 via COUNTIF kolom B)',
     'physical_source': 'B:row per batas batch', 'adapter': 'BInvoiceLedgerAdapter',
     'write_policy': 'RW',
     'notes': 'invoice_marker: JATUH TEMPO/PENERBITAN INVOICE; RW hanya kolom input manual (JATUH TEMPO/CATATAN) via UPDATE_ROW; kolom formula dan KOLOM BANTU diblok gateway', 'status': 'AKTIF'},
    {'source_code': 'B_PAYMENT', 'domain': 'finance', 'logical_name': 'payments',
     'physical_source': 'B:kolom PEMBAYARAN', 'adapter': 'BPaymentLedgerAdapter',
     'write_policy': 'RW',
     'notes': 'RW hanya sel manual PEMBAYARAN via UPDATE_ROW; dilarang menimpa sel formula', 'status': 'AKTIF'},
    {'source_code': 'B_COMMISSION', 'domain': 'finance', 'logical_name': 'commissions',
     'physical_source': 'B:komisi/komisi nominal/saldo komisi/komisi cair', 'adapter': 'BCommissionLedgerAdapter',
     'write_policy': 'RW',
     'notes': 'rate AMBIL>=10500, KIRIM>=12000, basis 750; RW hanya sel manual Komisi Cair via UPDATE_ROW', 'status': 'AKTIF'},
    # --- C: transaksi operasional per tanggal/shift (<DD> <SHIFT>) ---
    {'source_code': 'C_PRODUKSI', 'domain': 'transaction', 'logical_name': 'productions',
     'physical_source': 'C:blok STOK AWAL/PRODUKSI M1-M3/STOK AKHIR', 'adapter': 'CProductionAdapter',
     'write_policy': 'R', 'notes': 'sheet "01 S1"; produk: ES KRISTAL/ES SERUT/ES 10 KG', 'status': 'AKTIF'},
    {'source_code': 'C_PENGIRIMAN', 'domain': 'transaction', 'logical_name': 'deliveries (pickup mobil)',
     'physical_source': 'C:blok PENGAMBILAN ES KRISTAL', 'adapter': 'CDeliveryAdapter', 'write_policy': 'R',
     'notes': 'produk: ES TANGGUNG/ES KECIL/ES KECIL (10KG)/SERUT', 'status': 'AKTIF'},
    {'source_code': 'C_PEMUATAN', 'domain': 'transaction', 'logical_name': 'loadings',
     'physical_source': 'C:blok PENGAMBILAN ES KRISTAL', 'adapter': 'CLoadingAdapter', 'write_policy': 'R',
     'notes': '', 'status': 'AKTIF'},
    {'source_code': 'C_RETUR', 'domain': 'transaction', 'logical_name': 'returns',
     'physical_source': 'C:blok PENGEMBALIAN ES', 'adapter': 'CReturnAdapter', 'write_policy': 'R',
     'notes': 'kristal/10 KG/serut', 'status': 'AKTIF'},
    {'source_code': 'C_STOK', 'domain': 'transaction', 'logical_name': 'stock reconciliation',
     'physical_source': 'C:blok rekonsiliasi stok', 'adapter': 'CStockReconciliationAdapter',
     'write_policy': 'R', 'notes': '', 'status': 'AKTIF'},
]

ADAPTER_SCHEMA = {
'invoice':('B','BInvoiceLedgerAdapter'),'pembayaran':('B','BPaymentLedgerAdapter'),'komisi':('B','BCommissionLedgerAdapter'),
'penjualan':('B','BSalesLedgerAdapter'),'pengiriman':('C','CDeliveryAdapter'),'produksi':('C','CProductionAdapter'),
'stok':('C','CStockReconciliationAdapter'),'pemuatan':('C','CLoadingAdapter'),'retur':('C','CReturnAdapter'),
}
DATABASE_SCHEMA=A_SCHEMA
DATABASE_SCHEMA_REQUIRED=A_SCHEMA
