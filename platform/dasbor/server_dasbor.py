#!/usr/bin/env python3
"""Dasbor Pemantauan Platform Kelas 5C — Kelompok 3 (Bagian 11.4, butir D1-D6).

Mengadaptasi gaya visual E-Nose Coffee Dashboard (light UI dengan hero gradient
plum/magenta, kartu anggota tim ITS, tombol Muat Ulang & Unduh PDF) serta
menyajikan seluruh komponen wajib Kelas 5C:
- D1: Daftar perangkat dengan 3 keadaan (daring, luring shutdown, luring will/hilang kontak)
- D2: Versi firmware berjalan dari telemetri nyata (bukan catatan unggahan)
- D3: Deret waktu hasil inferensi terakhir P3/D3 (CO, CH4, C2H4) + penyaring rentang waktu
- D4: Kemajuan kampanye OTA per perangkat + deteksi perangkat mandek (> 300 detik)
- D5: Penghitung kesehatan penerimaan (diterima, ditolak, duplikat, laju penolakan)
- D6: Daftar alarm aktif dan riwayatnya (serta pratinjau surat mati)
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT_DIR / "platform" / "basisdata" / "iot5_5c.db"
sys.path.insert(0, str(ROOT_DIR / "platform" / "azure"))
sys.path.insert(0, str(ROOT_DIR / "platform" / "ota_server"))
sys.path.insert(0, str(ROOT_DIR / "laporan_otomatis" / "tools"))
from azure_bridge import AzureCosmosBridge, AzureIoTHubBridge, muat_env_lokal
from server_ota import daftar_firmware, jalankan_kampanye_mqtt
from statistik import hitung_statistik

HTML_DASBOR = """<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>IoT5 Gas-Edge Dashboard — Kelas 5C Kelompok 3</title>
  <style>
    :root {
      --bg: #f6f4f8;
      --surface: #ffffff;
      --surface-soft: #faf8fc;
      --border: #e6e0eb;
      --text: #1f1726;
      --muted: #6c6178;
      --accent: #a6144d;
      --accent-dark: #6b0c35;
      --accent-deep: #3d0620;
      --accent-soft: #fdf2f6;
      --ok-bg: #dcfce7;
      --ok-fg: #166534;
      --warn-bg: #fef3c7;
      --warn-fg: #92400e;
      --err-bg: #fee2e2;
      --err-fg: #991b1b;
      --off-bg: #f1f5f9;
      --off-fg: #475569;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px 28px 42px;
      font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    .container { max-width: 1220px; margin: 0 auto; }

    /* Header Bar (Referensi E-Nose Coffee Dashboard) */
    .topbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 18px;
    }
    .brand { display: flex; align-items: center; gap: 14px; }
    .brand-icon {
      width: 48px; height: 48px; border-radius: 14px;
      background: linear-gradient(135deg, #c81e5c, #880e4f);
      display: grid; place-items: center;
      box-shadow: 0 8px 18px rgba(166, 20, 77, 0.25);
      flex-shrink: 0;
    }
    .eyebrow {
      font-size: 11px; font-weight: 700; letter-spacing: 0.08em;
      color: var(--accent); text-transform: uppercase;
    }
    .brand h1 { margin: 2px 0 2px; font-size: 22px; font-weight: 800; letter-spacing: -0.02em; }
    .brand p { margin: 0; font-size: 13px; color: var(--muted); }
    .top-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .last-upd { text-align: right; font-size: 12px; color: var(--muted); margin-right: 4px; }
    .last-upd strong { display: block; color: var(--text); font-size: 13px; }
    .btn {
      display: inline-flex; align-items: center; gap: 7px;
      padding: 9px 15px; border-radius: 10px; font-size: 13px; font-weight: 600;
      cursor: pointer; border: 1px solid var(--border); background: var(--surface);
      color: var(--text); text-decoration: none; transition: all 0.15s ease;
    }
    .btn:hover { border-color: #cbbcd7; background: #fcfbfd; }
    .btn-primary {
      background: linear-gradient(135deg, #b81450, #8c0d3d);
      color: #ffffff; border: none;
      box-shadow: 0 6px 14px rgba(166, 20, 77, 0.25);
    }
    .btn-primary:hover { filter: brightness(1.06); }

    /* Hero Banner (Plum / Magenta Gradient) */
    .hero {
      position: relative; overflow: hidden;
      border-radius: 20px; padding: 28px 32px;
      background: radial-gradient(circle at 82% 35%, rgba(244, 114, 182, 0.24) 0%, transparent 45%),
                  linear-gradient(135deg, #3c0720 0%, #6d0e39 52%, #9d174d 100%);
      color: #ffffff;
      display: grid; grid-template-columns: 1.55fr 0.85fr; gap: 24px; align-items: center;
      margin-bottom: 18px;
      box-shadow: 0 14px 32px rgba(61, 6, 32, 0.18);
    }
    .hero::before, .hero::after {
      content: ""; position: absolute; border-radius: 999px;
      border: 1px solid rgba(255,255,255,0.09); pointer-events: none;
    }
    .hero::before { width: 340px; height: 340px; right: 60px; top: -70px; }
    .hero::after { width: 520px; height: 520px; right: -40px; top: -140px; }
    .hero-pill {
      display: inline-flex; align-items: center; gap: 7px;
      font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
      color: #fbcfe8; margin-bottom: 10px;
    }
    .dot-pulse { width: 8px; height: 8px; border-radius: 50%; background: #f472b6; display: inline-block; }
    .hero h2 { margin: 0 0 10px; font-size: 32px; line-height: 1.12; font-weight: 800; letter-spacing: -0.025em; }
    .hero p { margin: 0 0 20px; font-size: 13.5px; color: rgba(255,255,255,0.85); max-width: 560px; }
    .hero-stats { display: flex; gap: 28px; flex-wrap: wrap; }
    .hero-stat-lbl { font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: rgba(255,255,255,0.68); }
    .hero-stat-val { font-size: 18px; font-weight: 700; color: #ffffff; margin-top: 2px; }
    .hero-art { display: flex; justify-content: center; align-items: center; position: relative; z-index: 1; }

    /* Team / Institution Card */
    .card {
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 16px; padding: 18px 20px; margin-bottom: 18px;
      box-shadow: 0 2px 10px rgba(31, 23, 38, 0.03);
    }
    .inst-head { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
    .its-badge {
      width: 34px; height: 34px; border-radius: 10px;
      background: var(--accent-soft); border: 1px solid #f5c2d7;
      color: var(--accent); font-weight: 800; font-size: 12px;
      display: grid; place-items: center;
    }
    .inst-head h3 { margin: 0; font-size: 14px; font-weight: 700; }
    .inst-head span { font-size: 12px; color: var(--muted); }
    .team-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(245px, 1fr)); gap: 12px; }
    .member-card {
      display: flex; align-items: center; gap: 12px;
      padding: 10px 12px; border-radius: 12px;
      background: var(--surface-soft); border: 1px solid var(--border);
    }
    .avatar {
      width: 38px; height: 38px; border-radius: 10px;
      background: linear-gradient(135deg, #fce7f3, #f3e8ff);
      color: var(--accent-dark); font-weight: 800; font-size: 13px;
      display: grid; place-items: center; flex-shrink: 0;
    }
    .member-name { font-size: 13px; font-weight: 700; color: var(--text); }
    .member-meta { font-size: 11.5px; color: var(--muted); }

    /* Toolbar & Notice */
    .notice-bar {
      display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
      background: var(--accent-soft); border: 1px solid #f5c2d7; color: var(--accent-dark);
      padding: 10px 16px; border-radius: 12px; font-size: 12.5px; margin-bottom: 18px;
    }
    .filter-row { display: flex; align-items: center; gap: 8px; }
    select, input {
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 10px; border-radius: 8px; font-size: 13px;
    }

    /* KPI Grid D5 */
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-bottom: 18px; }
    .kpi-card {
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 14px; padding: 16px 18px;
    }
    .kpi-title { font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 6px; }
    .kpi-value { font-size: 28px; font-weight: 800; letter-spacing: -0.02em; }
    .kpi-sub { font-size: 11.5px; color: var(--muted); margin-top: 4px; }

    /* Section Headings & Tables */
    .section-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
    .section-head h3 { margin: 0; font-size: 15px; font-weight: 700; color: var(--text); }
    .section-tag {
      font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 999px;
      background: var(--accent-soft); color: var(--accent);
    }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { padding: 9px 10px; border-bottom: 1px solid #efeaf3; text-align: left; }
    th { font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); background: #fbf9fd; }
    tr:last-child td { border-bottom: none; }
    .badge {
      display: inline-flex; align-items: center; gap: 5px;
      padding: 3px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700;
    }
    .b-online { background: var(--ok-bg); color: var(--ok-fg); }
    .b-shutdown { background: var(--off-bg); color: var(--off-fg); }
    .b-will { background: var(--err-bg); color: var(--err-fg); }
    .b-mandek { background: var(--warn-bg); color: var(--warn-fg); }
    .b-synth { background: #ede9fe; color: #5b21b6; }
    .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
    .chart-box {
      width: 100%; background: var(--surface-soft); border: 1px solid var(--border);
      border-radius: 12px; padding: 12px; margin-bottom: 12px;
    }
    @media (max-width: 860px) {
      .hero { grid-template-columns: 1fr; }
      .two-col { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
<div class="container">
  <!-- Top Bar -->
  <header class="topbar">
    <div class="brand">
      <div class="brand-icon" aria-hidden="true">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
          <path d="M5 14c2-4 5-4 7 0s5 4 7 0" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>
          <path d="M5 9c2-4 5-4 7 0s5 4 7 0" stroke="#fbcfe8" stroke-width="2" stroke-linecap="round"/>
          <circle cx="12" cy="18" r="2" fill="#fff"/>
        </svg>
      </div>
      <div>
        <div class="eyebrow">Internet of Things &middot; Gas-Edge Lab (Kelas 5C &middot; Kelompok 3)</div>
        <h1>IoT5 Gas-Edge P3/D3 Dashboard</h1>
        <p>Pemantauan telemetri inferensi campuran gas dinamis, status perangkat, &amp; OTA secara langsung via MQTT.</p>
      </div>
    </div>
    <div class="top-actions">
      <div class="last-upd">
        <span>Pembaruan terakhir</span>
        <strong id="last-upd-time">--:--:--</strong>
      </div>
      <button class="btn" onclick="muat()">&#8635; Muat ulang</button>
      <a class="btn btn-primary" href="/api/laporan-pdf" target="_blank">&#8681; Unduh PDF</a>
    </div>
  </header>

  <!-- Hero Banner -->
  <section class="hero">
    <div>
      <div class="hero-pill"><span class="dot-pulse"></span> IOT5-5C &middot; LIVE MONITORING &middot; TENANT G03 (D3)</div>
      <h2>Campuran gas dinamis, terbaca dalam data.</h2>
      <p>Pantau prediksi konsentrasi CO, CH<sub>4</sub>, dan C<sub>2</sub>H<sub>4</sub> secara waktu nyata. Setiap telemetri yang lolos validasi skema JSON v1.0 masuk otomatis ke basis data platform.</p>
      <div class="hero-stats">
        <div>
          <div class="hero-stat-lbl">Kondisi Perangkat</div>
          <div class="hero-stat-val" id="hero-kondisi">Menunggu data</div>
        </div>
        <div>
          <div class="hero-stat-lbl">Total Sampel Bersih</div>
          <div class="hero-stat-val" id="hero-sampel">0</div>
        </div>
        <div>
          <div class="hero-stat-lbl">Kampanye OTA</div>
          <div class="hero-stat-val" id="hero-ota">0 tercatat</div>
        </div>
      </div>
    </div>
    <div class="hero-art" aria-hidden="true">
      <svg width="190" height="150" viewBox="0 0 190 150" fill="none">
        <ellipse cx="95" cy="128" rx="64" ry="12" fill="rgba(255,255,255,0.20)"/>
        <rect x="52" y="54" width="86" height="62" rx="18" fill="url(#chipGrad)" stroke="rgba(255,255,255,0.65)" stroke-width="2"/>
        <circle cx="95" cy="85" r="18" fill="rgba(255,255,255,0.24)" stroke="#fff" stroke-width="2"/>
        <path d="M84 85h22M95 74v22" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>
        <path d="M72 42c-4-9 5-15 1-24M95 39c-4-9 5-15 1-24M118 42c-4-9 5-15 1-24" stroke="rgba(255,255,255,0.75)" stroke-width="2.4" stroke-linecap="round"/>
        <defs>
          <linearGradient id="chipGrad" x1="52" y1="54" x2="138" y2="116" gradientUnits="userSpaceOnUse">
            <stop stop-color="#ffffff" stop-opacity="0.92"/>
            <stop offset="1" stop-color="#fbcfe8" stop-opacity="0.72"/>
          </linearGradient>
        </defs>
      </svg>
    </div>
  </section>

  <!-- Tim Pengembang (ITS) -->
  <section class="card">
    <div class="inst-head">
      <div class="its-badge">ITS</div>
      <div>
        <h3>Institut Teknologi Sepuluh Nopember</h3>
        <span>Tim pengembang &middot; Kelompok 3 Kelas 5C (Platform) &amp; Mitra Kelas 5A (Edge P3/D3)</span>
      </div>
    </div>
    <div class="team-grid">
      <div class="member-card">
        <div class="avatar">NA</div>
        <div>
          <div class="member-name">Nailah Amanatuz Zahrah</div>
          <div class="member-meta">&bull; NRP 2042241125 &middot; Kelas 5C</div>
        </div>
      </div>
      <div class="member-card">
        <div class="avatar">LA</div>
        <div>
          <div class="member-name">Luthfiana Alzenayu Gyonina</div>
          <div class="member-meta">&bull; NRP 2042241117 &middot; Kelas 5C</div>
        </div>
      </div>
      <div class="member-card">
        <div class="avatar">AE</div>
        <div>
          <div class="member-name">Angelena Excel Nansiana</div>
          <div class="member-meta">&bull; NRP 2042241108 &middot; Mitra Kelas 5A (D3)</div>
        </div>
      </div>
      <div class="member-card">
        <div class="avatar">EL</div>
        <div>
          <div class="member-name">Erlysa Laylatul Khotimah</div>
          <div class="member-meta">&bull; NRP 2042241057 &middot; Mitra Kelas 5A (D3)</div>
        </div>
      </div>
    </div>
  </section>

  <!-- Catatan Operasional & Penyaring Waktu -->
  <div class="notice-bar">
    <span><strong>Catatan Integritas (Bagian 11.4):</strong> Dasbor adalah alat pemantauan operasional; seluruh angka laporan resmi berasal dari kueri basis data yang tercatat (<code>laporan_otomatis/</code>).</span>
    <div class="filter-row">
      <label for="rentang"><strong>Rentang D3:</strong></label>
      <select id="rentang" onchange="muat()">
        <option value="15">15 menit terakhir</option>
        <option value="60">60 menit terakhir</option>
        <option value="1440">24 jam terakhir</option>
        <option value="0" selected>Semua waktu</option>
      </select>
    </div>
  </div>

  <!-- Pengaturan Broker MQTT & Status Azure Bridge -->
  <section class="card">
    <div class="section-head">
      <h3>Pengaturan Broker MQTT &amp; Bridge Azure IoT Hub</h3>
      <span class="section-tag" id="badge-azure">Azure: Memeriksa...</span>
    </div>
    <div style="display:flex; gap:10px; flex-wrap:wrap; align-items:center;">
      <label>Preset:</label>
      <select id="preset-broker" onchange="terapkanPreset()">
        <option value="50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud|8883">HiveMQ Cloud TLS (Cluster Luthfiana) &mdash; :8883</option>
        <option value="broker.hivemq.com|1883">Broker publik uji &mdash; broker.hivemq.com:1883</option>
        <option value="127.0.0.1|1883">Broker lokal Mosquitto &mdash; 127.0.0.1:1883</option>
      </select>
      <label>Host:</label><input id="mqtt-host" type="text" value="50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud" style="min-width:260px;">
      <label>Port:</label><input id="mqtt-port" type="number" value="8883" style="width:90px;">
      <button class="btn btn-primary" onclick="simpanBroker()">Simpan Pengaturan</button>
      <button class="btn" onclick="tesMqtt()">Tes Koneksi MQTT</button>
      <span id="status-broker" style="font-size:12px; color:var(--muted);"></span>
    </div>
  </section>

  <!-- D5: Penghitung Kesehatan Penerimaan -->
  <div class="kpi-grid" id="ringkasan-penerimaan"></div>

  <!-- D1 & D2 + D4 -->
  <div class="two-col">
    <section class="card">
      <div class="section-head">
        <h3>D1 &amp; D2 &mdash; Perangkat &amp; Versi Firmware (Telemetri)</h3>
        <span class="section-tag">3 Status</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-perangkat">
          <thead><tr>
            <th>Device ID</th><th>Keadaan</th><th>Alasan</th><th>FW Telemetri</th><th>Slot</th><th>Terakhir Dilihat</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="section-head">
        <h3>D4 &mdash; Kemajuan OTA &amp; Deteksi Mandek</h3>
        <span class="section-tag">Batas 300s</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-ota">
          <thead><tr>
            <th>Device ID</th><th>Campaign</th><th>Keadaan</th><th>Potongan</th><th>Lama (dtk)</th><th>Status</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>
  </div>

  <!-- Kontrol Server OTA (Upload Firmware & Kirim Kampanye via MQTT) -->
  <section class="card">
    <div class="section-head">
      <h3>Server OTA &amp; Distribusi Firmware (Kelas 5C &rarr; 5A)</h3>
      <span class="section-tag">ota/offer &amp; ota/chunk</span>
    </div>
    <div class="two-col">
      <div style="background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:14px;">
        <div style="font-weight:700;font-size:13.5px;margin-bottom:10px;">1. Daftarkan Biner Firmware (<code>.bin</code>)</div>
        <div style="display:grid;gap:8px;font-size:12.5px;">
          <input id="ota-file" type="file" accept=".bin">
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <input id="ota-versi" type="text" placeholder="Versi (mis. 0.2.0)" style="flex:1;min-width:110px;">
            <input id="ota-kode" type="number" placeholder="Kode (mis. 2)" style="width:110px;">
          </div>
          <input id="ota-catatan" type="text" placeholder="Catatan rilis (opsional)">
          <button class="btn btn-primary" onclick="daftarFirmwareUi()">Unggah &amp; Daftarkan Firmware</button>
          <span id="status-ota-daftar" style="font-size:12px;color:var(--muted);"></span>
        </div>
      </div>
      <div style="background:var(--surface-soft);border:1px solid var(--border);border-radius:12px;padding:14px;">
        <div style="font-weight:700;font-size:13.5px;margin-bottom:10px;">2. Jalankan Kampanye OTA via MQTT</div>
        <div style="display:grid;gap:8px;font-size:12.5px;">
          <select id="ota-pilih-fw"></select>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <input id="ota-device" type="text" value="g03-b01" placeholder="Device ID" style="flex:1;min-width:110px;">
            <input id="ota-campaign" type="text" placeholder="Campaign ID" style="flex:1;min-width:140px;">
            <input id="ota-laju" type="number" value="20" min="1" max="50" style="width:90px;" title="Potongan/detik">
          </div>
          <button class="btn btn-primary" onclick="kirimKampanyeOta()">Kirim Kampanye OTA</button>
          <span id="status-ota-kampanye" style="font-size:12px;color:var(--muted);"></span>
        </div>
      </div>
    </div>
    <div class="table-wrap" style="margin-top:12px;">
      <table id="tbl-ota-registri">
        <thead><tr>
          <th>Versi</th><th>Kode</th><th>Ukuran (Byte)</th><th>Potongan</th><th>SHA-256 (Awalan)</th><th>Dibuat (WIB)</th>
        </tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </section>

  <!-- Laporan Board Kelas 5A (Kesehatan & Pembacaan Sensor Mentah) -->
  <div class="two-col">
    <section class="card">
      <div class="section-head">
        <h3>Laporan Kesehatan Board Kelas 5A (<code>telemetry/health</code>)</h3>
        <span class="section-tag">ESP32-S3</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-health">
          <thead><tr>
            <th>Waktu (WIB)</th><th>Device</th><th>Heap Bebas</th><th>RSSI</th><th>Reconnect / Gagal</th><th>Reset / Slot</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="section-head">
        <h3>Pembacaan Sensor Mentah Kelas 5A (<code>telemetry/raw</code>)</h3>
        <span class="section-tag">ADC &amp; k&Omega;</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-raw">
          <thead><tr>
            <th>Waktu (WIB)</th><th>Device</th><th>Mode</th><th>Nilai ADC</th><th>Resistansi (k&Omega;)</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>
  </div>

  <!-- D3: Deret Waktu Inferensi -->
  <section class="card">
    <div class="section-head">
      <h3>D3 &mdash; Deret Waktu Hasil Inferensi P3/D3 (CO, CH<sub>4</sub>, C<sub>2</sub>H<sub>4</sub>)</h3>
      <span class="section-tag" id="badge-sampel-d3">0 titik</span>
    </div>
    <div class="chart-box" id="chart-d3"></div>
    <div class="table-wrap">
      <table id="tbl-inf">
        <thead><tr>
          <th>Waktu Efektif</th><th>Device ID</th><th>Mode</th><th>Synthetic</th><th>Di Luar Rentang</th><th>CO (ppm)</th><th>CH<sub>4</sub> (ppm)</th><th>C<sub>2</sub>H<sub>4</sub> (ppm)</th><th>Latensi (us)</th>
        </tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </section>

  <!-- D6: Alarm & Surat Mati -->
  <div class="two-col">
    <section class="card">
      <div class="section-head">
        <h3>D6 &mdash; Daftar Alarm Aktif &amp; Riwayat</h3>
        <span class="section-tag">Sanitasi aktif</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-alarm">
          <thead><tr>
            <th>Waktu</th><th>Device</th><th>Jenis</th><th>Tingkat</th><th>Nilai / Ambang</th><th>Pesan</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <div class="section-head">
        <h3>Inspeksi Surat Mati Terbaru (V1&ndash;V6)</h3>
        <span class="section-tag">Tanpa buang diam-diam</span>
      </div>
      <div class="table-wrap">
        <table id="tbl-deadletter">
          <thead><tr>
            <th>Waktu</th><th>Topik</th><th>Alasan Penolakan</th>
          </tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </section>
  </div>
</div>

<script>
function terapkanPreset() {
  const [h, p] = document.getElementById("preset-broker").value.split("|");
  document.getElementById("mqtt-host").value = h;
  document.getElementById("mqtt-port").value = Number(p || 1883);
}
async function simpanBroker() {
  const host = document.getElementById("mqtt-host").value.trim();
  const port = Number(document.getElementById("mqtt-port").value || 1883);
  const res = await fetch("/api/mqtt-settings", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({host, port})
  });
  const d = await res.json();
  document.getElementById("status-broker").textContent = "Tersimpan: " + d.host + ":" + d.port;
}
async function tesMqtt() {
  const st = document.getElementById("status-broker");
  st.textContent = "Menguji koneksi ke broker...";
  const res = await fetch("/api/mqtt-test", {method: "POST"});
  const d = await res.json();
  st.textContent = d.ok ? "Terhubung ke " + d.host + ":" + d.port + " (TLS=" + d.tls + ")" : "Gagal: " + d.pesan;
  st.style.color = d.ok ? "#166534" : "#991b1b";
}
async function daftarFirmwareUi() {
  const f = document.getElementById("ota-file").files[0];
  const versi = document.getElementById("ota-versi").value.trim();
  const kode = Number(document.getElementById("ota-kode").value || 0);
  const catatan = document.getElementById("ota-catatan").value.trim();
  const st = document.getElementById("status-ota-daftar");
  if (!f || !versi || kode <= 0) {
    st.textContent = "Pilih file .bin, isi versi, dan kode >= 1.";
    return;
  }
  st.textContent = "Mengunggah & menghitung SHA-256...";
  const b64 = await new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] || "");
    r.onerror = reject;
    r.readAsDataURL(f);
  });
  const res = await fetch("/api/ota/daftar", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({nama_file: f.name, fw_version: versi, fw_version_code: kode, catatan, data_b64: b64})
  });
  const d = await res.json();
  st.textContent = d.ok ? `Terdaftar: v${d.info.fw_version} (kode ${d.info.fw_version_code}, ${d.info.chunk_count} potongan)` : `Gagal: ${d.pesan}`;
  muat();
}
async function kirimKampanyeOta() {
  const kode = Number(document.getElementById("ota-pilih-fw").value || 0);
  const device = document.getElementById("ota-device").value.trim();
  const campaign = document.getElementById("ota-campaign").value.trim() || ("ota-" + Date.now());
  const laju = Number(document.getElementById("ota-laju").value || 20);
  const st = document.getElementById("status-ota-kampanye");
  if (!kode || !device) {
    st.textContent = "Pilih firmware & isi Device ID.";
    return;
  }
  st.textContent = "Mengirim manifes & potongan OTA ke MQTT...";
  const res = await fetch("/api/ota/kampanye", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({device_id: device, campaign_id: campaign, fw_version_code: kode, laju})
  });
  const d = await res.json();
  st.textContent = d.ok ? d.pesan : ("Gagal: " + d.pesan);
  muat();
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function fmtWib(iso) {
  if (!iso) return "-";
  let norm = String(iso).trim();
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(norm) && !norm.endsWith("Z") && !/[+-]\d{2}:\d{2}$/.test(norm)) {
    norm += "Z";
  }
  const d = new Date(norm);
  if (isNaN(d.getTime())) return esc(iso);
  return d.toLocaleString("id-ID", {
    timeZone: "Asia/Jakarta",
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  }) + " WIB";
}
function badgeStatus(st, al) {
  if (st === "online") return '<span class="badge b-online">&bull; Daring</span>';
  if (al === "will") return '<span class="badge b-will">&bull; Luring (Hilang Kontak / Will)</span>';
  return '<span class="badge b-shutdown">&bull; Luring (Shutdown)</span>';
}
function renderChartD3(rows) {
  const box = document.getElementById("chart-d3");
  const bersih = rows.filter(r => !r.synthetic && !r.di_luar_rentang).slice().reverse();
  if (bersih.length < 2) {
    box.innerHTML = '<div style="font-size:12px;color:#6c6178;text-align:center;padding:12px;">Belum cukup titik bersih untuk grafik tren cepat.</div>';
    return;
  }
  const w = 900, h = 150, pad = 24;
  const coVals = bersih.map(r => Number(r.co_ppm ?? 0));
  const chVals = bersih.map(r => Number(r.methane_ppm ?? 0));
  const etVals = bersih.map(r => Number(r.ethylene_ppm ?? 0));
  const maxY = Math.max(10, ...coVals, ...chVals, ...etVals);
  const pts = (arr) => arr.map((v, i) => {
    const x = pad + (i / Math.max(arr.length - 1, 1)) * (w - 2 * pad);
    const y = (h - pad) - (v / maxY) * (h - 2 * pad);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;font-size:11.5px;color:#6c6178;margin-bottom:4px;">
      <span>Tren Cepat Sampel Bersih (ppm) &mdash; maks skala ${maxY.toFixed(1)} ppm</span>
      <span><b style="color:#a6144d">&#9644; CO</b> &nbsp; <b style="color:#2563eb">&#9644; CH4</b> &nbsp; <b style="color:#059669">&#9644; C2H4</b></span>
    </div>
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:140px;display:block;">
      <line x1="${pad}" y1="${h-pad}" x2="${w-pad}" y2="${h-pad}" stroke="#dfd7e6" stroke-width="1"/>
      <polyline fill="none" stroke="#a6144d" stroke-width="2.4" points="${pts(coVals)}"/>
      <polyline fill="none" stroke="#2563eb" stroke-width="2" stroke-dasharray="5,3" points="${pts(chVals)}"/>
      <polyline fill="none" stroke="#059669" stroke-width="2" points="${pts(etVals)}"/>
    </svg>`;
}
async function muat() {
  const menit = document.getElementById("rentang").value;
  let res, resCfg;
  try {
    [res, resCfg] = await Promise.all([
      fetch("/api/ringkasan?menit=" + encodeURIComponent(menit), {cache: "no-store"}),
      fetch("/api/mqtt-settings", {cache: "no-store"})
    ]);
    if (!res.ok) throw new Error("HTTP " + res.status);
  } catch (err) {
    document.getElementById("badge-sampel-d3").textContent = "Koneksi terputus (" + err.message + ")";
    return;
  }
  const d = await res.json();
  const cfg = await resCfg.json();
  document.getElementById("mqtt-host").value = cfg.host || "broker.hivemq.com";
  document.getElementById("mqtt-port").value = cfg.port || 1883;
  const az = d.azure || {};
  const badgeAz = document.getElementById("badge-azure");
  if (az.cosmos_aktif) {
    badgeAz.textContent = `Azure Cosmos DB: Aktif (${az.cosmos_db}/${az.cosmos_container})`;
    badgeAz.style.background = "#dcfce7";
    badgeAz.style.color = "#166534";
  } else if (az.aktif) {
    badgeAz.textContent = `Azure IoT Hub: Aktif (${az.host})`;
    badgeAz.style.background = "#dcfce7";
    badgeAz.style.color = "#166534";
  } else {
    badgeAz.textContent = "Azure Bridge: Nonaktif (.env)";
    badgeAz.style.background = "#f1f5f9";
    badgeAz.style.color = "#475569";
  }

  const now = new Date();
  document.getElementById("last-upd-time").textContent = now.toLocaleTimeString("id-ID", {
    timeZone: "Asia/Jakarta", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  }) + " WIB";

  const p = d.penerimaan;
  const jmlOnline = d.perangkat.filter(x => x.status_online === "online").length;
  const jmlDev = d.perangkat.length;
  const sampelBersih = d.inferensi.filter(x => !x.synthetic && !x.di_luar_rentang).length;
  document.getElementById("hero-kondisi").textContent = jmlDev > 0 ? `${jmlOnline} Daring / ${jmlDev} Perangkat` : "Belum ada perangkat";
  document.getElementById("hero-sampel").textContent = String(d.total_sampel_bersih ?? sampelBersih);
  document.getElementById("hero-ota").textContent = `${d.ota.length} status aktif`;
  document.getElementById("badge-sampel-d3").textContent = `${d.inferensi.length} titik tampil`;

  document.getElementById("ringkasan-penerimaan").innerHTML = `
    <div class="kpi-card"><div class="kpi-title">D5 &mdash; Pesan Diterima Sah</div><div class="kpi-value" style="color:#166534">${esc(p.diterima)}</div><div class="kpi-sub">Lolos skema JSON v1.0</div></div>
    <div class="kpi-card"><div class="kpi-title">D5 &mdash; Ditolak (Surat Mati)</div><div class="kpi-value" style="color:#991b1b">${esc(p.ditolak)}</div><div class="kpi-sub">Tersimpan utuh di surat_mati</div></div>
    <div class="kpi-card"><div class="kpi-title">D5 &mdash; Duplikat QoS 1 Dibuang</div><div class="kpi-value" style="color:#92400e">${esc(p.duplikat)}</div><div class="kpi-sub">Dicegah UNIQUE(device_id, msg_id)</div></div>
    <div class="kpi-card"><div class="kpi-title">D5 &mdash; Laju Penolakan</div><div class="kpi-value" style="color:var(--accent)">${esc(p.laju_penolakan_persen)}%</div><div class="kpi-sub">Proporsi dari total pesan masuk</div></div>
  `;

  document.querySelector("#tbl-perangkat tbody").innerHTML = d.perangkat.length ? d.perangkat.map(r => `
    <tr>
      <td><strong>${esc(r.device_id)}</strong></td>
      <td>${badgeStatus(r.status_online, r.alasan_online)}</td>
      <td>${esc(r.alasan_online)}</td>
      <td><code>${esc(r.fw_version_telemetri || "-")}</code></td>
      <td>${esc(r.slot_aktif || "-")}</td>
      <td>${fmtWib(r.terakhir_dilihat)}</td>
    </tr>
  `).join("") : '<tr><td colspan="6" style="color:#6c6178;text-align:center;">Belum ada perangkat terdaftar.</td></tr>';

  document.querySelector("#tbl-ota tbody").innerHTML = d.ota.length ? d.ota.map(r => `
    <tr>
      <td><strong>${esc(r.device_id)}</strong></td>
      <td>${esc(r.campaign_id)}</td>
      <td><code>${esc(r.state)}</code></td>
      <td>${esc(r.chunk_diterima ?? "-")} / ${esc(r.chunk_total ?? "-")}</td>
      <td>${esc(r.lama_detik)}</td>
      <td>${r.mandek ? '<span class="badge b-mandek">MANDEK</span>' : '<span class="badge b-online">Normal</span>'}</td>
    </tr>
  `).join("") : '<tr><td colspan="6" style="color:#6c6178;text-align:center;">Belum ada status kampanye OTA.</td></tr>';

  renderChartD3(d.inferensi);
  document.querySelector("#tbl-inf tbody").innerHTML = d.inferensi.length ? d.inferensi.map(r => `
    <tr>
      <td>${fmtWib(r.ts_efektif)}</td>
      <td><strong>${esc(r.device_id)}</strong></td>
      <td>${esc(r.mode)}</td>
      <td>${r.synthetic ? '<span class="badge b-synth">true</span>' : 'false'}</td>
      <td>${r.di_luar_rentang ? '<span class="badge b-will">ya</span>' : 'tidak'}</td>
      <td>${esc(r.co_ppm)}</td>
      <td>${esc(r.methane_ppm)}</td>
      <td>${esc(r.ethylene_ppm)}</td>
      <td>${esc(r.latensi_inferensi_us)}</td>
    </tr>
  `).join("") : '<tr><td colspan="9" style="color:#6c6178;text-align:center;">Belum ada data inferensi pada rentang waktu ini.</td></tr>';

  document.querySelector("#tbl-alarm tbody").innerHTML = d.alarm.length ? d.alarm.map(r => `
    <tr>
      <td>${fmtWib(r.ts_efektif)}</td>
      <td>${esc(r.device_id)}</td>
      <td>${esc(r.jenis)}</td>
      <td>${esc(r.tingkat)}</td>
      <td>${esc(r.nilai_pemicu)} / ${esc(r.ambang)}</td>
      <td>${esc(r.pesan_bersih)}</td>
    </tr>
  `).join("") : '<tr><td colspan="6" style="color:#6c6178;text-align:center;">Belum ada alarm tercatat.</td></tr>';

  document.querySelector("#tbl-deadletter tbody").innerHTML = (d.surat_mati || []).length ? d.surat_mati.map(r => `
    <tr>
      <td>${fmtWib(r.ts_terima)}</td>
      <td><code>${esc(r.topik_asal)}</code></td>
      <td><span class="badge b-will">${esc(r.alasan_penolakan)}</span></td>
    </tr>
  `).join("") : '<tr><td colspan="3" style="color:#6c6178;text-align:center;">Belum ada penolakan skema.</td></tr>';

  const regList = d.ota_registri || [];
  const selFw = document.getElementById("ota-pilih-fw");
  const prevVal = selFw.value;
  selFw.innerHTML = regList.length ? regList.map(r => `<option value="${esc(r.fw_version_code)}">v${esc(r.fw_version)} (kode ${esc(r.fw_version_code)}, ${esc(r.chunk_count)} chunk)</option>`).join("") : '<option value="">Belum ada firmware terdaftar</option>';
  if (prevVal && regList.some(r => String(r.fw_version_code) === prevVal)) selFw.value = prevVal;
  if (!document.getElementById("ota-campaign").value) {
    document.getElementById("ota-campaign").value = "ota-" + new Date().toISOString().slice(0, 10).replace(/-/g, "") + "-01";
  }

  document.querySelector("#tbl-ota-registri tbody").innerHTML = regList.length ? regList.map(r => `
    <tr>
      <td><strong>v${esc(r.fw_version)}</strong></td>
      <td>${esc(r.fw_version_code)}</td>
      <td>${esc(r.fw_size_byte)}</td>
      <td>${esc(r.chunk_count)}</td>
      <td><code>${esc(String(r.fw_sha256).slice(0, 16))}...</code></td>
      <td>${fmtWib(r.dibuat_pada)}</td>
    </tr>
  `).join("") : '<tr><td colspan="6" style="color:#6c6178;text-align:center;">Belum ada firmware di registri.</td></tr>';

  const healthList = d.board_health || [];
  document.querySelector("#tbl-health tbody").innerHTML = healthList.length ? healthList.map(r => `
    <tr>
      <td>${fmtWib(r.ts_efektif)}</td>
      <td><strong>${esc(r.device_id)}</strong></td>
      <td>${esc(r.heap_bebas_byte)} B</td>
      <td>${esc(r.rssi_dbm)} dBm</td>
      <td>${esc(r.reconnect_count)} / ${esc(r.publish_gagal_count)}</td>
      <td>${esc(r.reset_reason)} (${esc(r.slot_aktif)})</td>
    </tr>
  `).join("") : '<tr><td colspan="6" style="color:#6c6178;text-align:center;">Belum ada laporan kesehatan board (telemetry/health).</td></tr>';

  const rawList = d.board_raw || [];
  document.querySelector("#tbl-raw tbody").innerHTML = rawList.length ? rawList.map(r => `
    <tr>
      <td>${fmtWib(r.ts_efektif)}</td>
      <td><strong>${esc(r.device_id)}</strong></td>
      <td>${esc(r.mode)}</td>
      <td><code>${esc(r.nilai_adc_json)}</code></td>
      <td><code>${esc(r.resistansi_kohm_json)}</code></td>
    </tr>
  `).join("") : '<tr><td colspan="5" style="color:#6c6178;text-align:center;">Belum ada pembacaan mentah (telemetry/raw).</td></tr>';
}
function tickJam() {
  const now = new Date();
  document.getElementById("last-upd-time").textContent = now.toLocaleTimeString("id-ID", {
    timeZone: "Asia/Jakarta", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
  }) + " WIB";
}
muat();
tickJam();
setInterval(tickJam, 1000);
setInterval(muat, 3000);
</script>
</body>
</html>
"""


def _buat_pdf_sederhana(st: dict[str, Any]) -> bytes:
    """Pembangkit PDF A4 terstruktur (fallback bila pdflatex belum terpasang)."""
    def esc(s: object) -> str:
        return str(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    m = st["metadata"]
    p = st["penerimaan"]
    k = st["ketersediaan"]
    inf = st["inferensi_p3"]
    lat = st["latensi"]
    ota = st["ota"]
    uji = st["pembandingan_antarperangkat"]

    cmds: list[str] = []
    # Header bar (plum #7C1444 -> RGB 0.486, 0.078, 0.267)
    cmds.append("0.486 0.078 0.267 rg 45 752 505 56 re f")
    cmds.append("1 1 1 rg BT /F2 14 Tf 58 784 Td (LAPORAN STATISTIK PLATFORM IoT5 - KELAS 5C KELOMPOK 3) Tj ET")
    cmds.append("0.98 0.85 0.91 rg BT /F1 9.5 Tf 58 766 Td (Tenant: g03 | Tugas P3/D3: Gas Sensor Array Under Dynamic Gas Mixtures) Tj ET")
    cmds.append("0 0 0 rg")

    y = 732
    def garis(y_pos: int) -> None:
        cmds.append(f"0.82 0.82 0.85 RG 0.7 w 45 {y_pos} m 550 {y_pos} l S 0 0 0 RG")

    def judul_bagian(teks: str) -> None:
        nonlocal y
        y -= 10
        cmds.append(f"0.486 0.078 0.267 rg BT /F2 11 Tf 45 {y} Td ({esc(teks)}) Tj ET 0 0 0 rg")
        y -= 5
        garis(y)
        y -= 14

    def baris_kv(kunci: str, nilai: str) -> None:
        nonlocal y
        cmds.append(f"BT /F2 9.5 Tf 52 {y} Td ({esc(kunci)}) Tj /F1 9.5 Tf 205 {y} Td ({esc(nilai)}) Tj ET")
        y -= 14

    def baris_teks(teks: str) -> None:
        nonlocal y
        cmds.append(f"BT /F1 9.5 Tf 52 {y} Td ({esc(teks)}) Tj ET")
        y -= 14

    # Metadata
    baris_kv("Waktu Bangkit (UTC)", str(m["waktu_bangkit"]))
    baris_kv("Periode Evaluasi", f"{m['periode_awal']}  s.d.  {m['periode_akhir']}")
    baris_kv("Perangkat & Sampel", f"{m['jumlah_perangkat']} perangkat aktif | {m['baris_dipakai']} bersih | {m['baris_dikecualikan']} dikecualikan (synthetic/OOR)")

    judul_bagian("1. Kesehatan Penerimaan Platform (MQTT Ingestion)")
    baris_kv("Diterima Sah", f"{p['diterima']} pesan")
    baris_kv("Ditolak (Surat Mati)", f"{p['ditolak']} pesan  (proporsi {p['proporsi_penolakan']} / {p['laju_penolakan_persen']}%)")
    baris_kv("Duplikat QoS 1 Dibuang", f"{p['duplikat']} pesan  (deduplikasi UNIQUE(device_id, msg_id))")

    judul_bagian("2. Ketersediaan Perangkat")
    baris_kv("Proporsi Waktu Daring", f"{k['proporsi_daring']}  |  Episode Luring: {k['episode_luring']}  |  Durasi Luring: {k['durasi_luring_total_detik']} s")

    judul_bagian("3. Sebaran Hasil Inferensi P3/D3 (ppm)")
    cmds.append(f"BT /F2 9 Tf 52 {y} Td (Gas) Tj 145 {y} Td (Min) Tj 220 {y} Td (Q1) Tj 295 {y} Td (Median) Tj 370 {y} Td (Q3) Tj 445 {y} Td (Maks) Tj 505 {y} Td (IQR) Tj ET")
    y -= 13
    for nama_gas, g in (("CO", inf["co_ppm"]), ("CH4", inf["methane_ppm"]), ("C2H4", inf["ethylene_ppm"])):
        cmds.append(
            f"BT /F1 9 Tf 52 {y} Td ({esc(nama_gas)}) Tj 145 {y} Td ({g['min']}) Tj 220 {y} Td ({g['q1']}) Tj "
            f"295 {y} Td ({g['median']}) Tj 370 {y} Td ({g['q3']}) Tj 445 {y} Td ({g['maks']}) Tj 505 {y} Td ({g['iqr']}) Tj ET"
        )
        y -= 13

    judul_bagian("4. Kelatenan Ujung ke Ujung")
    baris_kv("Statistik Kelatenan", f"Median: {lat['median_ms']} ms  |  p95: {lat['p95_ms']} ms  |  Maks: {lat['maks_ms']} ms")

    judul_bagian("5. Ringkasan Kampanye OTA")
    baris_kv("Status Kampanye", f"Total: {ota['total_kampanye']}  |  CONFIRMED: {ota['confirmed']}  |  FAILED: {ota['failed']}  |  ROLLED_BACK: {ota['rolled_back']}")

    judul_bagian("6. Pembandingan Antarperangkat (Uji Mann-Whitney U)")
    baris_kv("Hasil Uji (CO ppm)", f"m = {uji['jumlah_pembandingan']}  |  p-value = {uji['p_value']}  |  rank-biserial r = {uji['ukuran_efek_r']}  (IK95: [{uji['ci95_bawah']}, {uji['ci95_atas']}])")
    baris_teks("Catatan Asumsi: Deret waktu sensor berkorelasi serial; nilai p bersifat eksploratif.")

    # Footer
    garis(58)
    cmds.append("0.4 0.4 0.45 rg BT /F1 8 Tf 45 44 Td (Dibangkitkan langsung dari SQLite oleh server_dasbor.py. Untuk kompilasi LaTeX penuh gunakan dok/laporan.tex atau jalankan.ps1.) Tj ET")

    stream = "\n".join(cmds).encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(buf)


def ambil_ringkasan(path_db: Path, menit: int = 60, batas_mandek_s: int = 300) -> dict[str, Any]:
    if not path_db.exists():
        return {
            "penerimaan": {"diterima": 0, "ditolak": 0, "duplikat": 0, "laju_penolakan_persen": 0.0},
            "perangkat": [],
            "ota": [],
            "inferensi": [],
            "alarm": [],
            "surat_mati": [],
            "total_sampel_bersih": 0,
        }

    conn = sqlite3.connect(str(path_db))
    conn.row_factory = sqlite3.Row
    try:
        # D5: Penghitung kesehatan penerimaan
        cnt = {"diterima": 0, "ditolak": 0, "duplikat": 0}
        for row in conn.execute("SELECT hasil, COUNT(*) AS jml FROM penghitung_penerimaan GROUP BY hasil"):
            cnt[row["hasil"]] = int(row["jml"])
        total = cnt["diterima"] + cnt["ditolak"] + cnt["duplikat"]
        laju = round((cnt["ditolak"] / total) * 100.0, 2) if total > 0 else 0.0

        # D1 & D2: Perangkat + versi FW dari telemetri nyata
        perangkat = [dict(r) for r in conn.execute("SELECT * FROM perangkat ORDER BY device_id ASC")]

        total_sampel_bersih = conn.execute(
            "SELECT COUNT(*) FROM telemetri_inferensi WHERE synthetic = 0 AND di_luar_rentang = 0"
        ).fetchone()[0]

        # D3: Deret waktu inferensi dengan filter rentang waktu presisi (UTC)
        semua_inf = conn.execute(
            """
            SELECT ts_efektif, device_id, mode, synthetic, di_luar_rentang,
                   co_ppm, methane_ppm, ethylene_ppm, latensi_inferensi_us
            FROM telemetri_inferensi
            ORDER BY ts_efektif DESC LIMIT 500
            """
        ).fetchall()
        if menit > 0:
            batas_dt = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=menit)
            inf_rows = []
            for r in semua_inf:
                ts_s = str(r["ts_efektif"] or "").strip()
                if ts_s.endswith("Z"):
                    ts_s = ts_s[:-1] + "+00:00"
                try:
                    t_row = dt.datetime.fromisoformat(ts_s)
                    if t_row.tzinfo is None:
                        t_row = t_row.replace(tzinfo=dt.timezone.utc)
                    if t_row.astimezone(dt.timezone.utc) >= batas_dt:
                        inf_rows.append(r)
                except ValueError:
                    continue
                if len(inf_rows) >= 50:
                    break
        else:
            inf_rows = semua_inf[:50]

        # D4: Status OTA terakhir per perangkat + deteksi mandek
        ota_rows = conn.execute(
            """
            SELECT o1.device_id, o1.campaign_id, o1.state, o1.chunk_diterima, o1.chunk_total, o1.ts_terima
            FROM ota_status_riwayat o1
            INNER JOIN (
                SELECT device_id, MAX(id) AS max_id FROM ota_status_riwayat GROUP BY device_id
            ) o2 ON o1.id = o2.max_id
            ORDER BY o1.device_id ASC
            """
        ).fetchall()
        sekarang = dt.datetime.now(dt.timezone.utc)
        ota_list = []
        for r in ota_rows:
            d = dict(r)
            try:
                t_st = dt.datetime.strptime(d["ts_terima"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                lama = int((sekarang - t_st).total_seconds())
            except ValueError:
                lama = 0
            d["lama_detik"] = max(lama, 0)
            d["mandek"] = d["state"] in ("DOWNLOADING", "VERIFYING", "SELF_TEST") and lama > batas_mandek_s
            ota_list.append(d)

        # D6: Alarm & Surat Mati terbaru
        alarm_rows = conn.execute(
            """
            SELECT ts_efektif, device_id, jenis, tingkat, nilai_pemicu, ambang, pesan_bersih
            FROM kejadian_alarm ORDER BY id DESC LIMIT 50
            """
        ).fetchall()

        sm_rows = conn.execute(
            """
            SELECT ts_terima, topik_asal, alasan_penolakan
            FROM surat_mati ORDER BY id DESC LIMIT 20
            """
        ).fetchall()

        ota_reg_rows = conn.execute(
            """
            SELECT fw_version, fw_version_code, fw_sha256, fw_size_byte, chunk_count, dibuat_pada
            FROM ota_registri ORDER BY fw_version_code DESC
            """
        ).fetchall()

        health_rows = conn.execute(
            """
            SELECT ts_efektif, device_id, heap_bebas_byte, rssi_dbm, reconnect_count, publish_gagal_count, reset_reason, slot_aktif
            FROM telemetri_health ORDER BY id DESC LIMIT 20
            """
        ).fetchall()

        raw_rows = conn.execute(
            """
            SELECT ts_efektif, device_id, mode, nilai_adc_json, resistansi_kohm_json
            FROM telemetri_raw ORDER BY id DESC LIMIT 20
            """
        ).fetchall()

        try:
            az_cos = AzureCosmosBridge()
            az_hub = AzureIoTHubBridge()
            azure_info = {
                "cosmos_aktif": az_cos.aktif,
                "cosmos_db": az_cos.database,
                "cosmos_container": az_cos.container,
                "aktif": az_hub.aktif,
                "host": az_hub.host,
                "device_id": az_hub.device_id,
            }
        except Exception:
            azure_info = {"cosmos_aktif": False, "cosmos_db": "", "cosmos_container": "", "aktif": False, "host": "", "device_id": ""}

        return {
            "penerimaan": {**cnt, "laju_penolakan_persen": laju},
            "perangkat": perangkat,
            "ota": ota_list,
            "ota_registri": [dict(r) for r in ota_reg_rows],
            "inferensi": [dict(r) for r in inf_rows],
            "alarm": [dict(r) for r in alarm_rows],
            "surat_mati": [dict(r) for r in sm_rows],
            "board_health": [dict(r) for r in health_rows],
            "board_raw": [dict(r) for r in raw_rows],
            "total_sampel_bersih": int(total_sampel_bersih),
            "azure": azure_info,
        }
    finally:
        conn.close()


def buat_handler(path_db: Path):
    cfg_broker = path_db.parent / "mqtt_settings.json"
    hasil_dir = ROOT_DIR / "hasil"
    dok_pdf = ROOT_DIR / "dok" / "laporan.pdf"

    class Handler(BaseHTTPRequestHandler):
        def _kirim_json(self, code: int, obj: dict[str, Any]) -> None:
            out = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_POST(self):
            parsed = urlparse(self.path)
            ln = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(ln) if ln > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                data = {}

            if parsed.path == "/api/mqtt-settings":
                host = str(data.get("host", "50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud")).strip()
                port = int(data.get("port", 8883))
                cfg = {"host": host, "port": port}
                cfg_broker.parent.mkdir(parents=True, exist_ok=True)
                cfg_broker.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
                self._kirim_json(200, cfg)
                return

            if parsed.path == "/api/mqtt-test":
                muat_env_lokal()
                cfg = json.loads(cfg_broker.read_text(encoding="utf-8")) if cfg_broker.exists() else {}
                host = cfg.get("host") or os.getenv("IOT5_MQTT_HOST", "50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud")
                port = int(cfg.get("port") or os.getenv("IOT5_MQTT_PORT", "8883"))
                use_tls = os.getenv("IOT5_MQTT_TLS", "false").lower() in ("1", "true", "yes") or port == 8883
                try:
                    import paho.mqtt.client as mqtt  # type: ignore

                    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"iot5-dasbor-test-{int(dt.datetime.now().timestamp())}")
                    if use_tls:
                        cl.tls_set()
                    user = os.getenv("IOT5_MQTT_USER")
                    pw = os.getenv("IOT5_MQTT_PASS")
                    if user:
                        cl.username_pw_set(user, pw or None)
                    cl.connect(host, port, keepalive=10)
                    cl.disconnect()
                    self._kirim_json(200, {"ok": True, "host": host, "port": port, "tls": use_tls})
                except Exception as exc:
                    self._kirim_json(200, {"ok": False, "host": host, "port": port, "tls": use_tls, "pesan": str(exc)})
                return

            if parsed.path == "/api/ota/daftar":
                try:
                    nama = Path(str(data.get("nama_file", "firmware.bin"))).name
                    versi = str(data.get("fw_version", "")).strip()
                    kode = int(data.get("fw_version_code", 0))
                    catatan = str(data.get("catatan", "")).strip()
                    bin_bytes = base64.b64decode(str(data.get("data_b64", "")))
                    if not versi or kode <= 0 or not bin_bytes:
                        self._kirim_json(400, {"ok": False, "pesan": "Data firmware tidak lengkap."})
                        return
                    bin_dir = ROOT_DIR / "platform" / "ota_server" / "biner"
                    bin_dir.mkdir(parents=True, exist_ok=True)
                    dest = bin_dir / f"fw_v{versi}_{kode}_{nama}"
                    dest.write_bytes(bin_bytes)
                    conn = sqlite3.connect(str(path_db))
                    try:
                        info = daftar_firmware(conn, dest, versi, kode, catatan=catatan)
                    finally:
                        conn.close()
                    self._kirim_json(200, {"ok": True, "info": info})
                except Exception as exc:
                    self._kirim_json(500, {"ok": False, "pesan": str(exc)})
                return

            if parsed.path == "/api/ota/kampanye":
                muat_env_lokal()
                cfg = json.loads(cfg_broker.read_text(encoding="utf-8")) if cfg_broker.exists() else {}
                host = cfg.get("host") or os.getenv("IOT5_MQTT_HOST", "50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud")
                port = int(cfg.get("port") or os.getenv("IOT5_MQTT_PORT", "8883"))
                tenant = os.getenv("IOT5_TENANT", "g03")
                device = str(data.get("device_id", "g03-b01")).strip()
                campaign = str(data.get("campaign_id", "")).strip()
                kode = int(data.get("fw_version_code", 0))
                laju = float(data.get("laju", 20.0))

                def _run_ota() -> None:
                    c = sqlite3.connect(str(path_db))
                    try:
                        jalankan_kampanye_mqtt(c, host, port, tenant, device, campaign, kode, laju)
                    finally:
                        c.close()

                threading.Thread(target=_run_ota, daemon=True).start()
                self._kirim_json(200, {"ok": True, "pesan": f"Kampanye {campaign} (kode {kode}) dikirim ke {device} via {host}:{port}."})
                return

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/mqtt-settings":
                muat_env_lokal()
                if cfg_broker.exists():
                    out = cfg_broker.read_bytes()
                else:
                    out = json.dumps({
                        "host": os.getenv("IOT5_MQTT_HOST", "50337aad3a524a49919d2896b549979d.s1.eu.hivemq.cloud"),
                        "port": int(os.getenv("IOT5_MQTT_PORT", "8883")),
                    }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            if parsed.path == "/api/ringkasan":
                qs = parse_qs(parsed.query)
                menit = int(qs.get("menit", ["60"])[0])
                data = json.dumps(ambil_ringkasan(path_db, menit=menit)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/api/laporan-pdf":
                kandidat = sorted(hasil_dir.glob("laporan_*.pdf"), reverse=True)
                target_pdf = kandidat[0] if kandidat else (dok_pdf if dok_pdf.exists() else None)
                if target_pdf and target_pdf.exists():
                    pdf_bytes = target_pdf.read_bytes()
                    nama_dl = target_pdf.name
                else:
                    st = hitung_statistik(
                        path_db,
                        hasil_dir / "dat",
                        "2026-01-01T00:00:00Z",
                        "2027-12-31T23:59:59Z",
                    )
                    pdf_bytes = _buat_pdf_sederhana(st)
                    nama_dl = f"laporan_iot5_5c_g03_{dt.datetime.now().strftime('%Y%m%d')}.pdf"
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f'attachment; filename="{nama_dl}"')
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self.end_headers()
                self.wfile.write(pdf_bytes)
                return

            body = HTML_DASBOR.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Dasbor Pemantauan Kelas 5C Kelompok 3")
    parser.add_argument("--host", default=os.getenv("IOT5_DASBOR_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("IOT5_DASBOR_PORT", "8080")))
    parser.add_argument("--db", default=os.getenv("IOT5_DB_PATH", str(DEFAULT_DB)))
    args = parser.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), buat_handler(Path(args.db)))
    print(f"[DASBOR] Berjalan di http://{args.host}:{args.port} (DB: {args.db})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[DASBOR] Dihentikan.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
