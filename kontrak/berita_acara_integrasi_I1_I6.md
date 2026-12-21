# Berita Acara Pengujian Integrasi 5A–5C (`I1` – `I6`) — Sisi Kelas 5C

- **Kelompok Kelas 5C**: Kelompok `3` — Nailah Amanatuz Zahrah (`2042241125`), Luthfiana Alzenayu Gyonina (`2042241117`)
- **Pasangan Kelas 5A**: Kelompok `3` — Angelena Excel Nansiana (`2042241108`), Erlysa Laylatul Khotimah (`2042241057`) (`tenant = g03`, `device_id = g03-b01`, Tugas **P3 / D3**)
- **Kontrak Berlaku**: `kontrak/kontrak_mqtt_v1.0.md` & `kontrak/kontrak_ota_v1.0.md` (v1.0)

---

## Ringkasan Pelaksanaan Uji Integrasi (Gambar 13.1 & Tabel C.3)

| Kode | Skenario Uji | Tanggal & Jam (UTC) | Bukti Keluaran 5A | Bukti Keluaran 5C | Status |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **I1** | Pemeriksaan silang kontrak + muatan contoh `penerbit_tiruan.py` | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |
| **I2** | Telemetri papan fisik kontinu $\ge 30$ menit + rekonsiliasi selisih jumlah pesan | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |
| **I3** | Kampanye OTA normal berhasil (`IDLE` $\rightarrow$ `CONFIRMED`) | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |
| **I4** | Kampanye OTA gagal & rollback (`ROLLED_BACK`) | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |
| **I5** | Laporan PDF otomatis 5C atas data nyata I2–I4 (`synthetic` tersaring) | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |
| **I6** | Uji ketahanan (putus jaringan, restart broker, matikan papan paksa / LWT) | *Menunggu sesi integrasi 5A–5C* | — | — | **BELUM** |

> **Catatan Kejujuran Status (Bagian 2.2 Aturan I3 & Bagian 14.3)**: Seluruh pengujian internal platform Kelas 5C (`T-ING-01` s.d. `T-SEC-04`) diverifikasi dengan rangkaian otomatis `tools/uji_5c_lengkap.py`. Sesi integrasi lintas kelas `I1`–`I6` bersama perangkat keras fisik Kelas 5A tetap dilaporkan terbuka (`BELUM`) sampai sesi laboratorium dilaksanakan dan berita acara ini ditandatangani perwakilan kedua kelas.
