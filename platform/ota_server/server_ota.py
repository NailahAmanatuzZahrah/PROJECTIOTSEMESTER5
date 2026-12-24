#!/usr/bin/env python3
"""Server OTA & Registri Firmware Platform Kelas 5C — Kelompok 3 (Bagian 10.3 & Lampiran B).

Menyediakan:
1. Pendaftaran biner firmware ke `ota_registri` & ekspor `hasil/registri_firmware.csv`.
2. Pembangkitan manifes `ota/offer` & pemotongan biner `ota/chunk` (base64, laju terkendali).
3. Riwayat kampanye lengkap termasuk kegagalan (`FAILED` / `ROLLED_BACK`).
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR / "platform" / "azure"))
from azure_bridge import muat_env_lokal
DEFAULT_DB = ROOT_DIR / "platform" / "basisdata" / "iot5_5c.db"
DEFAULT_SQL = ROOT_DIR / "platform" / "basisdata" / "skema.sql"
DEFAULT_REGISTRI_CSV = ROOT_DIR / "hasil" / "registri_firmware.csv"


def waktu_utc_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def buka_db(path_db: Path = DEFAULT_DB) -> sqlite3.Connection:
    path_db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path_db))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(DEFAULT_SQL.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def hitung_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def daftar_firmware(
    conn: sqlite3.Connection,
    path_biner: Path,
    fw_version: str,
    fw_version_code: int,
    chunk_size_byte: int = 2048,
    catatan: str = "",
    path_csv: Path = DEFAULT_REGISTRI_CSV,
) -> dict[str, Any]:
    data = path_biner.read_bytes()
    fw_sha256 = hitung_sha256_bytes(data)
    fw_size = len(data)
    chunk_count = math.ceil(fw_size / chunk_size_byte)
    ts = waktu_utc_iso()

    conn.execute(
        """
        INSERT INTO ota_registri (
            fw_version, fw_version_code, fw_sha256, fw_size_byte,
            chunk_size_byte, chunk_count, path_biner, catatan, dibuat_pada
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(fw_version_code) DO UPDATE SET
            fw_version = excluded.fw_version,
            fw_sha256 = excluded.fw_sha256,
            fw_size_byte = excluded.fw_size_byte,
            chunk_size_byte = excluded.chunk_size_byte,
            chunk_count = excluded.chunk_count,
            path_biner = excluded.path_biner,
            catatan = excluded.catatan,
            dibuat_pada = excluded.dibuat_pada
        """,
        (fw_version, fw_version_code, fw_sha256, fw_size, chunk_size_byte, chunk_count, str(path_biner), catatan, ts),
    )
    conn.commit()
    ekspor_registri_csv(conn, path_csv)
    return {
        "fw_version": fw_version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "fw_size_byte": fw_size,
        "chunk_size_byte": chunk_size_byte,
        "chunk_count": chunk_count,
    }


def ekspor_registri_csv(conn: sqlite3.Connection, path_csv: Path = DEFAULT_REGISTRI_CSV) -> None:
    path_csv.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        """
        SELECT r.fw_version, r.fw_version_code, r.fw_sha256, r.fw_size_byte,
               r.chunk_size_byte, r.chunk_count, r.dibuat_pada,
               COALESCE(k.campaign_id, '-') AS campaign_id,
               COALESCE(k.device_id, '-') AS device_id,
               COALESCE(k.status_akhir, 'TERDAFTAR') AS status_akhir,
               COALESCE(k.alasan_gagal, '') AS alasan_gagal
        FROM ota_registri r
        LEFT JOIN ota_kampanye k ON k.fw_version_code = r.fw_version_code
        ORDER BY r.fw_version_code ASC, k.mulai_pada ASC
        """
    ).fetchall()
    with path_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "fw_version", "fw_version_code", "fw_sha256", "fw_size_byte",
            "chunk_size_byte", "chunk_count", "dibuat_pada",
            "campaign_id", "device_id", "status_akhir", "alasan_gagal",
        ])
        w.writerows(rows)


def bangun_manifes_dan_potongan(
    campaign_id: str,
    device_id: str,
    fw_version: str,
    fw_version_code: int,
    biner: bytes,
    chunk_size_byte: int = 2048,
    min_fw_version_code: int = 1,
    allow_downgrade: bool = False,
    timeout_unduh_s: int = 300,
    timeout_self_test_s: int = 60,
    ts: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Membangkitkan manifes `ota/offer` dan daftar `ota/chunk` sesuai Lampiran B."""
    ts_now = ts or waktu_utc_iso()
    fw_sha256 = hitung_sha256_bytes(biner)
    fw_size = len(biner)
    chunk_count = math.ceil(fw_size / chunk_size_byte)

    manifes = {
        "schema_version": "1.0",
        "campaign_id": campaign_id,
        "device_id": device_id,
        "ts": ts_now,
        "fw_version": fw_version,
        "fw_version_code": fw_version_code,
        "fw_sha256": fw_sha256,
        "fw_size_byte": fw_size,
        "chunk_size_byte": chunk_size_byte,
        "chunk_count": chunk_count,
        "chunk_encoding": "base64",
        "min_fw_version_code": min_fw_version_code,
        "allow_downgrade": allow_downgrade,
        "timeout_unduh_s": timeout_unduh_s,
        "timeout_self_test_s": timeout_self_test_s,
        "catatan": "Dibangkitkan oleh server_ota.py Kelas 5C Kelompok 3",
    }

    potongan: list[dict[str, Any]] = []
    for seq in range(chunk_count):
        mulai = seq * chunk_size_byte
        irisan = biner[mulai : mulai + chunk_size_byte]
        potongan.append({
            "schema_version": "1.0",
            "campaign_id": campaign_id,
            "device_id": device_id,
            "seq": seq,
            "total": chunk_count,
            "data": base64.b64encode(irisan).decode("ascii"),
            "chunk_sha256": hitung_sha256_bytes(irisan),
        })
    return manifes, potongan


def jalankan_kampanye_mqtt(
    conn: sqlite3.Connection,
    host: str,
    port: int,
    tenant: str,
    device_id: str,
    campaign_id: str,
    fw_version_code: int,
    laju_per_detik: float = 20.0,
    progress_cb: Any = None,
) -> int:
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    baris = conn.execute(
        "SELECT fw_version, chunk_size_byte, path_biner FROM ota_registri WHERE fw_version_code = ?",
        (fw_version_code,),
    ).fetchone()
    if baris is None:
        print(f"fw_version_code={fw_version_code} belum terdaftar.", file=sys.stderr)
        return 1

    fw_version, chunk_size_byte, path_biner = baris
    biner = Path(path_biner).read_bytes()
    manifes, potongan = bangun_manifes_dan_potongan(
        campaign_id=campaign_id,
        device_id=device_id,
        fw_version=fw_version,
        fw_version_code=fw_version_code,
        biner=biner,
        chunk_size_byte=chunk_size_byte,
    )

    ts_now = waktu_utc_iso()
    conn.execute(
        """
        INSERT OR REPLACE INTO ota_kampanye (campaign_id, device_id, fw_version, fw_version_code, status_akhir, mulai_pada)
        VALUES (?, ?, ?, ?, 'OFFERED', ?)
        """,
        (campaign_id, device_id, fw_version, fw_version_code, ts_now),
    )
    conn.commit()
    ekspor_registri_csv(conn)

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"iot5-5c-k3-ota-{campaign_id}-{int(time.time())}",
    )
    use_tls = os.getenv("IOT5_MQTT_TLS", "false").lower() in ("1", "true", "yes") or int(port) == 8883
    if use_tls:
        client.tls_set()
    user = os.getenv("IOT5_MQTT_USER")
    pw = os.getenv("IOT5_MQTT_PASS")
    if user:
        client.username_pw_set(user, pw or None)
    client.connect(host, port, keepalive=60)
    client.loop_start()

    topik_offer = f"iot5/{tenant}/{device_id}/ota/offer"
    topik_chunk = f"iot5/{tenant}/{device_id}/ota/chunk"
    if progress_cb:
        progress_cb(0, len(potongan), "Mengirim manifes ota/offer...")
    client.publish(topik_offer, json.dumps(manifes), qos=1).wait_for_publish(timeout=15)
    print(f"[OTA-SERVER] Manifes dikirim ke {topik_offer} ({len(potongan)} potongan)", flush=True)
    time.sleep(1.0)

    jeda = 1.0 / max(min(laju_per_detik, 10.0), 1.0)
    for idx_p, p in enumerate(potongan, start=1):
        for _ in range(3):
            try:
                if not client.is_connected():
                    client.reconnect()
                    time.sleep(0.5)
                client.publish(topik_chunk, json.dumps(p), qos=1).wait_for_publish(timeout=15)
                break
            except Exception:
                time.sleep(1.0)
        else:
            raise RuntimeError(f"Gagal mengirim potongan seq={p['seq']} setelah 3 percobaan")
        if progress_cb:
            progress_cb(idx_p, len(potongan), f"Mengirim potongan {idx_p}/{len(potongan)}...")
        time.sleep(jeda)

    print(f"[OTA-SERVER] Seluruh {len(potongan)} potongan selesai dikirim.", flush=True)
    client.loop_stop()
    client.disconnect()
    return 0


