#!/usr/bin/env python3
"""Bridge Opsional ke Azure (Azure Cosmos DB & Azure IoT Hub).

Membaca konfigurasi dari environment / berkas `.env` lokal (tidak pernah ditulis
di kode sumber, sesuai Bagian 17.1).

1. Azure Cosmos DB (NoSQL REST API, HMAC-SHA256):
   - COSMOS_ENABLED=true
   - COSMOS_ENDPOINT=https://<akun>.documents.azure.com:443/
   - COSMOS_KEY=<primary-master-key-base64>
   - COSMOS_DATABASE=<nama-db>
   - COSMOS_CONTAINER=<nama-container>
   - COSMOS_PARTITION_KEY_FIELDS=device_id
   - COSMOS_PARTITION_KEY_VALUE=g03-b01

2. Azure IoT Hub (D2C REST API + SAS Token):
   - AZURE_IOTHUB_ENABLED=true
   - AZURE_IOTHUB_CONNECTION_STRING=HostName=...;DeviceId=...;SharedAccessKey=...
"""

from __future__ import annotations

import argparse
import base64
import email.utils
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def muat_env_lokal(path_env: Path | None = None) -> None:
    """Memuat pasangan KEY=VALUE dari berkas `.env` jika ada (tanpa menimpa env OS)."""
    if path_env is None:
        path_env = Path(__file__).resolve().parents[2] / ".env"
    if not path_env.exists():
        return
    for raw_line in path_env.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def buat_auth_cosmos(verb: str, resource_type: str, link: str, date_str: str, key_b64: str) -> str:
    """Membangkitkan header authorization Cosmos DB Master Key (REST API 2018-12-31)."""
    payload = f"{verb.lower()}\n{resource_type}\n{link}\n{date_str.lower()}\n\n".encode("utf-8")
    key_bytes = base64.b64decode(key_b64)
    sig = base64.b64encode(hmac.new(key_bytes, payload, hashlib.sha256).digest()).decode("utf-8")
    return urllib.parse.quote(f"type=master&ver=1.0&sig={sig}", safe="")


