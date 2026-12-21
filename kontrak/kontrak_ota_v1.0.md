# Kontrak Manifes dan Protokol OTA v1.0 (`kontrak_ota_v1.0.md`)

> **Status Dokumen**: Draf v1.0 Pasangan Kelompok 3 — Kelas 5C (Nailah Amanatuz Zahrah `2042241125`, Luthfiana Alzenayu Gyonina `2042241117`) & Kelas 5A (Angelena Excel Nansiana `2042241108`, Erlysa Laylatul Khotimah `2042241057`) berdasarkan **Lampiran B** Panduan Penugasan.

---

## 1. Prinsip Rancangan Wajib (Bagian 10.1)

1. **O1 — Dua slot A/B**: Firmware baru ditulis hanya ke slot pasif (`ota_0` vs `ota_1`). Slot aktif tidak pernah ditimpa.
2. **O2 — Verifikasi sebelum boot**: Hash SHA-256 seluruh biner dibaca ulang dari partisi pasif dan dicocokkan dengan `fw_sha256` sebelum slot pasif ditandai *bootable*.
3. **O3 — Uji mandiri pasca-boot**: Pada boot pertama slot baru, firmware wajib lulus 3 pemeriksaan sebelum `CONFIRMED`; jika gagal atau melewati `timeout_self_test_s`, firmware kembali (*rollback*) ke slot lama.
4. **O4 — Anti-downgrade**: `fw_version_code` wajib lebih besar dari versi berjalan, kecuali `allow_downgrade: true` atau melalui jalur *rollback*.
5. **O5 — Audit transisi penuh**: Setiap transisi keadaan dilaporkan pada topik `ota/status`.

---

## 2. Manifes OTA (`ota/offer`, Listing B.1 & Tabel B.1)

Diterbitkan oleh server OTA (5C) ke `iot5/{tenant}/{device_id}/ota/offer` (QoS 1):

```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-2026-01",
  "device_id": "g03-b01",
  "ts": "2026-12-17T08:30:00Z",

  "fw_version": "0.2.0",
  "fw_version_code": 2,
  "fw_sha256": "<64-hex-sha256-biner>",
  "fw_size_byte": 1048576,

  "chunk_size_byte": 2048,
  "chunk_count": 512,
  "chunk_encoding": "base64",

  "min_fw_version_code": 1,
  "allow_downgrade": false,

  "timeout_unduh_s": 300,
  "timeout_self_test_s": 60,

  "catatan": "Contoh ilustratif nilai parameter baku M2."
}
```

### Parameter Baku yang Diusulkan untuk M2:
- `chunk_size_byte`: **`2048` byte** biner mentah per potongan ($\approx 2732$ karakter base64, sehingga total muatan JSON `< 4096` byte sesuai batas V6 kontrak MQTT).
- `timeout_unduh_s`: **`300` detik** (5 menit sejak masuk `DOWNLOADING`).
- `timeout_self_test_s`: **`60` detik** (1 menit sejak masuk `SELF_TEST`).

---

## 3. Muatan Potongan & Penulisan Idempoten (`ota/chunk`, Lampiran B.2)

```json
{
  "schema_version": "1.0",
  "campaign_id": "ota-2026-01",
  "device_id": "g03-b01",
  "seq": 0,
  "total": 512,
  "data": "<potongan-biner-base64>",
  "chunk_sha256": "<64-hex-sha256-potongan-biner-mentah>"
}
```

- **Aturan Idempotensi (`T-OTA-07`)**: Perangkat menulis biner hasil dekode base64 ke offset flash `seq * chunk_size_byte` agar potongan duplikat atau datang tidak berurutan tidak merusak citra biner.

---

## 4. Daftar 10 Keadaan & Alasan yang Diizinkan (Tabel B.2)

| `state` | Kapan Diterbitkan | Nilai `alasan` yang Diizinkan |
| :--- | :--- | :--- |
| `IDLE` | Saat boot normal & setelah kampanye selesai/batal | `null`, `"kampanye_selesai"`, `"kampanye_dibatalkan"` |
| `OFFERED` | Manifes diterima dan sedang diperiksa | `null` |
| `DOWNLOADING` | Pemeriksaan manifes lulus, slot pasif siap | `null` |
| `VERIFYING` | Seluruh `chunk_count` potongan diterima | `null` |
| `READY_TO_BOOT` | SHA-256 biner cocok, slot pasif ditandai bootable | `null` |
| `REBOOTING` | Tepat sebelum `restart()` | `null` |
| `SELF_TEST` | Boot pertama dari slot baru | `null` |
| `CONFIRMED` | Uji mandiri 3 langkah lulus | `null`, `"rollback_selesai"` |
| `FAILED` | Gagal sebelum boot (slot aktif utuh) | `"manifes_tidak_sah"`, `"versi_turun"`, `"ukuran_melebihi_slot"`, `"unduh_tidak_lengkap"`, `"hash_tidak_cocok"`, `"tulis_flash_gagal"` |
| `ROLLED_BACK` | Gagal setelah boot / watchdog | `"self_test_gagal"`, `"self_test_timeout"`, `"boot_gagal_watchdog"` |

---

## 5. Riwayat Versi & Pengesahan M2 (Lampiran B.6)

| Versi | Tanggal | Disetujui Oleh (5A / 5C) | Perubahan |
| :--- | :--- | :--- | :--- |
| `1.0-draft` | `2026-12-17` | `[PERWAKILAN 5A]` / `Nailah A.Z. & Luthfiana A.G. (5C)` | Draf awal Kelompok 3 siap pemeriksaan silang M2 |
| `1.0` | `[ISI TANGGAL M2]` | `[NAMA PERWAKILAN 5A]` / `[NAMA PERWAKILAN 5C]` | Versi beku resmi Milestone M2 (`[PERLU VERIFIKASI]` tanda tangan silang 5A) |
