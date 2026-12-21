#!/usr/bin/env python3
"""Pelanggan pencatat broker uji Kelas 5C (Milestone M1 & M2).

Berlangganan `iot5/+/+/#` dan mencatat setiap pesan masuk ke stdout dan
berkas log agar Kelas 5A dapat memverifikasi publikasi MQTT & pesan LWT.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "platform" / "azure"))
from azure_bridge import muat_env_lokal


def main() -> int:
    muat_env_lokal()
    parser = argparse.ArgumentParser(description="Pelanggan pencatat broker uji 5C")
    parser.add_argument("--host", default=os.getenv("IOT5_MQTT_HOST", "broker.hivemq.com"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_MQTT_PORT", "1883")))
    parser.add_argument("--tls", action="store_true", default=os.getenv("IOT5_MQTT_TLS", "false").lower() in ("1", "true", "yes"))
    parser.add_argument("--topik", default="iot5/g03/+/#")
    parser.add_argument("--log", default="hasil/pencatat_broker.log")
    args = parser.parse_args()

    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except ImportError:
        print("Pustaka paho-mqtt belum terpasang (`pip install paho-mqtt`).", file=sys.stderr)
        return 1

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def on_connect(client, userdata, flags, reason_code, properties=None):
        print(f"[PENCATAT] Terhubung ke {args.host}:{args.port} (rc={reason_code}), langganan {args.topik}")
        client.subscribe(args.topik, qos=1)

    def on_message(client, userdata, msg):
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        teks = msg.payload.decode("utf-8", errors="replace")
        baris = f"{ts} | qos={msg.qos} | retain={int(msg.retain)} | {msg.topic} | {teks}"
        print(baris, flush=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(baris + "\n")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iot5-5c-k3-pencatat")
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
        print("\n[PENCATAT] Dihentikan oleh pengguna.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