class AzureCosmosBridge:
    """Pengirim dokumen telemetri valid dari platform 5C ke Azure Cosmos DB."""

    def __init__(self) -> None:
        muat_env_lokal()
        enabled_env = os.getenv("COSMOS_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
        self.endpoint = os.getenv("COSMOS_ENDPOINT", "").strip().rstrip("/")
        self.key = os.getenv("COSMOS_KEY", "").strip()
        self.database = os.getenv("COSMOS_DATABASE", "").strip()
        self.container = os.getenv("COSMOS_CONTAINER", "").strip()
        pk_raw = os.getenv("COSMOS_PARTITION_KEY_FIELDS", "device_id").strip()
        self.partition_key_fields = [f.strip().lstrip("/") for f in pk_raw.split(",") if f.strip()] or ["device_id"]
        self.partition_key_value = os.getenv("COSMOS_PARTITION_KEY_VALUE", "g03-b01").strip() or "g03-b01"
        self.aktif = bool(enabled_env and self.endpoint and self.key and self.database and self.container)

    def kirim_dokumen(self, subtopik: str, payload: dict[str, Any], timeout_s: float = 15.0) -> tuple[bool, str]:
        if not self.aktif:
            return (False, "nonaktif")

        resource_link = f"dbs/{self.database}/colls/{self.container}"
        url = f"{self.endpoint}/{resource_link}/docs"
        date_str = email.utils.formatdate(usegmt=True)

        doc = dict(payload)
        doc.setdefault("id", str(payload.get("msg_id") or f"iot5-{int(time.time() * 1000)}"))
        doc.setdefault("timestamp", payload.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        doc["subtopik"] = subtopik

        pk_vals = []
        for field in self.partition_key_fields:
            if field not in doc or doc[field] is None:
                doc[field] = self.partition_key_value
            pk_vals.append(doc[field])

        auth = buat_auth_cosmos("POST", "docs", resource_link, date_str, self.key)
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "x-ms-date": date_str,
                "x-ms-version": "2018-12-31",
                "authorization": auth,
                "x-ms-documentdb-partitionkey": json.dumps(pk_vals),
                "x-ms-documentdb-is-upsert": "True",
                "Content-Type": "application/json; charset=utf-8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return (200 <= resp.status < 300, f"HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:180]
            return (False, f"HTTP {exc.code}: {detail or exc.reason}")
        except Exception as exc:
            return (False, str(exc))


def urai_connection_string(conn_str: str) -> dict[str, str]:
    bagian: dict[str, str] = {}
    for item in conn_str.split(";"):
        item = item.strip()
        if "=" in item:
            k, v = item.split("=", 1)
            bagian[k.strip()] = v.strip()
    for wajib in ("HostName", "DeviceId", "SharedAccessKey"):
        if not bagian.get(wajib):
            raise ValueError(f"Connection string Azure IoT Hub tidak memiliki medan '{wajib}'.")
    return bagian


def buat_sas_token(host: str, device_id: str, shared_key_b64: str, ttl_detik: int = 3600) -> str:
    """Membangkitkan SharedAccessSignature untuk Azure IoT Hub REST API."""
    resource_uri = urllib.parse.quote(f"{host}/devices/{device_id}", safe="")
    expiry = int(time.time()) + ttl_detik
    to_sign = f"{resource_uri}\n{expiry}".encode("utf-8")
    key_bytes = base64.b64decode(shared_key_b64)
    sig = base64.b64encode(hmac.new(key_bytes, to_sign, hashlib.sha256).digest()).decode("utf-8")
    sig_enc = urllib.parse.quote(sig, safe="")
    return f"SharedAccessSignature sr={resource_uri}&sig={sig_enc}&se={expiry}"


class AzureIoTHubBridge:
    """Pengirim telemetri valid dari platform 5C ke Azure IoT Hub (opsional)."""

    def __init__(self, conn_str: str | None = None, api_version: str = "2021-04-12") -> None:
        muat_env_lokal()
        enabled_env = os.getenv("AZURE_IOTHUB_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")
        raw_conn = (conn_str if conn_str is not None else os.getenv("AZURE_IOTHUB_CONNECTION_STRING", "")).strip()
        self.api_version = os.getenv("AZURE_IOTHUB_API_VERSION", api_version).strip() or "2021-04-12"
        self.aktif = bool(raw_conn) and (conn_str is not None or enabled_env)
        self.host = ""
        self.device_id = ""
        self.shared_key = ""
        if self.aktif:
            parsed = urai_connection_string(raw_conn)
            self.host = parsed["HostName"]
            self.device_id = parsed["DeviceId"]
            self.shared_key = parsed["SharedAccessKey"]

    def kirim_event(self, subtopik: str, payload: dict[str, Any], timeout_s: float = 5.0) -> tuple[bool, str]:
        if not self.aktif:
            return (False, "nonaktif")
        url = f"https://{self.host}/devices/{urllib.parse.quote(self.device_id)}/messages/events?api-version={self.api_version}"
        sas = buat_sas_token(self.host, self.device_id, self.shared_key)
        body = json.dumps({"subtopik": subtopik, **payload}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": sas,
                "Content-Type": "application/json; charset=utf-8",
                "iothub-app-iot5-subtopik": subtopik,
                "iothub-app-iot5-device-id": str(payload.get("device_id", "")),
                "iothub-app-iot5-synthetic": str(bool(payload.get("synthetic", False))).lower(),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return (200 <= resp.status < 300, f"HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            return (False, f"HTTP {exc.code}: {exc.reason}")
        except Exception as exc:
            return (False, str(exc))


def main() -> int:
    parser = argparse.ArgumentParser(description="Uji koneksi bridge Azure (Cosmos DB / IoT Hub) Kelas 5C")
    parser.add_argument("--test", action="store_true", help="Kirim 1 dokumen/pesan uji sintetis ke Azure")
    args = parser.parse_args()

    muat_env_lokal()
    cosmos = AzureCosmosBridge()
    iothub = AzureIoTHubBridge()

    if not cosmos.aktif and not iothub.aktif:
        print("[AZURE] Bridge nonaktif. Isi COSMOS_ENABLED=true (+ endpoint/key/db/container) di berkas .env.")
        return 1

    sampel = {
        "schema_version": "1.0",
        "device_id": "g03-b01",
        "msg_id": f"azure-test-{int(time.time())}",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ts_sync": True,
        "uptime_ms": 1000,
        "fw_version": "0.1.0",
        "mode": "replay",
        "synthetic": True,
        "tugas": "regresi",
        "nilai": {"co_ppm": 12.3, "methane_ppm": 45.6, "ethylene_ppm": 3.4},
        "nilai_satuan": "ppm",
    }

    rc = 0
    if cosmos.aktif:
        print(f"[COSMOS] Target: {cosmos.endpoint} | DB: {cosmos.database}/{cosmos.container}")
        if args.test:
            ok, info = cosmos.kirim_dokumen("telemetry/inference", sampel)
            print(f"[COSMOS] Hasil kirim uji: ok={ok} ({info})")
            if not ok:
                rc = 1

    if iothub.aktif:
        print(f"[IOTHUB] Target: {iothub.host} | DeviceId: {iothub.device_id}")
        if args.test:
            ok, info = iothub.kirim_event("telemetry/inference", sampel)
            print(f"[IOTHUB] Hasil kirim uji: ok={ok} ({info})")
            if not ok:
                rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
