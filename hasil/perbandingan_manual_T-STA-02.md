# Bukti Verifikasi Silang Hitungan Manual `.dat` terhadap `stat.json` & `nilai.tex` (`T-STA-02`)

- **Periode Uji**: `2026-12-17T00:00:00Z` s.d. `2026-12-17T23:59:59Z`
- **SHA-256 `stat.json`**: `dde895b2c787fa0c5f8bea104ec5b5929431b1b3b8110398f6b77949bc3909e8`

| Besaran | Hitungan Manual Langsung atas `hasil/dat/*.dat` | Nilai di `stat.json` & `nilai.tex` | Selisih | Status |
| :--- | ---: | ---: | ---: | :---: |
| Jumlah baris inferensi bersih (`n`) | `20` (`inferensi_P3.dat`) | `20` | `0` | **COCOK** |
| Median CO (`ppm`) | `23.4000` (`inferensi_P3.dat` kol. 3) | `23.4000` | `0.0000` | **COCOK** |
| Pesan Diterima | `38` (`penerimaan_laju.dat` kol. 2) | `38` | `0` | **COCOK** |
| Pesan Ditolak (Surat Mati) | `5` (`penerimaan_laju.dat` kol. 3) | `5` | `0` | **COCOK** |
| Duplikat QoS 1 Dibuang | `5` (`penerimaan_laju.dat` kol. 4) | `5` | `0` | **COCOK** |