def main() -> int:
    muat_env_lokal()
    parser = argparse.ArgumentParser(description="Server OTA & Registri Firmware Kelas 5C (Kelompok 3)")
    parser.add_argument("--db", default=os.getenv("IOT5_DB_PATH", str(DEFAULT_DB)))
    sub = parser.add_subparsers(dest="aksi", required=True)

    p_reg = sub.add_parser("daftar", help="Daftarkan biner firmware ke registri")
    p_reg.add_argument("--biner", required=True)
    p_reg.add_argument("--versi", required=True)
    p_reg.add_argument("--kode", type=int, required=True)
    p_reg.add_argument("--catatan", default="")

    p_kam = sub.add_parser("kampanye", help="Terbitkan ota/offer dan ota/chunk lewat MQTT")
    p_kam.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "broker.hivemq.com"))
    p_kam.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    p_kam.add_argument("--tenant", default=os.getenv("IOT5_TENANT", "g03"))
    p_kam.add_argument("--device", default="g03-b01")
    p_kam.add_argument("--campaign", required=True)
    p_kam.add_argument("--kode", type=int, required=True)
    p_kam.add_argument("--laju", type=float, default=20.0)

    args = parser.parse_args()
    conn = buka_db(Path(args.db))
    try:
        if args.aksi == "daftar":
            info = daftar_firmware(conn, Path(args.biner), args.versi, args.kode, catatan=args.catatan)
            print(json.dumps(info, indent=2))
            return 0
        if args.aksi == "kampanye":
            return jalankan_kampanye_mqtt(
                conn, args.host, args.port, args.tenant, args.device, args.campaign, args.kode, args.laju
            )
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
