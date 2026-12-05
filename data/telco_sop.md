## [SOP-01] Eskalasi Tiket Gangguan SLA Breached
Tiket gangguan jaringan yang melewati batas waktu layanan (sla_status = BREACHED) dengan tingkat keparahan CRITICAL atau HIGH wajib dieskalasi ke tim L2 NOC dan Regional Manager maksimal 30 menit sejak status berubah menjadi BREACHED. Tim lapangan wajib memperbarui log penanganan setiap 1 jam hingga tiket tertutup.

## [SOP-02] Target MTTR dan Penanganan Gangguan Fiber Cut
Target Mean Time to Repair (MTTR) maksimum berdasarkan segmen pelanggan adalah 4 jam untuk ENTERPRISE, 8 jam untuk SME_BIZ, dan 24 jam untuk B2C_HOME. Untuk kategori gangguan FIBER_CUT, tim teknis wajib melakukan pengukuran OTDR terlebih dahulu sebelum mengirimkan kru penyambungan kabel optik ke lokasi.

## [SOP-03] Penagihan dan Suspensi Layanan Pelanggan Menunggak
Tagihan bulanan yang melewati jatuh tempo (payment_status = OVERDUE) lebih dari 30 hari dikenakan denda keterlambatan sebesar 2 persen dari nilai billed_amount_idr. Sistem melakukan soft-suspend otomatis pada layanan pelanggan berstatus OVERDUE di atas 45 hari, dan status pelanggan berubah menjadi CHURNED apabila tunggakan melewati 90 hari tanpa konfirmasi pembayaran.

## [SOP-04] Kebijakan Perlindungan Data Pribadi (PII) dan Akses Database
Sesuai kebijakan tata kelola data perusahaan dan UU Perlindungan Data Pribadi, kueri analitik operasional dilarang mengekspor kolom identitas sensitif pelanggan yaitu phone_number, nik_hash, dan street_address. Seluruh eksplorasi analitik wajib dijalankan melalui akun database read-only (telco_readonly) dengan pembatasan maksimal 100 baris per kueri.

## [SOP-05] Prosedur Kompensasi dan Restitusi Gangguan Enterprise
Pelanggan segmen ENTERPRISE berhak mengajukan restitusi pemotongan tagihan bulanan sebesar 10 persen apabila mengalami tiket gangguan berstatus BREACHED dalam siklus penagihan berjalan. Pengajuan restitusi diverifikasi oleh Account Manager dengan melampirkan nomor ticket_id dan laporan MTTR dari sistem operasional.

## [SOP-06] Jadwal Pemeliharaan Jaringan Terencana
Pemeliharaan jaringan terencana (maintenance window) dilaksanakan pada pukul 00:00 hingga 04:00 waktu setempat untuk meminimalkan dampak trafik pelanggan. Pemberitahuan pemeliharaan wajib dikirimkan kepada pelanggan ENTERPRISE minimal 48 jam (H-2) sebelum pekerjaan dimulai.
