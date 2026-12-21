# IoT5_5C_3 — Workspace Platform Kelas 5C Kelompok 3 (Tugas P3 / D3)

## 1. Identitas Kelompok & Pembagian Kerja Sebenarnya
- **Kelas**: `5C` (Platform Cloud, Ingestion, Basis Data, Dasbor, Server OTA, Statistik, dan Laporan PDF Otomatis)
- **Nomor Kelompok & Tenant**: Kelompok `3` (`tenant = g03`, perangkat `g03-b01`, `g03-b02`, `g03-b03`)
- **Pasangan Lintas Kelas (Kelas 5A — Tugas P3 / D3)**:
  - **Dataset**: *Gas Sensor Array Under Dynamic Gas Mixtures* (UCI D3, DOI: `10.24432/C5WP4C`, Lisensi CC BY 4.0)
  - **Mitra Kelas 5A**: Angelena Excel Nansiana (`2042241108`) & Erlysa Laylatul Khotimah (`2042241057`)
- **Anggota Kelompok 5C & Pembagian Kerja Sebenarnya**:
  1. **Nailah Amanatuz Zahrah** (`2042241125`) — Dasbor pemantauan D1--D6 (`platform/dasbor/server_dasbor.py`), layanan penerimaan berbasis JSON Schema (`platform/ingestion/layanan_ingestion.py`, `platform/skema/muatan_v1.0.json`), skema basis data SQLite (`platform/basisdata/skema.sql`), dan verifikasi keamanan (`T-SEC-01..04`).
  2. **Luthfiana Alzenayu Gyonina** (`2042241117`) — Server & pemotong OTA (`platform/ota_server/server_ota.py`), ACL broker (`broker/acl.conf`), kueri agregasi SQL (`laporan_otomatis/query/*.sql`), pengolahan statistik 6 kelompok & uji Mann--Whitney U (`laporan_otomatis/tools/statistik.py`), serta rantai `gnuplot`--\LaTeX{} (`laporan_otomatis/jalankan.ps1` & `jalankan.sh`).

## 2. Perintah Tunggal (Rantai Laporan Otomatis & Kompilasi Laporan Utama)
### A. Perintah Tunggal Rantai Laporan Otomatis (Bagian 12.1 & Listing D.8)
Di **Windows PowerShell**:
```powershell
.\laporan_otomatis\jalankan.ps1 -Awal "2026-12-17T00:00:00Z" -Akhir "2026-12-17T23:59:59Z"
```
Di **Linux / macOS / Git Bash / WSL**:
```bash
./laporan_otomatis/jalankan.sh 2026-12-17T00:00:00Z 2026-12-17T23:59:59Z
```
*(Untuk menjalankan seluruh verifikasi otomatis 24 butir Lampiran C.2: `.venv\Scripts\python.exe tools\uji_5c_lengkap.py`)*

### B. Perintah Tunggal Kompilasi Laporan Teknis Utama (`dok/laporan.pdf`)
```bash
cd dok && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && bibtex laporan && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex
```

### C. Menjalankan Layanan Platform Secara Lokal
```powershell
# 1. Jalankan dasbor pemantauan (http://127.0.0.1:8080)
.\.venv\Scripts\python.exe platform\dasbor\server_dasbor.py

# 2. Jalankan layanan ingestion MQTT
.\.venv\Scripts\python.exe platform\ingestion\layanan_ingestion.py --host broker.hivemq.com --port 1883
```

## 3. Daftar Versi Alat & Pustaka
- **Python & Pustaka**: `Python 3.11.7` (`.venv`, pustaka pada `requirements.txt`: `jsonschema`, `numpy`, `scipy`, `paho-mqtt`, `sqlite3` bawaan)
- **Basis Data**: `SQLite 3` (mode `WAL` + `PRAGMA foreign_keys = ON`)
- **Broker MQTT**: `Eclipse Mosquitto` (konfigurasi siap di `broker/mosquitto.conf` + `broker/acl.conf`) & broker publik uji `broker.hivemq.com:1883`
- **gnuplot**: `gnuplot 6.0 patchlevel 4`
- **Distribusi TeX**: `pdflatex` / `bibtex` *(belum terpasang pada mesin Windows saat berkas disusun; lihat Butir 5 & 6)*

