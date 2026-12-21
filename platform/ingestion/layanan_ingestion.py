#!/usr/bin/env python3
"""Layanan Penerimaan (Ingestion) Platform Kelas 5C — Kelompok 3.

Berlangganan `iot5/+/+/#`, memvalidasi muatan terhadap `platform/skema/muatan_v1.0.json`
(aturan V1-V8), membuang duplikat QoS 1 melalui batasan keunikan basis data,
mencatat penolakan utuh ke `surat_mati`, dan memperbarui status perangkat.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

import jsonschema

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR / "platform" / "azure"))
from azure_bridge import AzureCosmosBridge, AzureIoTHubBridge, muat_env_lokal
DEFAULT_SKEMA = ROOT_DIR / "platform" / "skema" / "muatan_v1.0.json"
DEFAULT_DB = ROOT_DIR / "platform" / "basisdata" / "iot5_5c.db"
DEFAULT_SQL = ROOT_DIR / "platform" / "basisdata" / "skema.sql"

RE_DEVICE_AMAN = re.compile(r"^[a-z0-9-]+$")
RE_KARAKTER_BERBAHAYA = re.compile(r"[\\{}$&#%^_~`|;<>]")


def waktu_utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bersihkan_teks(teks: str | None, maks: int = 256) -> str:
    """Menetralkan karakter khusus shell/LaTeX dari teks perangkat (Bagian 11.5)."""
    if not teks:
        return ""
    bersih = RE_KARAKTER_BERBAHAYA.sub("", str(teks))
    return " ".join(bersih.split())[:maks]


def muat_skema(path_skema: Path = DEFAULT_SKEMA) -> dict[str, Any]:
    return json.loads(path_skema.read_text(encoding="utf-8"))


def buka_db(path_db: Path = DEFAULT_DB, path_sql: Path = DEFAULT_SQL) -> sqlite3.Connection:
    path_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path_db), check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(path_sql.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def _catat_surat_mati(
    conn: sqlite3.Connection,
    ts_terima: str,
    topik: str,
    alasan: str,
    muatan_teks: str,
    device_id: str = "unknown",
    subtopik: str = "unknown",
) -> None:
    conn.execute(
        """
        INSERT INTO surat_mati (ts_terima, topik_asal, versi_diharapkan, alasan_penolakan, muatan_utuh)
        VALUES (?, ?, '1.0', ?, ?)
        """,
        (ts_terima, topik, alasan, muatan_teks),
    )
    conn.execute(
        """
        INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil)
        VALUES (?, ?, ?, 'ditolak')
        """,
        (ts_terima, device_id, subtopik),
    )
    conn.commit()


def _validasi_skema_topik(
    skema_induk: dict[str, Any], subtopik: str, data: dict[str, Any]
) -> str | None:
    """Mengembalikan None jika sah, atau kode alasan penolakan V2/V3/V4."""
    versi = data.get("schema_version")
    if versi is None:
        return "medan_hilang:schema_version"
    if not isinstance(versi, str) or versi not in skema_induk["allowed_schema_versions"]:
        return "versi_tidak_dikenal"

    skema_topik = skema_induk["topics"].get(subtopik)
    if skema_topik is None:
        return "topik_tidak_dikenal"

    gabungan = {
        "$schema": skema_induk.get("$schema"),
        "$defs": skema_induk.get("$defs", {}),
        **skema_topik,
    }
    validator = jsonschema.Draft202012Validator(gabungan)
    galat = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
    if not galat:
        return None

    e = galat[0]
    if e.validator == "required":
        m = re.search(r"'([^']+)' is a required property", e.message)
        medan = m.group(1) if m else "tidak_diketahui"
        return f"medan_hilang:{medan}"
    return "tipe_salah"


def _ekstrak_gas_ppm(nilai: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    """Mengekstrak CO, CH4, C2H4 (ppm) dengan toleransi variasi nama kunci dari 5A."""
    lower_map = {str(k).lower(): v for k, v in nilai.items() if v is not None}

    def ambil(*kandidat: str) -> float | None:
        for k in kandidat:
            if k in lower_map:
                return float(lower_map[k])
        return None

    return (
        ambil("co_ppm", "co", "karbon_monoksida", "karbon_monoksida_ppm"),
        ambil("methane_ppm", "metana_ppm", "methane", "metana", "ch4", "ch4_ppm"),
        ambil("ethylene_ppm", "etilena_ppm", "ethylene", "etilena", "c2h4", "c2h4_ppm"),
    )


def _cek_rentang_inferensi(skema: dict[str, Any], data: dict[str, Any]) -> int:
    rng = skema["ranges"]
    lat = data.get("latensi_inferensi_us", 0)
    if not (rng["latensi_inferensi_us"][0] <= lat <= rng["latensi_inferensi_us"][1]):
        return 1
    co, ch4, c2h4 = _ekstrak_gas_ppm(data.get("nilai") or {})
    for k, val in (("co_ppm", co), ("methane_ppm", ch4), ("ethylene_ppm", c2h4)):
        if val is not None:
            lo, hi = rng[k]
            if not (lo <= val <= hi):
                return 1
    return 0


def _cek_rentang_raw(skema: dict[str, Any], data: dict[str, Any]) -> int:
    rng = skema["ranges"]
    for r in data.get("resistansi_kohm", []):
        v = float(r)
        if not (rng["resistansi_kohm_min_excl"] < v <= rng["resistansi_kohm_max"]):
            return 1
    return 0


def proses_pesan(
    conn: sqlite3.Connection,
    skema: dict[str, Any],
    topik: str,
    muatan_mentah: bytes,
    ts_terima: str | None = None,
) -> tuple[str, str]:
    """Memproses 1 pesan MQTT. Mengembalikan (status, detail): 'diterima'|'ditolak'|'duplikat'|'diabaikan'."""
    ts_now = ts_terima or waktu_utc_iso()
    bagian = topik.split("/")
    if len(bagian) != 5 or bagian[0] != "iot5":
        teks = muatan_mentah.decode("utf-8", errors="replace")
        _catat_surat_mati(conn, ts_now, topik, "topik_tidak_sah", teks)
        return ("ditolak", "topik_tidak_sah")

    _, tenant, topic_device_id, kategori, sub = bagian
    subtopik = f"{kategori}/{sub}"

    if subtopik in ("ota/offer", "ota/chunk"):
        return ("diabaikan", subtopik)

    # V6: Batas ukuran maksimum 4096 byte
    maks_byte = int(skema.get("max_payload_bytes", 4096))
    if len(muatan_mentah) > maks_byte:
        teks = muatan_mentah[:512].decode("utf-8", errors="replace") + "...[TERPOTONG]"
        _catat_surat_mati(conn, ts_now, topik, "terlalu_besar", teks, topic_device_id, subtopik)
        return ("ditolak", "terlalu_besar")

    teks = muatan_mentah.decode("utf-8", errors="replace")

    # V1: JSON sah
    try:
        data = json.loads(teks)
    except json.JSONDecodeError:
        _catat_surat_mati(conn, ts_now, topik, "json_tidak_sah", teks, topic_device_id, subtopik)
        return ("ditolak", "json_tidak_sah")

    if not isinstance(data, dict):
        _catat_surat_mati(conn, ts_now, topik, "json_tidak_sah", teks, topic_device_id, subtopik)
        return ("ditolak", "json_tidak_sah")

    # V2, V3, V4: Validasi skema deklaratif
    alasan_skema = _validasi_skema_topik(skema, subtopik, data)
    if alasan_skema is not None:
        _catat_surat_mati(conn, ts_now, topik, alasan_skema, teks, topic_device_id, subtopik)
        return ("ditolak", alasan_skema)

    # V5: device_id muatan harus sama dengan topik
    payload_dev = data.get("device_id")
    if payload_dev is not None and payload_dev != topic_device_id:
        _catat_surat_mati(conn, ts_now, topik, "id_tidak_cocok", teks, topic_device_id, subtopik)
        return ("ditolak", "id_tidak_cocok")

    if not RE_DEVICE_AMAN.match(topic_device_id):
        _catat_surat_mati(conn, ts_now, topik, "tipe_salah", teks, "invalid", subtopik)
        return ("ditolak", "tipe_salah")

    if subtopik == "ota/ack":
        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (?, ?, ?, 'diterima')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("diterima", "ota/ack")

    ts_sync = 1 if data["ts_sync"] else 0
    ts_raw = str(data["ts"]).strip()
    if ts_raw and not ts_raw.endswith("Z") and "+" not in ts_raw[10:]:
        ts_raw = ts_raw + "Z"
    if ts_sync == 1 and not ts_raw.startswith("1970-"):
        ts_efektif = ts_raw
    else:
        ts_efektif = ts_now
    synthetic = 1 if data["synthetic"] else 0
    mode = data["mode"]
    msg_id = data["msg_id"]
    fw_version = bersihkan_teks(data["fw_version"], 64)

    # Bagian 11.5: Konversi eksplisit seluruh nilai numerik di sisi platform; tolak NaN/Inf ke surat mati
    try:
        if subtopik == "telemetry/inference":
            int(data["uptime_ms"])
            int(data["latensi_inferensi_us"])
            co_v, ch4_v, c2h4_v = _ekstrak_gas_ppm(data.get("nilai") or {})
            for v in (co_v, ch4_v, c2h4_v):
                if v is not None and not (v == v and abs(v) != float("inf")):
                    raise ValueError("non-finite")
        elif subtopik == "telemetry/raw":
            int(data["uptime_ms"])
            for v in data["nilai_adc"]:
                int(v)
            for r in data["resistansi_kohm"]:
                vr = float(r)
                if not (vr == vr and abs(vr) != float("inf")):
                    raise ValueError("non-finite")
        elif subtopik == "telemetry/health":
            int(data["heap_bebas_byte"])
            int(data["rssi_dbm"])
            int(data["reconnect_count"])
            int(data["publish_gagal_count"])
        elif subtopik == "event/alarm":
            vp = float(data["nilai_pemicu"])
            va = float(data["ambang"])
            if not (vp == vp and va == va and abs(vp) != float("inf") and abs(va) != float("inf")):
                raise ValueError("non-finite")
    except (ValueError, TypeError):
        _catat_surat_mati(conn, ts_now, topik, "tipe_salah", teks, topic_device_id, subtopik)
        return ("ditolak", "tipe_salah")

    try:
        if subtopik == "telemetry/inference":
            di_luar = _cek_rentang_inferensi(skema, data)
            co_ppm, methane_ppm, ethylene_ppm = _ekstrak_gas_ppm(data.get("nilai") or {})
            conn.execute(
                """
                INSERT INTO telemetri_inferensi (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_perangkat, ts_sync, ts_terima, ts_efektif, uptime_ms,
                    model_id, model_sha256, tugas, label, co_ppm, methane_ppm, ethylene_ppm,
                    latensi_inferensi_us, sumber_cuplikan, di_luar_rentang
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    data["ts"], ts_sync, ts_now, ts_efektif, int(data["uptime_ms"]),
                    bersihkan_teks(data["model_id"], 64), bersihkan_teks(data["model_sha256"], 128),
                    data["tugas"], bersihkan_teks(data.get("label"), 64) if data.get("label") else None,
                    co_ppm, methane_ppm, ethylene_ppm,
                    int(data["latensi_inferensi_us"]),
                    bersihkan_teks(data.get("sumber_cuplikan"), 128) if data.get("sumber_cuplikan") else None,
                    di_luar,
                ),
            )
        elif subtopik == "telemetry/raw":
            di_luar = _cek_rentang_raw(skema, data)
            conn.execute(
                """
                INSERT INTO telemetri_raw (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, nilai_adc_json, resistansi_kohm_json, di_luar_rentang
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, json.dumps(data["nilai_adc"]), json.dumps(data["resistansi_kohm"]), di_luar,
                ),
            )
        elif subtopik == "telemetry/health":
            conn.execute(
                """
                INSERT INTO telemetri_health (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, heap_bebas_byte, rssi_dbm, reconnect_count,
                    publish_gagal_count, reset_reason, slot_aktif
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, int(data["heap_bebas_byte"]), int(data["rssi_dbm"]),
                    int(data["reconnect_count"]), int(data["publish_gagal_count"]),
                    bersihkan_teks(data["reset_reason"], 32), bersihkan_teks(data["slot_aktif"], 16),
                ),
            )
        elif subtopik == "event/alarm":
            conn.execute(
                """
                INSERT INTO kejadian_alarm (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    ts_efektif, ts_terima, jenis, tingkat, nilai_pemicu, ambang, pesan_bersih
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    ts_efektif, ts_now, data["jenis"], data["tingkat"],
                    float(data["nilai_pemicu"]), float(data["ambang"]), bersihkan_teks(data["pesan"], 256),
                ),
            )
        elif subtopik == "state/online":
            conn.execute(
                """
                INSERT INTO status_online_riwayat (
                    tenant, device_id, msg_id, schema_version, mode, synthetic, fw_version,
                    status, alasan, slot_aktif, ts_efektif, ts_terima
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], mode, synthetic, fw_version,
                    data["status"], data["alasan"], bersihkan_teks(data["slot_aktif"], 16), ts_efektif, ts_now,
                ),
            )
            conn.execute(
                """
                INSERT INTO perangkat (device_id, tenant, status_online, alasan_online, fw_version_telemetri, slot_aktif, terakhir_dilihat)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    status_online = excluded.status_online,
                    alasan_online = excluded.alasan_online,
                    fw_version_telemetri = excluded.fw_version_telemetri,
                    slot_aktif = excluded.slot_aktif,
                    terakhir_dilihat = excluded.terakhir_dilihat
                """,
                (topic_device_id, tenant, data["status"], data["alasan"], fw_version, bersihkan_teks(data["slot_aktif"], 16), ts_now),
            )
        elif subtopik == "ota/status":
            conn.execute(
                """
                INSERT INTO ota_status_riwayat (
                    tenant, device_id, msg_id, schema_version, synthetic, campaign_id,
                    state, state_sebelumnya, alasan, chunk_diterima, chunk_total,
                    fw_version_berjalan, fw_version_sasaran, slot_aktif, slot_sasaran,
                    ts_efektif, ts_terima
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tenant, topic_device_id, msg_id, data["schema_version"], synthetic,
                    bersihkan_teks(data["campaign_id"], 64), data["state"],
                    bersihkan_teks(data.get("state_sebelumnya"), 32) if data.get("state_sebelumnya") else None,
                    bersihkan_teks(data.get("alasan"), 64) if data.get("alasan") else None,
                    data.get("chunk_diterima"), data.get("chunk_total"),
                    bersihkan_teks(data["fw_version_berjalan"], 64),
                    bersihkan_teks(data.get("fw_version_sasaran"), 64) if data.get("fw_version_sasaran") else None,
                    bersihkan_teks(data["slot_aktif"], 16),
                    bersihkan_teks(data.get("slot_sasaran"), 16) if data.get("slot_sasaran") else None,
                    ts_efektif, ts_now,
                ),
            )
            if data["state"] in ("CONFIRMED", "FAILED", "ROLLED_BACK"):
                conn.execute(
                    """
                    UPDATE ota_kampanye
                    SET status_akhir = ?, selesai_pada = ?, alasan_gagal = ?
                    WHERE campaign_id = ?
                    """,
                    (data["state"], ts_now, data.get("alasan"), data["campaign_id"]),
                )

        # D2: Versi firmware pada daftar perangkat selalu diperbarui dari telemetri nyata
        if subtopik != "state/online":
            conn.execute(
                """
                INSERT INTO perangkat (device_id, tenant, status_online, alasan_online, fw_version_telemetri, slot_aktif, terakhir_dilihat)
                VALUES (?, ?, 'online', 'telemetri', ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    fw_version_telemetri = excluded.fw_version_telemetri,
                    terakhir_dilihat = excluded.terakhir_dilihat
                """,
                (topic_device_id, tenant, fw_version, bersihkan_teks(data.get("slot_aktif"), 16) or None, ts_now),
            )

        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (?, ?, ?, 'diterima')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("diterima", subtopik)

    except sqlite3.IntegrityError:
        # V7: Duplikat QoS 1 berdasarkan UNIQUE(device_id, msg_id) di tingkat basis data
        conn.rollback()
        conn.execute(
            "INSERT INTO penghitung_penerimaan (ts_catatan, device_id, subtopik, hasil) VALUES (?, ?, ?, 'duplikat')",
            (ts_now, topic_device_id, subtopik),
        )
        conn.commit()
        return ("duplikat", msg_id)


def main() -> int:
    muat_env_lokal()
    parser = argparse.ArgumentParser(description="Layanan Ingestion Platform Kelas 5C (Kelompok 3)")
    parser.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "broker.hivemq.com"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    parser.add_argument("--tls", action="store_true", default=os.getenv("IOT5_MQTT_TLS", "false").lower() in ("1", "true", "yes"))
    parser.add_argument("--topik", default=os.getenv("IOT5_MQTT_TOPIC", "iot5/g03/+/#"))
    parser.add_argument("--db", default=os.getenv("IOT5_DB_PATH", str(DEFAULT_DB)))
    parser.add_argument("--skema", default=str(DEFAULT_SKEMA))
    args = parser.parse_args()

    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    skema = muat_skema(Path(args.skema))
    conn = buka_db(Path(args.db))
    cosmos_bridge = AzureCosmosBridge()
    azure_bridge = AzureIoTHubBridge()
    if cosmos_bridge.aktif:
        print(f"[COSMOS] Bridge aktif -> {cosmos_bridge.database}/{cosmos_bridge.container}")
    if azure_bridge.aktif:
        print(f"[IOTHUB] Bridge aktif -> {azure_bridge.host} (DeviceId: {azure_bridge.device_id})")
    if not cosmos_bridge.aktif and not azure_bridge.aktif:
        print("[AZURE] Bridge nonaktif (isi COSMOS_ENABLED=true di .env untuk mengaktifkan).")

    def on_connect(client, userdata, flags, reason_code, properties=None):
        print(f"[INGESTION] Terhubung ke {args.host}:{args.port}, langganan {args.topik}")
        client.subscribe(args.topik, qos=1)

    def _kirim_azure_async(subtopik: str, payload_bytes: bytes) -> None:
        try:
            data = json.loads(payload_bytes.decode("utf-8"))
            if cosmos_bridge.aktif:
                ok_c, info_c = cosmos_bridge.kirim_dokumen(subtopik, data)
                if not ok_c:
                    print(f"[COSMOS] Gagal kirim ({subtopik}): {info_c}", flush=True)
            if azure_bridge.aktif:
                ok_i, info_i = azure_bridge.kirim_event(subtopik, data)
                if not ok_i:
                    print(f"[IOTHUB] Gagal kirim ({subtopik}): {info_i}", flush=True)
        except Exception as exc:
            print(f"[AZURE] Galat bridge: {exc}", flush=True)

    def on_message(client, userdata, msg):
        status, detail = proses_pesan(conn, skema, msg.topic, msg.payload)
        if status != "diabaikan":
            print(f"[INGESTION] {status.upper()} | {msg.topic} | {detail}", flush=True)
        if (
            (cosmos_bridge.aktif or azure_bridge.aktif)
            and status == "diterima"
            and detail in ("telemetry/inference", "event/alarm", "state/online", "ota/status")
        ):
            threading.Thread(target=_kirim_azure_async, args=(detail, msg.payload), daemon=True).start()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iot5-5c-k3-ingestion")
    if args.tls or int(args.port) == 8883:
        client.tls_set()
    user = os.getenv("IOT5_MQTT_USER")
    pw = os.getenv("IOT5_MQTT_PASS")
    if user:
        client.username_pw_set(user, pw or None)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n[INGESTION] Dihentikan.")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