## 4. Peta Berkas Keluaran ke Angka & Gambar di Laporan
| Tabel / Gambar / Statistik di Laporan | Berkas Sumber (`.json`, `.csv`, `.dat`, `.gp`, `.log`) |
| :--- | :--- |
| Penolakan validasi 5 kelas (`T-ING-01` s.d. `T-ING-05`) | `hasil/surat_mati_contoh.csv`, `hasil/penghitung_penerimaan.csv` |
| Deduplikasi QoS 1 & batasan DB (`T-MQTT-04`, `T-DB-01`) | `hasil/bukti_dedup.log`, `platform/basisdata/skema.sql` |
| Penyaringan `synthetic` & kinerja indeks (`T-DB-02`, `T-DB-03`) | `laporan_otomatis/query/*.sql`, `hasil/waktu_eksekusi_kueri.log` |
| Dasbor 6 komponen D1--D6 & deteksi mandek (`T-DSH-01..03`) | `hasil/rekaman_dasbor_api.json` |
| Registri, pemotong biner, & riwayat gagal OTA (`T-OTS-01..03`) | `hasil/registri_firmware.csv`, `hasil/keluaran_pemotong_ota.log`, `broker/acl.conf` |
| Keenam kelompok statistik & uji Mann--Whitney (`T-STA-01..03`) | `hasil/stat.json`, `hasil/stat.json.sha256`, `hasil/perbandingan_manual_T-STA-02.md` |
| Reproduktibilitas 2x jalan & anti-injeksi (`T-REP-01..02`, `T-SEC-01..04`) | `hasil/reproduktibilitas_T-REP-02.log`, `hasil/log_pembangkitan_T-SEC.log`, `hasil/pemindaian_kredensial_T-SEC-04.log` |
| Gambar grafik `gnuplot` (`dok/gbr/*.pdf`, `hasil/gbr/*.pdf`) | `hasil/dat/*.dat` (`dok/dat/*.dat`), `laporan_otomatis/gnuplot/*.gp` (`dok/gnuplot/*.gp`) |

## 5. Daftar Butir yang Belum Selesai (Status Terbuka)
1. Pelaksanaan sesi integrasi lintas kelas `I1` s.d. `I6` bersama mitra Kelompok 3 Kelas 5A (`kontrak/berita_acara_integrasi_I1_I6.md` berstatus `BELUM`).
2. Kompilasi PDF akhir (`dok/laporan.pdf` dan `hasil/laporan_YYYYMMDD.pdf`) menggunakan `pdflatex` + `bibtex` (karena distribusi TeX belum terpasang pada laptop Windows ini).
3. Tangkapan layar bukti antarmuka dasbor (`dok/tangkapan_dasbor/`) setelah dijalankan pada sesi integrasi nyata.

## 6. Daftar Pernyataan `[PERLU VERIFIKASI]`
- **Kompilasi PDF LaTeX (`T-REP-03`)** `[PERLU VERIFIKASI]`: `pdflatex` dan `bibtex` belum tersedia di lingkungan Windows saat ini sehingga PDF belum dapat dikompilasi secara lokal; seluruh `.tex`, `.bib`, `nilai.tex`, dan grafik `.pdf` dari `gnuplot` telah siap dikompilasi.
- **Data sesi integrasi fisik `I1`--`I6`** `[PERLU VERIFIKASI]`: angka pada `hasil/stat.json` saat ini dibangkitkan oleh suite uji otomatis `tools/uji_5c_lengkap.py` menunggu sesi integrasi perangkat keras bersama Kelas 5A.
- **Sertifikat TLS broker laboratorium** `[PERLU VERIFIKASI]`: konfigurasi `broker/mosquitto.conf` dan `broker/acl.conf` sudah disiapkan, menunggu penyediaan broker TLS dan sertifikat resmi laboratorium.

## 7. Pernyataan Bebas Kredensial
Repositori dan arsip ini tidak memuat kata sandi, token, kunci privat, maupun sertifikat klien (`hasil/pemindaian_kredensial_T-SEC-04.log`: 0 temuan). Seluruh kredensial disuntikkan melalui variabel lingkungan atau `.env` lokal yang diabaikan oleh `.gitignore` (lihat `.env.contoh`).
