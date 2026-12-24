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
OTA_PROGRES: dict[str, Any] = {"aktif": False, "campaign_id": "", "device_id": "", "terkirim": 0, "total": 0, "pesan": "Siap mengirim potongan"}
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
    body.dark {
      --bg: #180612;
      --surface: #270c1e;
      --surface-soft: #331127;
      --border: #4f1d3d;
      --text: #fdf2f8;
      --muted: #d6a9c3;
      --accent: #f472b6;
      --accent-soft: #3d122d;
      --ok-bg: #064e3b;
      --ok-fg: #6ee7b7;
      --warn-bg: #451a03;
      --warn-fg: #fcd34d;
      --err-bg: #450a0a;
      --err-fg: #fca5a5;
      --off-bg: #1e293b;
      --off-fg: #cbd5e1;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 24px 28px 42px;
      font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      transition: background 0.3s ease, color 0.3s ease;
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
    @keyframes dotPulseGlow {
      0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(244, 114, 182, 0.7); }
      50% { transform: scale(1.25); box-shadow: 0 0 0 7px rgba(244, 114, 182, 0); }
    }
    .dot-pulse {
      width: 8px; height: 8px; border-radius: 50%; background: #f472b6; display: inline-block;
      animation: dotPulseGlow 1.8s ease-in-out infinite;
    }
    .bento-grid {
      display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin-bottom: 18px;
    }
    .bento-card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 16px 18px;
      box-shadow: 0 4px 16px rgba(31, 23, 38, 0.05);
      transition: transform 0.22s ease, box-shadow 0.22s ease;
    }
    .bento-card:hover { transform: translateY(-3px); box-shadow: 0 10px 26px rgba(166, 20, 77, 0.14); }
    .bento-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
    .bento-head h4 { margin: 0; font-size: 13.5px; font-weight: 700; color: var(--text); }
    .bar-col { transition: height 0.5s ease, y 0.5s ease, opacity 0.3s ease; }
    .bar-col:hover { opacity: 0.85; }
    .radar-poly { transition: all 0.55s ease; }
    body.dark .gauge-card { background: linear-gradient(135deg, #2b0e22 0%, #3d122f 100%); }
    body.dark .gauge-card text { fill: #fdf2f8; }
    body.dark .kpi-card, body.dark .card, body.dark .member-card { box-shadow: 0 4px 18px rgba(0, 0, 0, 0.28); }
    body.dark th { background: var(--surface-soft); }
    body.dark input, body.dark select { background: var(--surface-soft); color: var(--text); border-color: var(--border); }
    @media (max-width: 960px) { .bento-grid { grid-template-columns: 1fr; } }
    .hero h2 { margin: 0 0 10px; font-size: 32px; line-height: 1.12; font-weight: 800; letter-spacing: -0.025em; }
    .hero p { margin: 0 0 20px; font-size: 13.5px; color: rgba(255,255,255,0.85); max-width: 560px; }
    .hero-stats { display: flex; gap: 28px; flex-wrap: wrap; }
    .hero-stat-lbl { font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: rgba(255,255,255,0.68); }
    .hero-stat-val { font-size: 18px; font-weight: 700; color: #ffffff; margin-top: 2px; }
    .hero-art { display: flex; flex-direction: column; justify-content: center; align-items: center; position: relative; z-index: 1; }
    .plant-svg { --flow-dur: 2.2s; --bob-dur: 3.2s; filter: drop-shadow(0 8px 18px rgba(20, 2, 12, 0.28)); }
    @keyframes floatGasA { 0%, 100% { transform: translateY(0px); } 50% { transform: translateY(-5px); } }
    @keyframes floatGasB { 0%, 100% { transform: translateY(-2px); } 50% { transform: translateY(4px); } }
    @keyframes pipeFlow { from { stroke-dashoffset: 24; } to { stroke-dashoffset: 0; } }
    @keyframes ledPulse { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.45; transform: scale(0.85); } }
    @keyframes sensorHeat { 0%, 100% { opacity: 0.35; } 50% { opacity: 0.85; } }
    .gas-mol-1 { animation: floatGasA var(--bob-dur) ease-in-out infinite; }
    .gas-mol-2 { animation: floatGasB calc(var(--bob-dur) * 0.85) ease-in-out infinite; }
    .gas-mol-3 { animation: floatGasA calc(var(--bob-dur) * 1.15) ease-in-out infinite 0.5s; }
    .pipe-stream { stroke-dasharray: 4 8; animation: pipeFlow var(--flow-dur) linear infinite; }
    .esp-led { transform-origin: 88px 122px; animation: ledPulse 1.4s ease-in-out infinite; }
    .sensor-glow { animation: sensorHeat var(--flow-dur) ease-in-out infinite; }
    .plant-hud {
      margin-top: 4px; font-size: 10.5px; font-weight: 700; letter-spacing: 0.03em;
      color: rgba(255,255,255,0.9); background: rgba(24, 4, 15, 0.42);
      border: 1px solid rgba(255,255,255,0.22); border-radius: 999px;
      padding: 3px 10px; backdrop-filter: blur(4px);
    }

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
    .avatar-img {
      width: 48px; height: 48px; border-radius: 12px;
      object-fit: cover; object-position: center 22%;
      border: 1.5px solid #f5c2d7; flex-shrink: 0; background: #fdf2f8;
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
    .gauge-grid {
      display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 14px;
    }
    .gauge-card {
      display: flex; align-items: center; gap: 14px;
      background: linear-gradient(135deg, #ffffff 0%, #fdf4f8 100%);
      border: 1px solid var(--border); border-radius: 14px; padding: 12px 14px;
      box-shadow: 0 3px 12px rgba(166, 20, 77, 0.06);
      transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .gauge-card:hover { transform: translateY(-2px); box-shadow: 0 6px 18px rgba(166, 20, 77, 0.12); }
    .gauge-ring { width: 62px; height: 62px; flex-shrink: 0; }
    .gauge-arc { transition: stroke-dashoffset 0.55s ease, stroke 0.35s ease; }
    .gauge-lbl { font-size: 11px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }
    .gauge-val { font-size: 20px; font-weight: 800; color: var(--text); line-height: 1.15; margin: 2px 0; }
    .gauge-pill { display: inline-block; font-size: 10.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: #dcfce7; color: #166534; }
    @media (max-width: 860px) {
      .hero { grid-template-columns: 1fr; }
      .two-col { grid-template-columns: 1fr; }
      .gauge-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
<div class="container">
  <!-- Top Bar -->
  <header class="topbar">
    <div class="brand">
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <img src="/assets/logo_its.png" alt="Logo ITS" style="width:42px;height:42px;object-fit:contain;border-radius:8px;background:#fff;padding:2px;border:1px solid var(--border);">
        <img src="/assets/logo_dept.png" alt="Logo Teknik Instrumentasi" style="width:42px;height:42px;object-fit:contain;border-radius:8px;background:#fff;padding:2px;border:1px solid var(--border);">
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
      <button class="btn" id="btn-theme" onclick="toggleTheme()" title="Ganti Tema Terang/Gelap">&#127769; Gelap</button>
      <button class="btn" onclick="muat()">&#8635; Muat ulang</button>
      <a class="btn btn-primary" id="btn-unduh-pdf" href="/api/laporan-pdf?menit=0" target="_blank" onclick="this.href='/api/laporan-pdf?menit='+encodeURIComponent(document.getElementById('rentang').value)+'&t='+Date.now()">&#8681; Unduh PDF</a>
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
      <svg id="plant-3d-svg" class="plant-svg" width="248" height="172" viewBox="0 0 240 175" fill="none">
        <defs>
          <linearGradient id="baseTop" x1="40" y1="90" x2="200" y2="145" gradientUnits="userSpaceOnUse">
            <stop stop-color="#ffffff" stop-opacity="0.95"/>
            <stop offset="1" stop-color="#f9a8d4" stop-opacity="0.82"/>
          </linearGradient>
          <linearGradient id="baseLeft" x1="40" y1="115" x2="120" y2="162" gradientUnits="userSpaceOnUse">
            <stop stop-color="#fbcfe8" stop-opacity="0.72"/>
            <stop offset="1" stop-color="#be185d" stop-opacity="0.85"/>
          </linearGradient>
          <linearGradient id="baseRight" x1="120" y1="130" x2="200" y2="140" gradientUnits="userSpaceOnUse">
            <stop stop-color="#9d174d" stop-opacity="0.88"/>
            <stop offset="1" stop-color="#500724" stop-opacity="0.95"/>
          </linearGradient>
          <linearGradient id="domeGlass" x1="75" y1="35" x2="165" y2="115" gradientUnits="userSpaceOnUse">
            <stop id="dome-stop-1" stop-color="#ffffff" stop-opacity="0.52"/>
            <stop id="dome-stop-2" offset="0.55" stop-color="#fbcfe8" stop-opacity="0.24"/>
            <stop id="dome-stop-3" offset="1" stop-color="#f472b6" stop-opacity="0.38"/>
          </linearGradient>
          <linearGradient id="sensorMetal" x1="0" y1="0" x2="0" y2="1">
            <stop stop-color="#ffffff"/>
            <stop offset="1" stop-color="#cbd5e1"/>
          </linearGradient>
        </defs>
        <!-- Soft 3D Floor Shadow -->
        <ellipse cx="120" cy="152" rx="84" ry="15" fill="rgba(25, 2, 14, 0.42)"/>

        <!-- 3D Isometric ESP32-S3 + Plant Base -->
        <polygon points="120,86 202,116 120,146 38,116" fill="url(#baseTop)" stroke="rgba(255,255,255,0.85)" stroke-width="1.3"/>
        <polygon points="38,116 120,146 120,160 38,130" fill="url(#baseLeft)" stroke="rgba(255,255,255,0.4)" stroke-width="1"/>
        <polygon points="202,116 120,146 120,160 202,130" fill="url(#baseRight)" stroke="rgba(255,255,255,0.25)" stroke-width="1"/>

        <!-- ESP32-S3 Chip & Status LED on Front-Left -->
        <polygon points="62,113 84,105 100,111 78,119" fill="#334155" stroke="#e2e8f0" stroke-width="0.9"/>
        <polygon points="62,113 78,119 78,123 62,117" fill="#1e293b"/>
        <polygon points="78,119 100,111 100,115 78,123" fill="#0f172a"/>
        <circle id="plant-esp-led" class="esp-led" cx="88" cy="122" r="2.6" fill="#4ade80"/>

        <!-- Inlet & Outlet Gas Pipes (Animated Flow) -->
        <path d="M16 106 L58 106" stroke="rgba(255,255,255,0.28)" stroke-width="5" stroke-linecap="round"/>
        <path d="M16 106 L58 106" class="pipe-stream" stroke="#ffffff" stroke-width="3" stroke-linecap="round"/>
        <path d="M182 106 L224 106" stroke="rgba(255,255,255,0.28)" stroke-width="5" stroke-linecap="round"/>
        <path d="M182 106 L224 106" class="pipe-stream" stroke="#fbcfe8" stroke-width="3" stroke-linecap="round"/>
        <polygon points="48,101 56,106 48,111" fill="#ffffff"/>
        <polygon points="214,101 222,106 214,111" fill="#fbcfe8"/>

        <!-- 4 Figaro TGS Gas Sensor Array Cylinders + Live Heater Glow -->
        <g>
          <rect x="92" y="79" width="12" height="22" rx="3" fill="url(#sensorMetal)" stroke="#94a3b8" stroke-width="0.8"/>
          <ellipse id="glow-s1" class="sensor-glow" cx="98" cy="79" rx="6" ry="2.5" fill="#f472b6"/>
          <rect x="114" y="73" width="12" height="22" rx="3" fill="url(#sensorMetal)" stroke="#94a3b8" stroke-width="0.8"/>
          <ellipse id="glow-s2" class="sensor-glow" cx="120" cy="73" rx="6" ry="2.5" fill="#f472b6"/>
          <rect x="136" y="79" width="12" height="22" rx="3" fill="url(#sensorMetal)" stroke="#94a3b8" stroke-width="0.8"/>
          <ellipse id="glow-s3" class="sensor-glow" cx="142" cy="79" rx="6" ry="2.5" fill="#f472b6"/>
          <rect x="114" y="87" width="12" height="22" rx="3" fill="url(#sensorMetal)" stroke="#94a3b8" stroke-width="0.8"/>
          <ellipse id="glow-s4" class="sensor-glow" cx="120" cy="87" rx="6" ry="2.5" fill="#f472b6"/>
        </g>

        <!-- Swirling Gas Mist Inside Chamber -->
        <g id="chamber-mist">
          <circle class="gas-mol-1" cx="96" cy="92" r="3" fill="#ffffff" opacity="0.55"/>
          <circle class="gas-mol-2" cx="122" cy="82" r="3.5" fill="#fbcfe8" opacity="0.6"/>
          <circle class="gas-mol-3" cx="140" cy="94" r="2.8" fill="#fda4af" opacity="0.55"/>
        </g>

        <!-- 3D Glass Gas Chamber Dome -->
        <ellipse cx="120" cy="105" rx="46" ry="16" fill="rgba(255,255,255,0.16)" stroke="rgba(255,255,255,0.6)" stroke-width="1.2"/>
        <path d="M74 105 L74 62 A46 16 0 0 1 166 62 L166 105 A46 16 0 0 1 74 105 Z" fill="url(#domeGlass)" stroke="rgba(255,255,255,0.72)" stroke-width="1.3"/>
        <ellipse cx="120" cy="62" rx="46" ry="16" fill="rgba(255,255,255,0.28)" stroke="rgba(255,255,255,0.85)" stroke-width="1.3"/>
        <path d="M84 68 L84 98" stroke="rgba(255,255,255,0.65)" stroke-width="3" stroke-linecap="round"/>

        <!-- Floating Dynamic Gas Vapor Molecules (CO, CH4, C2H4) -->
        <g class="gas-mol-1">
          <circle id="mol-co" cx="84" cy="34" r="5" fill="#fda4af" opacity="0.92"/>
          <text id="lbl-co" x="76" y="24" fill="#fff" font-size="8" font-weight="700">CO</text>
        </g>
        <g class="gas-mol-2">
          <circle id="mol-ch4" cx="120" cy="22" r="6" fill="#ffffff" opacity="0.92"/>
          <text id="lbl-ch4" x="111" y="12" fill="#fff" font-size="8" font-weight="700">CH4</text>
        </g>
        <g class="gas-mol-3">
          <circle id="mol-c2h4" cx="154" cy="35" r="4.8" fill="#f9a8d4" opacity="0.9"/>
          <text id="lbl-c2h4" x="144" y="25" fill="#fff" font-size="8" font-weight="700">C2H4</text>
        </g>
      </svg>
      <div class="plant-hud" id="plant-hud-text">Menunggu telemetri gas...</div>
    </div>
  </section>

  <!-- Tim Pengembang (ITS) -->
  <section class="card">
    <div class="inst-head">
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <img src="/assets/logo_its.png" alt="Logo ITS" style="width:36px;height:36px;object-fit:contain;border-radius:8px;background:#fff;padding:2px;border:1px solid var(--border);">
        <img src="/assets/logo_dept.png" alt="Logo Teknik Instrumentasi" style="width:36px;height:36px;object-fit:contain;border-radius:8px;background:#fff;padding:2px;border:1px solid var(--border);">
      </div>
      <div>
        <h3>Institut Teknologi Sepuluh Nopember &middot; Departemen Teknik Instrumentasi</h3>
        <span>Tim pengembang &middot; Kelompok 3 Kelas 5C (Platform) &amp; Mitra Kelas 5A (Edge P3/D3)</span>
      </div>
    </div>
    <div class="team-grid">
      <div class="member-card">
        <img class="avatar-img" src="/assets/foto_nailah.jpg" alt="Nailah Amanatuz Zahrah">
        <div>
          <div class="member-name">Nailah Amanatuz Zahrah</div>
          <div class="member-meta">&bull; NRP 2042241125 &middot; Kelas 5C</div>
        </div>
      </div>
      <div class="member-card">
        <img class="avatar-img" src="/assets/foto_luthfiana.jpg" alt="Luthfiana Alzenayu Gyonina">
        <div>
          <div class="member-name">Luthfiana Alzenayu Gyonina</div>
          <div class="member-meta">&bull; NRP 2042241117 &middot; Kelas 5C</div>
        </div>
      </div>
      <div class="member-card">
        <img class="avatar-img" src="/assets/foto_angelena.jpg" alt="Angelena Excel Nansiana">
        <div>
          <div class="member-name">Angelena Excel Nansiana</div>
          <div class="member-meta">&bull; NRP 2042241108 &middot; Mitra Kelas 5A (D3)</div>
        </div>
      </div>
      <div class="member-card">
        <img class="avatar-img" src="/assets/foto_erlysa.jpg" alt="Erlysa Laylatul Khotimah">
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

  <!-- Bento Analytics Visuals (Donut, Bar 12 Sampel, & Radar Profil) -->
  <div class="bento-grid">
    <div class="bento-card">
      <div class="bento-head">
        <h4>Proporsi Gas Campuran</h4>
        <span class="section-tag">Donut Live</span>
      </div>
      <div style="display:flex;align-items:center;gap:14px;">
        <svg id="bento-donut" width="118" height="118" viewBox="0 0 120 120" style="flex-shrink:0;">
          <circle cx="60" cy="60" r="44" fill="none" stroke="var(--surface-soft)" stroke-width="14"/>
          <circle id="dn-co" cx="60" cy="60" r="44" fill="none" stroke="#ec4899" stroke-width="14" stroke-dasharray="0 276.46" transform="rotate(-90 60 60)" style="transition:all 0.6s ease"/>
          <circle id="dn-ch4" cx="60" cy="60" r="44" fill="none" stroke="#60a5fa" stroke-width="14" stroke-dasharray="0 276.46" transform="rotate(-90 60 60)" style="transition:all 0.6s ease"/>
          <circle id="dn-c2h4" cx="60" cy="60" r="44" fill="none" stroke="#34d399" stroke-width="14" stroke-dasharray="0 276.46" transform="rotate(-90 60 60)" style="transition:all 0.6s ease"/>
          <text x="60" y="57" text-anchor="middle" font-size="14" font-weight="800" fill="currentColor" id="dn-total">0.0</text>
          <text x="60" y="71" text-anchor="middle" font-size="9" font-weight="600" fill="var(--muted)">ppm total</text>
        </svg>
        <div style="font-size:12px;display:grid;gap:6px;flex:1;">
          <div style="display:flex;justify-content:space-between;"><span><b style="color:#ec4899">&#9679;</b> CO</span><strong id="dn-lbl-co">0%</strong></div>
          <div style="display:flex;justify-content:space-between;"><span><b style="color:#60a5fa">&#9679;</b> CH<sub>4</sub></span><strong id="dn-lbl-ch4">0%</strong></div>
          <div style="display:flex;justify-content:space-between;"><span><b style="color:#34d399">&#9679;</b> C<sub>2</sub>H<sub>4</sub></span><strong id="dn-lbl-c2h4">0%</strong></div>
        </div>
      </div>
    </div>

    <div class="bento-card">
      <div class="bento-head">
        <h4>12 Sampel CO Terakhir (ppm)</h4>
        <span class="section-tag" id="bar-peak-tag">Maks: 0</span>
      </div>
      <svg id="bento-bars" viewBox="0 0 260 112" style="width:100%;height:118px;display:block;"></svg>
    </div>

    <div class="bento-card">
      <div class="bento-head">
        <h4>Profil Performa IoT5</h4>
        <span class="section-tag">Radar 5-Sumbu</span>
      </div>
      <svg id="bento-radar" viewBox="0 0 220 124" style="width:100%;height:118px;display:block;"></svg>
    </div>
  </div>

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
          <div id="ota-progress-wrap" style="margin-top:4px;">
            <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-bottom:4px;">
              <span id="ota-progress-label">Progres pengiriman potongan</span>
              <strong id="ota-progress-text" style="color:var(--text);">0 / 0 (0%)</strong>
            </div>
            <div style="width:100%;height:10px;background:#ede9f2;border-radius:999px;overflow:hidden;">
              <div id="ota-progress-bar" style="width:0%;height:100%;background:linear-gradient(90deg,#a6144d,#ec4899);transition:width 0.25s ease;"></div>
            </div>
          </div>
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
    <div class="gauge-grid">
      <div class="gauge-card">
        <svg class="gauge-ring" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r="26" fill="none" stroke="#f3e8ef" stroke-width="6"/>
          <circle id="g-arc-co" class="gauge-arc" cx="32" cy="32" r="26" fill="none" stroke="#a6144d" stroke-width="6" stroke-linecap="round" stroke-dasharray="163.36" stroke-dashoffset="163.36" transform="rotate(-90 32 32)"/>
          <text x="32" y="36" text-anchor="middle" font-size="11" font-weight="800" fill="#1f1726">CO</text>
        </svg>
        <div>
          <div class="gauge-lbl">Karbon Monoksida</div>
          <div class="gauge-val"><span id="g-val-co">0.0</span> <small style="font-size:12px;font-weight:600;color:var(--muted)">ppm</small></div>
          <span class="gauge-pill" id="g-st-co">Normal</span>
        </div>
      </div>
      <div class="gauge-card">
        <svg class="gauge-ring" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r="26" fill="none" stroke="#e0e7ff" stroke-width="6"/>
          <circle id="g-arc-ch4" class="gauge-arc" cx="32" cy="32" r="26" fill="none" stroke="#2563eb" stroke-width="6" stroke-linecap="round" stroke-dasharray="163.36" stroke-dashoffset="163.36" transform="rotate(-90 32 32)"/>
          <text x="32" y="36" text-anchor="middle" font-size="11" font-weight="800" fill="#1f1726">CH4</text>
        </svg>
        <div>
          <div class="gauge-lbl">Metana (CH<sub>4</sub>)</div>
          <div class="gauge-val"><span id="g-val-ch4">0.0</span> <small style="font-size:12px;font-weight:600;color:var(--muted)">ppm</small></div>
          <span class="gauge-pill" id="g-st-ch4">Normal</span>
        </div>
      </div>
      <div class="gauge-card">
        <svg class="gauge-ring" viewBox="0 0 64 64">
          <circle cx="32" cy="32" r="26" fill="none" stroke="#d1fae5" stroke-width="6"/>
          <circle id="g-arc-c2h4" class="gauge-arc" cx="32" cy="32" r="26" fill="none" stroke="#059669" stroke-width="6" stroke-linecap="round" stroke-dasharray="163.36" stroke-dashoffset="163.36" transform="rotate(-90 32 32)"/>
          <text x="32" y="36" text-anchor="middle" font-size="10.5" font-weight="800" fill="#1f1726">C2H4</text>
        </svg>
        <div>
          <div class="gauge-lbl">Etilena (C<sub>2</sub>H<sub>4</sub>)</div>
          <div class="gauge-val"><span id="g-val-c2h4">0.0</span> <small style="font-size:12px;font-weight:600;color:var(--muted)">ppm</small></div>
          <span class="gauge-pill" id="g-st-c2h4">Normal</span>
        </div>
      </div>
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
  function toggleTheme() {
  const isDark = document.body.classList.toggle("dark");
  localStorage.setItem("iot5_theme", isDark ? "dark" : "light");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = isDark ? "&#9728;&#65039; Terang" : "&#127769; Gelap";
}
if (localStorage.getItem("iot5_theme") === "dark") {
  document.body.classList.add("dark");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = "&#9728;&#65039; Terang";
}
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
  function toggleTheme() {
  const isDark = document.body.classList.toggle("dark");
  localStorage.setItem("iot5_theme", isDark ? "dark" : "light");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = isDark ? "&#9728;&#65039; Terang" : "&#127769; Gelap";
}
if (localStorage.getItem("iot5_theme") === "dark") {
  document.body.classList.add("dark");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = "&#9728;&#65039; Terang";
}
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
  const w = 900, h = 155, pad = 24;
  const coVals = bersih.map(r => Number(r.co_ppm ?? 0));
  const chVals = bersih.map(r => Number(r.methane_ppm ?? 0));
  const etVals = bersih.map(r => Number(r.ethylene_ppm ?? 0));
  const maxY = Math.max(10, ...coVals, ...chVals, ...etVals);
  const xy = (arr) => arr.map((v, i) => [
    pad + (i / Math.max(arr.length - 1, 1)) * (w - 2 * pad),
    (h - pad) - (v / maxY) * (h - 2 * pad)
  ]);
  const pts = (arr) => xy(arr).map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const coXY = xy(coVals);
  const areaPts = `${pad},${h-pad} ${pts(coVals)} ${(w-pad).toFixed(1)},${h-pad}`;
  const lastCo = coXY[coXY.length - 1];
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-bottom:4px;">
      <span>Tren Cepat Sampel Bersih (ppm) &mdash; maks skala ${maxY.toFixed(1)} ppm</span>
      <span><b style="color:#ec4899">&#9644; CO</b> &nbsp; <b style="color:#60a5fa">&#9644; CH4</b> &nbsp; <b style="color:#34d399">&#9644; C2H4</b></span>
    </div>
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:145px;display:block;">
      <defs>
        <linearGradient id="coAreaGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#ec4899" stop-opacity="0.32"/>
          <stop offset="100%" stop-color="#ec4899" stop-opacity="0.01"/>
        </linearGradient>
      </defs>
      <line x1="${pad}" y1="${h-pad}" x2="${w-pad}" y2="${h-pad}" stroke="var(--border)" stroke-width="1"/>
      <polygon fill="url(#coAreaGrad)" points="${areaPts}"/>
      <polyline fill="none" stroke="#ec4899" stroke-width="2.6" stroke-linejoin="round" points="${pts(coVals)}"/>
      <polyline fill="none" stroke="#60a5fa" stroke-width="2" stroke-dasharray="5,3" points="${pts(chVals)}"/>
      <polyline fill="none" stroke="#34d399" stroke-width="2" points="${pts(etVals)}"/>
      ${lastCo ? `<circle cx="${lastCo[0].toFixed(1)}" cy="${lastCo[1].toFixed(1)}" r="5" fill="#ec4899" stroke="#fff" stroke-width="2"/>` : ""}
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

  // Animasi & warna 3D plant mengikuti data telemetri terbaru
  const svgPlant = document.getElementById("plant-3d-svg");
  if (svgPlant) {
    const latest = (d.inferensi && d.inferensi[0]) || null;
    const co = latest ? Number(latest.co_ppm || 0) : 0;
    const ch4 = latest && latest.methane_ppm != null ? Number(latest.methane_ppm) : 0;
    const c2h4 = latest ? Number(latest.ethylene_ppm || 0) : 0;
    const flowDur = Math.max(0.45, 2.4 - Math.min(co, 300) / 160).toFixed(2) + "s";
    const bobDur = Math.max(1.2, 3.4 - Math.min(co + c2h4 * 5, 300) / 150).toFixed(2) + "s";
    svgPlant.style.setProperty("--flow-dur", flowDur);
    svgPlant.style.setProperty("--bob-dur", bobDur);
    document.getElementById("plant-esp-led").setAttribute("fill", jmlOnline > 0 ? "#4ade80" : "#f87171");
    const sensorColor = co > 200 ? "#fb7185" : co > 80 ? "#fbbf24" : "#34d399";
    ["glow-s1", "glow-s2", "glow-s3", "glow-s4"].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.setAttribute("fill", sensorColor);
    });
    const domeStop = document.getElementById("dome-stop-3");
    if (domeStop) domeStop.setAttribute("stop-color", co > 200 ? "#fb7185" : co > 80 ? "#f59e0b" : "#f472b6");
    document.getElementById("mol-co").setAttribute("r", String((4.2 + Math.min(co, 300) / 75).toFixed(1)));
    document.getElementById("mol-c2h4").setAttribute("r", String((4.0 + Math.min(c2h4, 20) / 5).toFixed(1)));
    document.getElementById("lbl-co").textContent = `CO ${co.toFixed(0)}`;
    document.getElementById("lbl-ch4").textContent = `CH4 ${ch4.toFixed(0)}`;
    document.getElementById("lbl-c2h4").textContent = `C2H4 ${c2h4.toFixed(1)}`;
    document.getElementById("plant-hud-text").textContent = latest
      ? `CO ${co.toFixed(1)} · CH4 ${ch4.toFixed(1)} · C2H4 ${c2h4.toFixed(1)} ppm`
      : "Menunggu telemetri gas...";

    // Update 3 Live Gas Gauges
    const setGauge = (arcId, valId, stId, val, maxScale, w1, w2) => {
      const arc = document.getElementById(arcId);
      const vEl = document.getElementById(valId);
      const sEl = document.getElementById(stId);
      if (!arc || !vEl || !sEl) return;
      const circ = 163.36;
      const pct = Math.max(0, Math.min(1, val / maxScale));
      arc.setAttribute("stroke-dashoffset", (circ * (1 - pct)).toFixed(2));
      vEl.textContent = val.toFixed(1);
      if (val >= w2) {
        sEl.textContent = "Tinggi"; sEl.style.background = "#fee2e2"; sEl.style.color = "#991b1b";
      } else if (val >= w1) {
        sEl.textContent = "Waspada"; sEl.style.background = "#fef3c7"; sEl.style.color = "#92400e";
      } else {
        sEl.textContent = "Normal"; sEl.style.background = "#dcfce7"; sEl.style.color = "#166534";
      }
    };
    setGauge("g-arc-co", "g-val-co", "g-st-co", co, 350, 80, 200);
    setGauge("g-arc-ch4", "g-val-ch4", "g-st-ch4", ch4, 100, 30, 60);
    setGauge("g-arc-c2h4", "g-val-c2h4", "g-st-c2h4", c2h4, 25, 8, 15);

    // Update Bento 1: Donut Proporsi Gas
    const totGas = Math.max(0.01, Math.abs(co) + Math.abs(ch4) + Math.abs(c2h4));
    const circD = 276.46;
    const lCo = (Math.abs(co) / totGas) * circD;
    const lCh = (Math.abs(ch4) / totGas) * circD;
    const lEt = (Math.abs(c2h4) / totGas) * circD;
    document.getElementById("dn-co").setAttribute("stroke-dasharray", `${lCo.toFixed(1)} ${circD}`);
    document.getElementById("dn-ch4").setAttribute("stroke-dasharray", `${lCh.toFixed(1)} ${circD}`);
    document.getElementById("dn-ch4").setAttribute("stroke-dashoffset", `${(-lCo).toFixed(1)}`);
    document.getElementById("dn-c2h4").setAttribute("stroke-dasharray", `${lEt.toFixed(1)} ${circD}`);
    document.getElementById("dn-c2h4").setAttribute("stroke-dashoffset", `${(-(lCo + lCh)).toFixed(1)}`);
    document.getElementById("dn-total").textContent = (co + ch4 + c2h4).toFixed(1);
    document.getElementById("dn-lbl-co").textContent = `${Math.round((Math.abs(co) / totGas) * 100)}%`;
    document.getElementById("dn-lbl-ch4").textContent = `${Math.round((Math.abs(ch4) / totGas) * 100)}%`;
    document.getElementById("dn-lbl-c2h4").textContent = `${Math.round((Math.abs(c2h4) / totGas) * 100)}%`;

    // Update Bento 2: 12 Sampel CO Terakhir (Bar Chart)
    const barsSvg = document.getElementById("bento-bars");
    const last12 = (d.inferensi || []).slice(0, 12).reverse();
    if (barsSvg) {
      if (!last12.length) {
        barsSvg.innerHTML = '<text x="130" y="60" text-anchor="middle" font-size="11" fill="var(--muted)">Menunggu sampel...</text>';
      } else {
        const bVals = last12.map(r => Math.max(0, Number(r.co_ppm || 0)));
        const bMax = Math.max(10, ...bVals);
        const peakIdx = bVals.indexOf(Math.max(...bVals));
        document.getElementById("bar-peak-tag").textContent = `Maks: ${Math.max(...bVals).toFixed(1)} ppm`;
        barsSvg.innerHTML = `<defs>
          <linearGradient id="barPlum" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#ec4899"/><stop offset="100%" stop-color="#881337"/></linearGradient>
          <linearGradient id="barPeak" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#6ee7b7"/><stop offset="100%" stop-color="#059669"/></linearGradient>
        </defs>` + bVals.map((v, i) => {
          const bw = 14, gap = 7, bx = 6 + i * (bw + gap);
          const bh = Math.max(6, (v / bMax) * 78);
          const by = 96 - bh;
          const fill = i === peakIdx ? "url(#barPeak)" : "url(#barPlum)";
          return `<rect class="bar-col" x="${bx}" y="${by.toFixed(1)}" width="${bw}" height="${bh.toFixed(1)}" rx="5" fill="${fill}"/>`
            + (i === peakIdx ? `<text x="${bx + 7}" y="${(by - 4).toFixed(1)}" text-anchor="middle" font-size="8.5" font-weight="800" fill="#10b981">${v.toFixed(0)}</text>` : "");
        }).join("");
      }
    }

    // Update Bento 3: Radar 5-Sumbu
    const radarSvg = document.getElementById("bento-radar");
    if (radarSvg) {
      const cxR = 110, cyR = 64, radMax = 44;
      const axes = [
        { lbl: "CO", val: Math.min(1, Math.max(0.15, co / 300)) },
        { lbl: "CH4", val: Math.min(1, Math.max(0.15, ch4 / 50)) },
        { lbl: "C2H4", val: Math.min(1, Math.max(0.15, c2h4 / 15)) },
        { lbl: "Daring", val: jmlOnline > 0 ? 0.95 : 0.25 },
        { lbl: "Skema", val: Math.max(0.2, 1 - Number(p.laju_penolakan_persen || 0) / 100) },
      ];
      const ptAt = (i, r) => {
        const a = (-Math.PI / 2) + (i * 2 * Math.PI / 5);
        return [cxR + r * Math.cos(a), cyR + r * Math.sin(a)];
      };
      const rings = [0.35, 0.7, 1.0].map(f => {
        const pStr = axes.map((_, i) => ptAt(i, radMax * f).map(n => n.toFixed(1)).join(",")).join(" ");
        return `<polygon points="${pStr}" fill="none" stroke="var(--border)" stroke-width="0.9"/>`;
      }).join("");
      const dataPts = axes.map((a, i) => ptAt(i, radMax * a.val).map(n => n.toFixed(1)).join(",")).join(" ");
      const lbls = axes.map((a, i) => {
        const [lx, ly] = ptAt(i, radMax + 13);
        return `<text x="${lx.toFixed(1)}" y="${(ly + 3).toFixed(1)}" text-anchor="middle" font-size="8.5" font-weight="700" fill="var(--muted)">${a.lbl}</text>`;
      }).join("");
      radarSvg.innerHTML = rings + `<polygon class="radar-poly" points="${dataPts}" fill="rgba(236,72,153,0.28)" stroke="#ec4899" stroke-width="2"/>` + lbls;
    }
  }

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

  const op = d.ota_progres || {};
  const totOp = Number(op.total || 0);
  const terkirimOp = Number(op.terkirim || 0);
  const persenOp = totOp > 0 ? Math.min(100, Math.round((terkirimOp / totOp) * 100)) : 0;
  document.getElementById("ota-progress-bar").style.width = persenOp + "%";
  document.getElementById("ota-progress-text").textContent = `${terkirimOp} / ${totOp} (${persenOp}%)`;
  if (op.pesan) {
    document.getElementById("ota-progress-label").textContent = op.pesan;
  }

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
function toggleTheme() {
  const isDark = document.body.classList.toggle("dark");
  localStorage.setItem("iot5_theme", isDark ? "dark" : "light");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = isDark ? "&#9728;&#65039; Terang" : "&#127769; Gelap";
}
if (localStorage.getItem("iot5_theme") === "dark") {
  document.body.classList.add("dark");
  const btn = document.getElementById("btn-theme");
  if (btn) btn.innerHTML = "&#9728;&#65039; Terang";
}
muat();
tickJam();
setInterval(tickJam, 1000);
setInterval(muat, 1000);
</script>
</body>
</html>
"""


def _buat_pdf_sederhana(st: dict[str, Any], ring: dict[str, Any] | None = None) -> bytes:
    """Pembangkit PDF A4 laporan akademik otomatis (Times New Roman 12pt, Justify/Center, Logo ITS, & data aktual)."""
    import math
    import textwrap

    def esc(s: object) -> str:
        return str(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    def lebar_teks(teks: str, size: float, bold: bool = False) -> float:
        # Estimasi lebar karakter Times-Roman / Times-Bold (satuan em)
        w = 0.0
        for ch in teks:
            if ch in "iljtfrI.,:;!'| ":
                w += 0.28
            elif ch in "mwMW@%":
                w += 0.78
            elif ch.isupper():
                w += 0.66
            elif ch.isdigit():
                w += 0.50
            else:
                w += 0.46
        return w * size * (1.04 if bold else 1.0)

    def txt(x: float, y_pos: float, font: str, size: float, text: object) -> str:
        return f"BT /{font} {size} Tf 1 0 0 1 {x:.1f} {y_pos:.1f} Tm ({esc(text)}) Tj ET"

    def txt_center(y_pos: float, font: str, size: float, text: object, cx: float = 297.5) -> str:
        s = str(text)
        est_w = lebar_teks(s, size, bold=(font == "F2"))
        x = max(55.0, cx - est_w / 2.0)
        return txt(x, y_pos, font, size, s)

    def ke_wib(iso_str: object) -> str:
        s = str(iso_str or "").strip()
        if not s:
            return "-"
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            d = dt.datetime.fromisoformat(s)
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            wib = d.astimezone(dt.timezone(dt.timedelta(hours=7)))
            return wib.strftime("%d/%m/%Y %H:%M:%S WIB")
        except ValueError:
            return str(iso_str)

    def gambar_logo_its(cx: float, cy: float, r_luar: float = 68.0) -> list[str]:
        """Gambar vektor Logo ITS (gerigi biru 10 gigi, teratai kuning 3 kelopak, & Tugu Pahlawan)."""
        c_list: list[str] = []
        # 1. Gerigi luar biru ITS (#0066B3) - 10 gigi
        r_dalam = r_luar * 0.80
        r_lubang = r_luar * 0.58
        pts_gear: list[str] = []
        n_gigi = 10
        for i in range(n_gigi):
            a0 = (i * 36.0 - 9.0) * math.pi / 180.0
            a1 = (i * 36.0 + 9.0) * math.pi / 180.0
            a2 = (i * 36.0 + 18.0) * math.pi / 180.0
            a3 = (i * 36.0 + 27.0) * math.pi / 180.0
            pts_gear.append((cx + r_luar * math.cos(a0), cy + r_luar * math.sin(a0)))
            pts_gear.append((cx + r_luar * math.cos(a1), cy + r_luar * math.sin(a1)))
            pts_gear.append((cx + r_dalam * math.cos(a1), cy + r_dalam * math.sin(a1)))
            pts_gear.append((cx + r_dalam * math.cos(a2), cy + r_dalam * math.sin(a2)))
            pts_gear.append((cx + r_dalam * math.cos(a3), cy + r_dalam * math.sin(a3)))
            pts_gear.append((cx + r_luar * math.cos(a3), cy + r_luar * math.sin(a3)))

        path_gear = " ".join(
            f"{px:.1f} {py:.1f} " + ("m" if idx == 0 else "l")
            for idx, (px, py) in enumerate(pts_gear)
        )
        c_list.append("0.004 0.404 0.694 rg 0.05 0.15 0.25 RG 0.9 w " + path_gear + " h B")

        # 2. Lingkaran putih di dalam gerigi + aksen biru muda (#58AEE0) kiri-kanan
        seg = 36
        pts_in = [
            f"{cx + r_lubang * math.cos(2 * math.pi * i / seg):.1f} {cy + r_lubang * math.sin(2 * math.pi * i / seg):.1f} "
            + ("m" if i == 0 else "l")
            for i in range(seg)
        ]
        c_list.append("1 1 1 rg 0.05 0.15 0.25 RG 0.8 w " + " ".join(pts_in) + " h B")

        # Aksen sayap biru muda
        r_sayap = r_luar * 0.72
        for arah in (-1.0, 1.0):
            pts_s = []
            for k_ang in range(-45, 46, 15):
                ang = math.radians(k_ang + (0.0 if arah > 0 else 180.0))
                pts_s.append((cx + r_sayap * math.cos(ang), cy + r_sayap * math.sin(ang)))
            for k_ang in range(45, -46, -15):
                ang = math.radians(k_ang + (0.0 if arah > 0 else 180.0))
                pts_s.append((cx + (r_lubang * 0.96) * math.cos(ang), cy + (r_lubang * 0.96) * math.sin(ang)))
            p_s = " ".join(f"{px:.1f} {py:.1f} " + ("m" if i == 0 else "l") for i, (px, py) in enumerate(pts_s))
            c_list.append("0.345 0.682 0.878 rg 0.05 0.15 0.25 RG 0.7 w " + p_s + " h B")

        # 3. Teratai Kuning 3 Kelopak (#FFF200)
        c_list.append("1 0.945 0 rg 0 0 0 RG 1.0 w")
        # Kelopak kiri & kanan
        for sgn in (-1.0, 1.0):
            c_list.append(
                f"{cx:.1f} {cy - r_luar*0.42:.1f} m "
                f"{cx + sgn*r_luar*0.56:.1f} {cy - r_luar*0.30:.1f} "
                f"{cx + sgn*r_luar*0.52:.1f} {cy + r_luar*0.18:.1f} "
                f"{cx + sgn*r_luar*0.34:.1f} {cy + r_luar*0.34:.1f} c "
                f"{cx + sgn*r_luar*0.18:.1f} {cy + r_luar*0.16:.1f} "
                f"{cx + sgn*r_luar*0.14:.1f} {cy - r_luar*0.12:.1f} "
                f"{cx:.1f} {cy - r_luar*0.42:.1f} c B"
            )
        # Kelopak tengah
        c_list.append(
            f"{cx:.1f} {cy - r_luar*0.44:.1f} m "
            f"{cx - r_luar*0.28:.1f} {cy - r_luar*0.10:.1f} "
            f"{cx - r_luar*0.22:.1f} {cy + r_luar*0.34:.1f} "
            f"{cx:.1f} {cy + r_luar*0.52:.1f} c "
            f"{cx + r_luar*0.22:.1f} {cy + r_luar*0.34:.1f} "
            f"{cx + r_luar*0.28:.1f} {cy - r_luar*0.10:.1f} "
            f"{cx:.1f} {cy - r_luar*0.44:.1f} c B"
        )

        # 4. Tugu Pahlawan Putih di Tengah
        c_list.append("1 1 1 rg 0 0 0 RG 1.1 w")
        c_list.append(
            f"{cx - r_luar*0.09:.1f} {cy - r_luar*0.32:.1f} m "
            f"{cx - r_luar*0.045:.1f} {cy + r_luar*0.64:.1f} l "
            f"{cx:.1f} {cy + r_luar*0.86:.1f} l "
            f"{cx + r_luar*0.045:.1f} {cy + r_luar*0.64:.1f} l "
            f"{cx + r_luar*0.09:.1f} {cy - r_luar*0.32:.1f} l h B"
        )
        # Garis vertikal relief tugu
        c_list.append(
            f"0.6 w {cx:.1f} {cy - r_luar*0.32:.1f} m {cx:.1f} {cy + r_luar*0.82:.1f} l S "
            f"{cx - r_luar*0.03:.1f} {cy - r_luar*0.32:.1f} m {cx - r_luar*0.015:.1f} {cy + r_luar*0.64:.1f} l S "
            f"{cx + r_luar*0.03:.1f} {cy - r_luar*0.32:.1f} m {cx + r_luar*0.015:.1f} {cy + r_luar*0.64:.1f} l S"
        )
        c_list.append("0 0 0 rg 0 0 0 RG")
        return c_list

    ring = ring or {}
    sampel_terbaru: list[dict[str, Any]] = ring.get("inferensi", []) or []
    perangkat_list: list[dict[str, Any]] = ring.get("perangkat", []) or []
    ota_list: list[dict[str, Any]] = ring.get("ota", []) or []
    az_info: dict[str, Any] = ring.get("azure", {}) or {}

    m = st["metadata"]
    p = st["penerimaan"]
    k = st["ketersediaan"]
    inf = st["inferensi_p3"]
    lat = st["latensi"]
    ota = st["ota"]
    uji = st["pembandingan_antarperangkat"]

    pages_cmds: list[list[str]] = []
    cmds: list[str] = []
    header_aktif = "LAPORAN PROYEK IoT5 - GAS SENSOR ARRAY (P3/D3)"
    y = 772.0

    def garis(target_cmds: list[str], y_pos: float, x1: float = 50.0, x2: float = 545.0) -> None:
        target_cmds.append(f"0.82 0.80 0.86 RG 0.7 w {x1:.1f} {y_pos:.1f} m {x2:.1f} {y_pos:.1f} l S 0 0 0 RG")

    def tutup_halaman(label_footer: str | None = None) -> None:
        nonlocal cmds
        hal = len(pages_cmds) + 1
        lbl = label_footer or f"Halaman {hal}  |  Laporan Otomatis Platform IoT5 Kelas 5C Kelompok 3 (Tenant: g03)"
        garis(cmds, 58.0)
        cmds.append("0.42 0.38 0.47 rg " + txt(50.0, 44.0, "F1", 8.0, lbl) + " 0 0 0 rg")
        pages_cmds.append(cmds)
        cmds = []

    def halaman_baru(subjudul: str | None = None) -> float:
        nonlocal cmds, header_aktif
        if subjudul:
            header_aktif = subjudul
        cmds = []
        if has_logo_its:
            cmds.append("q 18 0 0 18 50.0 793.5 cm /ImITS Do Q")
        if has_logo_dept:
            cmds.append("q 18 0 0 18 71.0 793.5 cm /ImDept Do Q")
        x_hdr = 94.0 if (has_logo_its or has_logo_dept) else 50.0
        cmds.append("0.486 0.078 0.267 rg " + txt(x_hdr, 798.5, "F2", 9.5, header_aktif) + " 0 0 0 rg")
        garis(cmds, 790.0)
        return 772.0

    def cek_halaman(butuh: float, subjudul: str | None = None) -> None:
        nonlocal y
        if y - butuh < 76.0:
            tutup_halaman()
            y = halaman_baru(subjudul or header_aktif)

    def judul_bab(teks: str) -> None:
        nonlocal y, header_aktif
        header_aktif = teks
        cek_halaman(46.0, teks)
        y -= 8.0
        cmds.append("0 0 0 rg " + txt_center(y, "F2", 12.0, teks))
        y -= 20.0

    def judul_subbab(teks: str) -> None:
        nonlocal y
        cek_halaman(30.0)
        y -= 4.0
        cmds.append("0 0 0 rg " + txt(60.0, y, "F2", 12.0, teks))
        y -= 17.0

    def tulis_paragraf(teks: str, indent: float = 60.0, target_w: float = 475.0, ukuran: float = 12.0, align: str = "justify") -> None:
        nonlocal y
        lebar_char = max(45, int(target_w / (ukuran * 0.44)))
        baris_list = textwrap.wrap(teks, width=lebar_char)
        for idx_b, baris in enumerate(baris_list):
            cek_halaman(18.0)
            if align == "center":
                cmds.append(txt_center(y, "F1", ukuran, baris))
            elif align == "justify" and idx_b < len(baris_list) - 1:
                n_sp = baris.count(" ")
                w_line = lebar_teks(baris, ukuran, bold=False)
                tw = max(0.0, min(10.0, (target_w - w_line) / n_sp)) if n_sp > 0 else 0.0
                cmds.append(f"BT /F1 {ukuran} Tf {tw:.3f} Tw 1 0 0 1 {indent:.1f} {y:.1f} Tm ({esc(baris)}) Tj 0 Tw ET")
            else:
                cmds.append(txt(indent, y, "F1", ukuran, baris))
            y -= 16.5
        y -= 5.0

    def tulis_poin(nomor_atau_simbol: str, teks: str) -> None:
        nonlocal y
        target_w = 455.0
        lebar_char = max(42, int(target_w / (12.0 * 0.44)))
        baris_list = textwrap.wrap(teks, width=lebar_char)
        for idx_b, baris in enumerate(baris_list):
            cek_halaman(18.0)
            if idx_b == 0:
                cmds.append(txt(64.0, y, "F2", 12.0, nomor_atau_simbol))
            if idx_b < len(baris_list) - 1:
                n_sp = baris.count(" ")
                w_line = lebar_teks(baris, 12.0, bold=False)
                tw = max(0.0, min(10.0, (target_w - w_line) / n_sp)) if n_sp > 0 else 0.0
                cmds.append(f"BT /F1 12.0 Tf {tw:.3f} Tw 1 0 0 1 82.0 {y:.1f} Tm ({esc(baris)}) Tj 0 Tw ET")
            else:
                cmds.append(txt(82.0, y, "F1", 12.0, baris))
            y -= 16.5
        y -= 3.0

    def gambar_tabel(headers: list[str], rows: list[list[object]], widths: list[float], font_sz: float = 8.2) -> None:
        nonlocal y
        x_start = 50.0
        total_w = sum(widths)
        pad_x = 5.0
        line_h = 11.0

        def gambar_header() -> None:
            nonlocal y
            hdr_h = 18.0
            cmds.append(f"0.486 0.078 0.267 rg {x_start:.1f} {y - hdr_h:.1f} {total_w:.1f} {hdr_h:.1f} re f")
            cx = x_start
            for h_txt, w_col in zip(headers, widths):
                cmds.append("1 1 1 rg " + txt(cx + pad_x, y - 12.5, "F2", font_sz, h_txt))
                cx += w_col
            cmds.append("0 0 0 rg")
            # Border header
            cmds.append(f"0.75 0.72 0.78 RG 0.6 w {x_start:.1f} {y - hdr_h:.1f} {total_w:.1f} {hdr_h:.1f} re S 0 0 0 RG")
            y -= hdr_h

        cek_halaman(38.0)
        gambar_header()

        for r_idx, row in enumerate(rows):
            wrapped_cells: list[list[str]] = []
            max_lines = 1
            for val, w_col in zip(row, widths):
                max_chars = max(6, int((w_col - 2 * pad_x) / (font_sz * 0.52)))
                lines = textwrap.wrap(str(val if val is not None else "-"), width=max_chars) or ["-"]
                wrapped_cells.append(lines)
                if len(lines) > max_lines:
                    max_lines = len(lines)
            row_h = max(16.0, max_lines * line_h + 6.0)
            if y - row_h < 76.0:
                tutup_halaman()
                y = halaman_baru(header_aktif)
                gambar_header()
            if r_idx % 2 == 1:
                cmds.append(f"0.98 0.96 0.98 rg {x_start:.1f} {y - row_h:.1f} {total_w:.1f} {row_h:.1f} re f 0 0 0 rg")
            cx = x_start
            for lines, w_col in zip(wrapped_cells, widths):
                for l_i, l_txt in enumerate(lines):
                    cmds.append(txt(cx + pad_x, y - 11.5 - l_i * line_h, "F1", font_sz, l_txt))
                cx += w_col
            # Grid cell borders
            cmds.append(f"0.82 0.80 0.86 RG 0.5 w {x_start:.1f} {y - row_h:.1f} {total_w:.1f} {row_h:.1f} re S")
            cx = x_start
            for w_col in widths[:-1]:
                cx += w_col
                cmds.append(f"{cx:.1f} {y:.1f} m {cx:.1f} {y - row_h:.1f} l S")
            cmds.append("0 0 0 RG")
            y -= row_h
        y -= 8.0

    # Cek aset logo resmi ITS & Departemen
    assets_dir = Path(__file__).resolve().parent / "assets"
    its_jpg_path = assets_dir / "logo_its_pdf.jpg"
    dept_jpg_path = assets_dir / "logo_dept_pdf.jpg"
    its_jpg_bytes = its_jpg_path.read_bytes() if its_jpg_path.exists() else b""
    dept_jpg_bytes = dept_jpg_path.read_bytes() if dept_jpg_path.exists() else b""
    has_logo_its = len(its_jpg_bytes) > 0
    has_logo_dept = len(dept_jpg_bytes) > 0

    # ==========================================================
    # HALAMAN SAMPUL (COVER PAGE - Sesuai Referensi ITS, Times New Roman 12pt)
    # ==========================================================
    cmds.append("0 0 0 rg")
    cmds.append(txt_center(748.0, "F2", 12.0, "LAPORAN AKHIR PROYEK SISTEM IoT5"))
    cmds.append(txt_center(728.0, "F2", 12.0, "GAS SENSOR ARRAY UNDER DYNAMIC GAS MIXTURES (P3/D3)"))
    cmds.append(txt_center(702.0, "F2", 12.0, "Platform Kelas 5C Kelompok 3 (Tenant: g03) & Mitra Edge Kelas 5A"))

    # Logo ITS Resmi dari aset (280x280 JPEG)
    if has_logo_its:
        cmds.append("q 180 0 0 180 207.5 430.0 cm /ImITS Do Q")
    else:
        cmds.extend(gambar_logo_its(297.5, 520.0, r_luar=88.0))

    cmds.append(txt_center(365.0, "F1", 12.0, "Oleh:"))
    anggota_cover = [
        ("Nailah Amanatuz Zahrah", "2042241125 - 5C"),
        ("Luthfiana Alzenayu Gyonina", "2042241117 - 5C"),
        ("Angelena Excel Nansiana", "2042241106 - 5A"),
        ("Erlysa Laylatul Khotimah", "2042241057 - 5A"),
    ]
    yc = 340.0
    for nm, nrp in anggota_cover:
        cmds.append(txt(155.0, yc, "F1", 12.0, nm))
        cmds.append(txt(350.0, yc, "F1", 12.0, nrp))
        yc -= 22.0

    cmds.append(txt_center(170.0, "F2", 12.0, "PRODI D4 TEKNOLOGI REKAYASA INSTRUMENTASI"))
    cmds.append(txt_center(152.0, "F2", 12.0, "DEPARTEMEN TEKNIK INSTRUMENTASI"))
    cmds.append(txt_center(134.0, "F2", 12.0, "FAKULTAS VOKASI"))
    cmds.append(txt_center(116.0, "F2", 12.0, "INSTITUT TEKNOLOGI SEPULUH NOPEMBER"))
    cmds.append(txt_center(98.0, "F2", 12.0, "2026"))
    pages_cmds.append(cmds)

    # ==========================================================
    # BAB I PENDAHULUAN
    # ==========================================================
    y = halaman_baru("BAB I PENDAHULUAN")
    judul_bab("BAB I PENDAHULUAN")

    judul_subbab("1.1 Latar Belakang")
    tulis_paragraf(
        "Pemantauan campuran gas dinamis seperti karbon monoksida (CO), metana (CH4), dan etilena (C2H4) pada "
        "lingkungan industri dan laboratorium memerlukan sistem Internet of Things (IoT) yang andal dari sisi "
        "perangkat edge hingga platform cloud. Dalam praktik rekayasa modern, engineer tidak hanya dituntut "
        "mampu mengakuisisi data sensor secara waktu nyata, tetapi juga mengotomatiskan pelaporan teknis langsung "
        "dari basis data agar hasil pengujian selalu akurat dan mutakhir tanpa penyusunan manual."
    )
    tulis_paragraf(
        "Pada proyek kolaborasi Kelas 5A dan Kelas 5C ini, node edge ESP32-S3 (Kelas 5A) melakukan pembacaan "
        "array sensor gas Figaro TGS dan inferensi konsentrasi gas lokal (Tugas P3/D3), lalu mengirimkan telemetri "
        "via MQTT QoS 1 terenkripsi TLS (HiveMQ Cloud port 8883) ke platform Kelas 5C (tenant g03). Platform 5C "
        "melakukan validasi skema JSON v1.0, deduplikasi pesan QoS 1, penyimpanan persisten SQLite beserta bridge "
        "ke Azure Cosmos DB, manajemen pembaruan firmware OTA, serta pembangkitan laporan PDF otomatis."
    )

    judul_subbab("1.2 Rumusan Masalah")
    tulis_poin("1.", "Bagaimana menerima dan memvalidasi telemetri campuran gas dinamis (CO, CH4, C2H4) dari node ESP32-S3 Kelas 5A secara waktu nyata dan aman?")
    tulis_poin("2.", "Bagaimana mencegah duplikasi data akibat pengiriman ulang MQTT QoS 1 serta mengisolasi payload yang tidak sesuai skema JSON v1.0?")
    tulis_poin("3.", "Bagaimana mendistribusikan pembaruan firmware Over-The-Air (OTA) via MQTT beserta pemantauan status dan deteksi kemandekan?")
    tulis_poin("4.", "Bagaimana menyajikan dasbor interaktif dan laporan PDF otomatis yang sepenuhnya mengikuti data aktual di basis data?")

    judul_subbab("1.3 Tujuan")
    tulis_poin("1.", "Membangun layanan ingestion MQTT TLS yang memvalidasi kontrak JSON v1.0 dan melakukan deduplikasi UNIQUE(device_id, msg_id).")
    tulis_poin("2.", "Menyimpan data telemetri inferensi, kesehatan board, status daring/luring, dan riwayat OTA pada SQLite serta Azure Cosmos DB.")
    tulis_poin("3.", "Menyediakan antarmuka dasbor real-time dengan visualisasi 3D plant reaktif serta kontrol kampanye OTA.")
    tulis_poin("4.", "Menghasilkan laporan PDF terstruktur otomatis yang memuat grafik, visualisasi plant, analisis statistik, dan track data.")

    judul_subbab("1.4 Batasan Masalah")
    tulis_poin("1.", "Lingkup tenant platform adalah g03 dengan perangkat utama g03-b01 untuk Dataset D3 (Gas Sensor Array Under Dynamic Gas Mixtures).")
    tulis_poin("2.", "Sampel yang ditandai synthetic=true atau di_luar_rentang=true tetap dicatat di basis data, namun dikecualikan dari statistik sampel bersih.")
    tulis_poin("3.", "Seluruh stempel waktu pada dasbor dan laporan dikonversi ke zona waktu lokal WIB (UTC+7).")

    # ==========================================================
    # BAB II DASAR TEORI
    # ==========================================================
    judul_bab("BAB II DASAR TEORI")

    judul_subbab("2.1 Komunikasi IoT MQTT QoS 1 & Enkripsi TLS")
    tulis_paragraf(
        "MQTT (Message Queuing Telemetry Transport) merupakan protokol publish-subscribe ringan yang sesuai untuk "
        "perangkat mikrokontroler seperti ESP32-S3. Pada tingkat Quality of Service (QoS) 1, broker menjamin pesan "
        "terkirim minimal satu kali (at-least-once) melalui mekanisme PUBACK. Koneksi ke HiveMQ Cloud diamankan "
        "menggunakan TLS pada port 8883 sehingga payload telemetri dan perintah OTA terlindungi selama transmisi."
    )

    judul_subbab("2.2 Validasi Skema JSON v1.0, Idempotensi, & Surat Mati")
    tulis_paragraf(
        "Karena QoS 1 berpotensi mengirim ulang pesan dengan identitas sama saat koneksi terputus atau perangkat reboot, "
        "sisi platform menerapkan kunci unik gabungan UNIQUE(device_id, msg_id) untuk membuang pesan duplikat secara "
        "idempoten. Pesan yang gagal memenuhi skema JSON v1.0 tidak dibuang diam-diam, melainkan disimpan ke tabel "
        "surat_mati beserta alasan penolakannya untuk keperluan audit dan penelusuran galat."
    )

    judul_subbab("2.3 Array Sensor Gas & Pembaruan Firmware OTA")
    tulis_paragraf(
        "Array sensor gas mendeteksi perubahan resistansi akibat paparan campuran gas CO, CH4, dan C2H4 secara "
        "dinamis, lalu model edge pada ESP32-S3 mengestimasi konsentrasi dalam satuan ppm. Untuk pemeliharaan "
        "jarak jauh, server OTA membagi biner firmware (.bin) menjadi potongan (chunk) berukuran tetap dan "
        "mengirimkannya melalui topik ota/offer dan ota/chunk lengkap dengan verifikasi hash SHA-256."
    )

    # ==========================================================
    # BAB III METODOLOGI PERANCANGAN
    # ==========================================================
    judul_bab("BAB III METODOLOGI PERANCANGAN")

    judul_subbab("3.1 Spesifikasi Topik MQTT & Kontrak Data (Tenant g03)")
    gambar_tabel(
        ["Subtopik MQTT", "Arah", "Fungsi Utama"],
        [
            ["iot5/g03/{dev}/telemetry/inference", "5A -> 5C", "Hasil inferensi konsentrasi CO, CH4, C2H4 (ppm) & latensi (us)"],
            ["iot5/g03/{dev}/telemetry/health", "5A -> 5C", "Kesehatan board ESP32-S3 (heap bebas, RSSI Wi-Fi, reconnect, slot)"],
            ["iot5/g03/{dev}/telemetry/raw", "5A -> 5C", "Pembacaan mentah ADC & resistansi sensor (kOhm)"],
            ["iot5/g03/{dev}/state/online", "5A -> 5C", "Status Daring/Luring (LWT), alasan, dan versi firmware aktif"],
            ["iot5/g03/{dev}/ota/offer & chunk", "5C -> 5A", "Distribusi manifest firmware (.bin), SHA-256, dan potongan data"],
            ["iot5/g03/{dev}/ota/status", "5A -> 5C", "Laporan kemajuan OTA (OFFERED, DOWNLOADING, CONFIRMED, FAILED)"],
        ],
        [185.0, 65.0, 245.0],
        font_sz=8.0,
    )

    judul_subbab("3.2 Diagram Alur Data End-to-End (Pipeline Platform)")
    cek_halaman(88.0)
    bx, by, bw, bh = 50.0, y - 54.0, 495.0, 48.0
    cmds.append(f"0.98 0.96 0.98 rg {bx:.1f} {by:.1f} {bw:.1f} {bh:.1f} re f 0.82 0.80 0.86 RG 0.8 w {bx:.1f} {by:.1f} {bw:.1f} {bh:.1f} re S 0 0 0 RG")
    blok = [
        ("1. ESP32-S3 (5A)", "Sensor + Inferensi"),
        ("2. HiveMQ TLS", "Broker Port 8883"),
        ("3. Ingestion 5C", "Validasi + Dedupe"),
        ("4. SQLite & Cloud", "DB + Cosmos DB"),
        ("5. Dasbor & PDF", "Live UI + Laporan"),
    ]
    for b_i, (b_jdl, b_sub) in enumerate(blok):
        rx = bx + 8.0 + b_i * 97.0
        ry = by + 9.0
        cmds.append(f"0.486 0.078 0.267 rg {rx:.1f} {ry:.1f} 86.0 30.0 re f")
        cmds.append("1 1 1 rg " + txt(rx + 5.0, ry + 18.0, "F2", 7.3, b_jdl))
        cmds.append("0.98 0.85 0.91 rg " + txt(rx + 5.0, ry + 7.0, "F1", 6.8, b_sub))
        if b_i < 4:
            ax = rx + 88.0
            ay = ry + 15.0
            cmds.append(f"0.486 0.078 0.267 RG 1.2 w {ax:.1f} {ay:.1f} m {ax + 7.0:.1f} {ay:.1f} l S")
    cmds.append("0 0 0 rg 0 0 0 RG")
    y = by - 12.0

    # ==========================================================
    # BAB IV HASIL DAN PEMBAHASAN (100% DATA AKTUAL SQLITE)
    # ==========================================================
    judul_bab("BAB IV HASIL DAN PEMBAHASAN")

    judul_subbab("4.1 Kesehatan Penerimaan Platform (D5 - MQTT Ingestion)")
    gambar_tabel(
        ["Metrik Penerimaan", "Jumlah / Nilai", "Keterangan Teknis"],
        [
            ["Pesan Diterima Sah", f"{p['diterima']} pesan", "Lolos validasi skema JSON v1.0 & tersimpan di SQLite"],
            ["Ditolak (Surat Mati)", f"{p['ditolak']} pesan", f"Proporsi penolakan {p['laju_penolakan_persen']}% (tersimpan di surat_mati)"],
            ["Duplikat QoS 1 Dibuang", f"{p['duplikat']} pesan", "Dicegah otomatis oleh konstrain UNIQUE(device_id, msg_id)"],
        ],
        [150.0, 110.0, 235.0],
    )

    judul_subbab("4.2 Ketersediaan & Status Perangkat (D1 & D2)")
    dev_rows = [
        [
            dv.get("device_id", "-"),
            f"{dv.get('status_online', '-')} ({dv.get('alasan_online', '-')})",
            dv.get("fw_version_telemetri") or "-",
            dv.get("slot_aktif") or "-",
            ke_wib(dv.get("terakhir_dilihat")),
        ]
        for dv in perangkat_list[:6]
    ] or [["-", "Belum ada perangkat", "-", "-", "-"]]
    gambar_tabel(
        ["Device ID", "Status (Alasan)", "FW Telemetri", "Slot", "Terakhir Dilihat (WIB)"],
        dev_rows,
        [80.0, 125.0, 75.0, 45.0, 170.0],
    )
    tulis_paragraf(
        f"Proporsi waktu daring tercatat sebesar {k['proporsi_daring']} dengan {k['episode_luring']} episode luring "
        f"(total durasi luring {k['durasi_luring_total_detik']} detik)."
    )

    judul_subbab("4.3 Sebaran Konsentrasi Gas Hasil Inferensi P3/D3 (ppm)")
    gambar_tabel(
        ["Jenis Gas", "Min", "Q1", "Median", "Q3", "Maks", "IQR"],
        [
            ["CO (Karbon Monoksida)", inf["co_ppm"]["min"], inf["co_ppm"]["q1"], inf["co_ppm"]["median"], inf["co_ppm"]["q3"], inf["co_ppm"]["maks"], inf["co_ppm"]["iqr"]],
            ["CH4 (Metana)", inf["methane_ppm"]["min"], inf["methane_ppm"]["q1"], inf["methane_ppm"]["median"], inf["methane_ppm"]["q3"], inf["methane_ppm"]["maks"], inf["methane_ppm"]["iqr"]],
            ["C2H4 (Etilena)", inf["ethylene_ppm"]["min"], inf["ethylene_ppm"]["q1"], inf["ethylene_ppm"]["median"], inf["ethylene_ppm"]["q3"], inf["ethylene_ppm"]["maks"], inf["ethylene_ppm"]["iqr"]],
        ],
        [135.0, 60.0, 60.0, 60.0, 60.0, 60.0, 60.0],
    )

    # GAMBAR 1: GRAFIK TREN GAS + KETERANGAN OTOMATIS
    judul_subbab("4.4 Gambar 1. Grafik Tren Konsentrasi Gas P3/D3 (CO, CH4, C2H4)")
    cek_halaman(165.0)
    chart_x, chart_y, chart_w, chart_h = 50.0, y - 126.0, 495.0, 118.0
    cmds.append(f"0.98 0.97 0.99 rg {chart_x:.1f} {chart_y:.1f} {chart_w:.1f} {chart_h:.1f} re f")
    cmds.append(f"0.82 0.80 0.86 RG 0.8 w {chart_x:.1f} {chart_y:.1f} {chart_w:.1f} {chart_h:.1f} re S")

    bersih = [r for r in sampel_terbaru if not r.get("synthetic") and not r.get("di_luar_rentang")]
    bersih_kron = list(reversed(bersih))
    if len(bersih_kron) >= 2:
        co_vals = [float(r["co_ppm"] or 0.0) for r in bersih_kron]
        ch_vals = [float(r["methane_ppm"] or 0.0) for r in bersih_kron]
        et_vals = [float(r["ethylene_ppm"] or 0.0) for r in bersih_kron]
        max_y = max(10.0, max(co_vals), max(ch_vals), max(et_vals))

        cmds.append("0.42 0.38 0.47 rg " + txt(chart_x + 10.0, chart_y + chart_h - 13.0, "F1", 8.0, f"Tren Sampel Bersih ({len(bersih_kron)} titik terakhir) - Skala Maks: {max_y:.1f} ppm"))
        cmds.append("0.651 0.078 0.302 rg " + txt(chart_x + 340.0, chart_y + chart_h - 13.0, "F2", 8.0, "CO"))
        cmds.append("0.145 0.388 0.922 rg " + txt(chart_x + 380.0, chart_y + chart_h - 13.0, "F2", 8.0, "CH4"))
        cmds.append("0.020 0.588 0.412 rg " + txt(chart_x + 425.0, chart_y + chart_h - 13.0, "F2", 8.0, "C2H4"))
        cmds.append("0 0 0 rg")

        pad_x, pad_b, pad_t = 14.0, 12.0, 22.0
        plot_w = chart_w - 2 * pad_x
        plot_h = chart_h - pad_b - pad_t
        for frac in (0.25, 0.5, 0.75):
            gy = chart_y + pad_b + frac * plot_h
            cmds.append(f"0.90 0.88 0.92 RG 0.5 w {chart_x + pad_x:.1f} {gy:.1f} m {chart_x + chart_w - pad_x:.1f} {gy:.1f} l S")

        def gambar_seri(vals: list[float], rgb: str) -> None:
            pts = []
            n_v = len(vals)
            for idx_v, val in enumerate(vals):
                px = chart_x + pad_x + (idx_v / max(n_v - 1, 1)) * plot_w
                py = chart_y + pad_b + (val / max_y) * plot_h
                pts.append(f"{px:.1f} {py:.1f} " + ("m" if idx_v == 0 else "l"))
            cmds.append(f"{rgb} RG 1.5 w " + " ".join(pts) + " S 0 0 0 RG")

        gambar_seri(co_vals, "0.651 0.078 0.302")
        gambar_seri(ch_vals, "0.145 0.388 0.922")
        gambar_seri(et_vals, "0.020 0.588 0.412")
        ket_gbr1 = (
            f"Gambar 1. Grafik tren konsentrasi gas dari {len(bersih_kron)} sampel bersih. "
            f"Terlihat fluktuasi dominan pada gas CO hingga puncak {max(co_vals):.2f} ppm (median keseluruhan {inf['co_ppm']['median']} ppm), "
            f"sementara CH4 berada di kisaran 0-{max(ch_vals):.2f} ppm dan C2H4 mencapai puncak {max(et_vals):.2f} ppm."
        )
    else:
        cmds.append("0.42 0.38 0.47 rg " + txt(chart_x + 145.0, chart_y + 52.0, "F1", 9.0, "Belum cukup titik bersih untuk grafik tren.") + " 0 0 0 rg")
        ket_gbr1 = "Gambar 1. Grafik belum dapat menampilkan kurva tren karena jumlah sampel bersih masih kurang dari 2 titik."
    y = chart_y - 14.0
    tulis_paragraf(ket_gbr1, indent=60.0, target_w=475.0, ukuran=10.5, align="center")

    # GAMBAR 2: VISUALISASI PLANT 3D GAS SENSOR ARRAY + KETERANGAN OTOMATIS
    judul_subbab("4.5 Gambar 2. Visualisasi Plant 3D Gas Sensor Array (Status Aktual)")
    cek_halaman(185.0)
    px0, py0, pw0, ph0 = 50.0, y - 140.0, 495.0, 132.0
    cmds.append(f"0.42 0.055 0.22 rg {px0:.1f} {py0:.1f} {pw0:.1f} {ph0:.1f} re f")

    # Helper elips PDF (4 kurva Bezier)
    def pdf_elips(ex: float, ey: float, rx: float, ry: float, mode: str = "B") -> str:
        kx = rx * 0.5522847
        ky = ry * 0.5522847
        return (
            f"{ex + rx:.1f} {ey:.1f} m "
            f"{ex + rx:.1f} {ey + ky:.1f} {ex + kx:.1f} {ey + ry:.1f} {ex:.1f} {ey + ry:.1f} c "
            f"{ex - kx:.1f} {ey + ry:.1f} {ex - rx:.1f} {ey + ky:.1f} {ex - rx:.1f} {ey:.1f} c "
            f"{ex - rx:.1f} {ey - ky:.1f} {ex - kx:.1f} {ey - ry:.1f} {ex:.1f} {ey - ry:.1f} c "
            f"{ex + kx:.1f} {ey - ry:.1f} {ex + rx:.1f} {ey - ky:.1f} {ex + rx:.1f} {ey:.1f} c {mode}"
        )

    latest_inf = sampel_terbaru[0] if sampel_terbaru else None
    dev_utama = perangkat_list[0] if perangkat_list else {}
    co_num = float(latest_inf["co_ppm"]) if latest_inf and latest_inf.get("co_ppm") is not None else 0.0
    co_last = f"{latest_inf['co_ppm']}" if latest_inf and latest_inf.get("co_ppm") is not None else "-"
    ch_last = f"{latest_inf['methane_ppm']}" if latest_inf and latest_inf.get("methane_ppm") is not None else "0.0"
    et_last = f"{latest_inf['ethylene_ppm']}" if latest_inf and latest_inf.get("ethylene_ppm") is not None else "-"
    is_on = (dev_utama.get("status_online") == "online")
    glow_rgb = "0.98 0.44 0.52" if co_num > 200 else ("0.98 0.75 0.14" if co_num > 80 else "0.20 0.83 0.60")

    cx_p, cy_p = px0 + 112.0, py0 + 40.0
    # Bayangan lantai
    cmds.append("0.18 0.02 0.09 rg " + pdf_elips(cx_p, cy_p - 26.0, 68.0, 12.0, "f"))
    # Base 3D Isometrik
    cmds.append(f"0.98 0.88 0.94 rg 1 1 1 RG 0.9 w {cx_p:.1f} {cy_p + 18:.1f} m {cx_p + 66:.1f} {cy_p - 4:.1f} l {cx_p:.1f} {cy_p - 26:.1f} l {cx_p - 66:.1f} {cy_p - 4:.1f} l h B")
    cmds.append(f"0.92 0.58 0.74 rg 1 1 1 RG 0.6 w {cx_p - 66:.1f} {cy_p - 4:.1f} m {cx_p:.1f} {cy_p - 26:.1f} l {cx_p:.1f} {cy_p - 36:.1f} l {cx_p - 66:.1f} {cy_p - 14:.1f} l h B")
    cmds.append(f"0.32 0.04 0.15 rg 0.7 0.4 0.55 RG 0.6 w {cx_p + 66:.1f} {cy_p - 4:.1f} m {cx_p:.1f} {cy_p - 26:.1f} l {cx_p:.1f} {cy_p - 36:.1f} l {cx_p + 66:.1f} {cy_p - 14:.1f} l h B")
    # Modul ESP32-S3 + LED Status
    cmds.append(f"0.20 0.25 0.33 rg 0.88 0.91 0.95 RG 0.7 w {cx_p - 44:.1f} {cy_p - 4:.1f} m {cx_p - 26:.1f} {cy_p + 2:.1f} l {cx_p - 14:.1f} {cy_p - 3:.1f} l {cx_p - 32:.1f} {cy_p - 9:.1f} l h B")
    cmds.append(("0.29 0.87 0.50 rg " if is_on else "0.97 0.44 0.44 rg ") + pdf_elips(cx_p - 25.0, cy_p - 9.5, 2.5, 2.5, "f"))
    # Pipa Inlet & Outlet + Panah
    cmds.append(f"0.98 0.80 0.90 RG 2.6 w {cx_p - 86:.1f} {cy_p + 10:.1f} m {cx_p - 38:.1f} {cy_p + 10:.1f} l S {cx_p + 38:.1f} {cy_p + 10:.1f} m {cx_p + 86:.1f} {cy_p + 10:.1f} l S")
    cmds.append(f"1 1 1 rg {cx_p - 44:.1f} {cy_p + 14:.1f} m {cx_p - 37:.1f} {cy_p + 10:.1f} l {cx_p - 44:.1f} {cy_p + 6:.1f} l h f")
    cmds.append(f"0.98 0.80 0.90 rg {cx_p + 79:.1f} {cy_p + 14:.1f} m {cx_p + 86:.1f} {cy_p + 10:.1f} l {cx_p + 79:.1f} {cy_p + 6:.1f} l h f")
    # 4 Silinder Sensor Figaro TGS + Glow Pemanas
    for sx_off, sy_off in ((-18.0, 8.0), (-4.0, 14.0), (10.0, 8.0), (-4.0, 0.0)):
        cmds.append(f"0.90 0.93 0.96 rg 0.58 0.64 0.72 RG 0.6 w {cx_p + sx_off:.1f} {cy_p + sy_off:.1f} 9.0 19.0 re B")
        cmds.append(f"{glow_rgb} rg " + pdf_elips(cx_p + sx_off + 4.5, cy_p + sy_off + 19.0, 4.5, 1.8, "f"))
    # Kubah Kaca Chamber 3D
    cmds.append("1 1 1 RG 1.0 w " + pdf_elips(cx_p, cy_p + 4.0, 36.0, 11.0, "S"))
    cmds.append(f"1 1 1 RG 1.0 w {cx_p - 36:.1f} {cy_p + 4:.1f} m {cx_p - 36:.1f} {cy_p + 42:.1f} l S {cx_p + 36:.1f} {cy_p + 4:.1f} m {cx_p + 36:.1f} {cy_p + 42:.1f} l S")
    cmds.append("1 1 1 RG 1.1 w " + pdf_elips(cx_p, cy_p + 42.0, 36.0, 11.0, "S"))
    cmds.append(f"1 1 1 RG 2.0 w {cx_p - 27:.1f} {cy_p + 12:.1f} m {cx_p - 27:.1f} {cy_p + 36:.1f} l S 0 0 0 RG")
    # Molekul Gas Mengambang (CO, CH4, C2H4)
    cmds.append("0.99 0.64 0.69 rg " + pdf_elips(cx_p - 26.0, cy_p + 64.0, 4.5, 4.5, "f"))
    cmds.append("1 1 1 rg " + pdf_elips(cx_p, cy_p + 72.0, 5.2, 5.2, "f"))
    cmds.append("0.98 0.66 0.83 rg " + pdf_elips(cx_p + 26.0, cy_p + 63.0, 4.2, 4.2, "f"))
    cmds.append("1 1 1 rg " + txt(cx_p - 34.0, cy_p + 71.0, "F2", 7.2, "CO") + " " + txt(cx_p - 7.0, cy_p + 79.0, "F2", 7.2, "CH4") + " " + txt(cx_p + 17.0, cy_p + 70.0, "F2", 7.2, "C2H4"))

    # Keterangan Teknis Rapi di Kanan (tanpa terpotong!)
    tx_r = px0 + 224.0
    cmds.append("1 1 1 rg " + txt(tx_r, py0 + 104.0, "F2", 10.5, "Plant 3D Gas Sensor Array (ESP32-S3 + 4x TGS)"))
    cmds.append("0.98 0.85 0.91 rg " + txt(tx_r, py0 + 84.0, "F1", 9.0, f"Perangkat: {dev_utama.get('device_id', 'g03-b01')}  |  Status: {dev_utama.get('status_online', '-')}  |  FW: {dev_utama.get('fw_version_telemetri', '-')}"))
    cmds.append("1 1 1 rg " + txt(tx_r, py0 + 64.0, "F2", 9.5, f"CO: {co_last} ppm   |   CH4: {ch_last} ppm"))
    cmds.append("1 1 1 rg " + txt(tx_r, py0 + 47.0, "F2", 9.5, f"C2H4: {et_last} ppm"))
    cmds.append("0.98 0.85 0.91 rg " + txt(tx_r, py0 + 24.0, "F1", 8.5, f"Pembaruan: {ke_wib(latest_inf.get('ts_efektif')) if latest_inf else '-'}"))
    cmds.append("0 0 0 rg")
    y = py0 - 14.0
    tulis_paragraf(
        f"Gambar 2. Representasi plant 3D chamber sensor gas dan modul ESP32-S3 pada status terakhir. "
        f"Perangkat {dev_utama.get('device_id', 'g03-b01')} berada dalam status {dev_utama.get('status_online', '-')} "
        f"dengan firmware versi {dev_utama.get('fw_version_telemetri', '-')} dan membaca konsentrasi terakhir "
        f"CO {co_last} ppm, CH4 {ch_last} ppm, serta C2H4 {et_last} ppm.",
        indent=60.0, target_w=475.0, ukuran=10.5, align="center",
    )

    judul_subbab("4.6 Kelatenan, Kampanye OTA (D4), & Uji Mann-Whitney U")
    gambar_tabel(
        ["Parameter Evaluasi", "Hasil Terukur", "Keterangan"],
        [
            ["Kelatenan Ujung-ke-Ujung", f"Median {lat['median_ms']} ms | p95 {lat['p95_ms']} ms", f"Maksimum terukur {lat['maks_ms']} ms"],
            ["Kampanye OTA (D4)", f"Total {ota['total_kampanye']} (CONFIRMED {ota['confirmed']}, FAILED {ota['failed']})", f"ROLLED_BACK: {ota['rolled_back']}"],
            ["Uji Mann-Whitney U (CO)", f"m = {uji['jumlah_pembandingan']} | p = {uji['p_value']} | r = {uji['ukuran_efek_r']}", f"Interval Kepercayaan 95%: [{uji['ci95_bawah']}, {uji['ci95_atas']}]"],
        ],
        [155.0, 175.0, 165.0],
    )

    judul_subbab("4.7 Pembahasan Otomatis Berdasarkan Data Aktual")
    status_val = "sangat baik tanpa kesalahan skema (0% penolakan)" if float(p["laju_penolakan_persen"] or 0) == 0.0 else f"mencatat {p['ditolak']} penolakan skema ({p['laju_penolakan_persen']}%) di surat_mati"
    tulis_poin("1.", f"Integritas Komunikasi: Dari {p['diterima']} pesan sah yang masuk, kontrak JSON v1.0 berjalan {status_val} dan deduplikasi berhasil menyaring {p['duplikat']} duplikat QoS 1.")
    tulis_poin("2.", f"Karakteristik Gas Campuran (P3/D3): Dari {m['baris_dipakai']} sampel bersih, CO mendominasi dengan rentang {inf['co_ppm']['min']}-{inf['co_ppm']['maks']} ppm (median {inf['co_ppm']['median']} ppm), diikuti C2H4 ({inf['ethylene_ppm']['min']}-{inf['ethylene_ppm']['maks']} ppm) dan CH4 ({inf['methane_ppm']['min']}-{inf['methane_ppm']['maks']} ppm).")
    tulis_poin("3.", f"Ketersediaan & OTA: Perangkat mencapai ketersediaan {k['proporsi_daring']} dengan {ota['total_kampanye']} riwayat kampanye OTA yang tercatat oleh platform.")

    tutup_halaman()

    # ==========================================================
    # BAB V PENUTUP
    # ==========================================================
    y = halaman_baru("BAB V PENUTUP")
    judul_bab("BAB V PENUTUP")

    judul_subbab("5.1 Kesimpulan")
    tulis_poin("1.", f"Platform IoT5 Kelas 5C (tenant g03) berhasil terintegrasi secara real-time dengan node ESP32-S3 Kelas 5A melalui HiveMQ Cloud TLS (port 8883) dan pencadangan otomatis ke Azure Cosmos DB.")
    tulis_poin("2.", f"Sistem berhasil memvalidasi {p['diterima']} pesan sah (laju penolakan {p['laju_penolakan_persen']}%), menyaring {p['duplikat']} duplikat QoS 1, dan mengumpulkan {m['baris_dipakai']} sampel inferensi bersih.")
    tulis_poin("3.", "Dasbor pemantauan waktu nyata, visualisasi 3D reaktif, manajemen OTA via MQTT, dan laporan PDF otomatis telah berfungsi penuh mengikuti kondisi data terkini.")

    judul_subbab("5.2 Saran")
    tulis_poin("1.", "Pastikan koneksi Wi-Fi pada node ESP32-S3 stabil saat menjalankan kampanye OTA serta gunakan jeda pengiriman chunk >= 50 ms agar penulisan memori flash berjalan lancar.")
    tulis_poin("2.", "Gunakan filter rentang waktu di dasbor sebelum menekan Unduh PDF apabila ingin mencetak laporan khusus untuk sesi pengujian tertentu.")

    tutup_halaman()

    # ==========================================================
    # LAMPIRAN: TRACK DATA TELEMETRI DITERIMA (WIB)
    # ==========================================================
    if sampel_terbaru:
        y = halaman_baru("LAMPIRAN - TRACK DATA TELEMETRI DITERIMA (WIB)")
        judul_bab(f"LAMPIRAN. TRACK DATA TELEMETRI DITERIMA ({len(sampel_terbaru)} BARIS)")
        track_rows = [
            [
                ke_wib(r.get("ts_efektif")),
                r.get("device_id", "-"),
                r.get("mode", "-"),
                "ya" if r.get("synthetic") else "tidak",
                "-" if r.get("co_ppm") is None else f"{r['co_ppm']}",
                "-" if r.get("methane_ppm") is None else f"{r['methane_ppm']}",
                "-" if r.get("ethylene_ppm") is None else f"{r['ethylene_ppm']}",
                r.get("latensi_inferensi_us", "-"),
            ]
            for r in sampel_terbaru
        ]
        gambar_tabel(
            ["Waktu (WIB)", "Device", "Mode", "Synth", "CO (ppm)", "CH4", "C2H4", "Lat (us)"],
            track_rows,
            [125.0, 55.0, 48.0, 40.0, 62.0, 55.0, 55.0, 55.0],
            font_sz=7.8,
        )
        tutup_halaman()

    # Rakit PDF multi-halaman (+ Image XObject Logo ITS & Departemen)
    n_pages = len(pages_cmds)
    page_ids = [3 + i * 2 for i in range(n_pages)]
    font_f1_id = 3 + n_pages * 2
    font_f2_id = font_f1_id + 1
    next_id = font_f2_id + 1
    im_its_id = next_id if has_logo_its else None
    if im_its_id:
        next_id += 1
    im_dept_id = next_id if has_logo_dept else None

    xobj_entries = []
    if im_its_id:
        xobj_entries.append(f"/ImITS {im_its_id} 0 R")
    if im_dept_id:
        xobj_entries.append(f"/ImDept {im_dept_id} 0 R")
    xobj_str = f" /XObject << {' '.join(xobj_entries)} >>" if xobj_entries else ""

    objs: list[bytes] = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        f"2 0 obj\n<< /Type /Pages /Kids [{' '.join(f'{pid} 0 R' for pid in page_ids)}] /Count {n_pages} >>\nendobj\n".encode("ascii"),
    ]
    for i, pc in enumerate(pages_cmds):
        pid = page_ids[i]
        cid = pid + 1
        stream = "\n".join(pc).encode("latin-1", errors="replace")
        objs.append(
            f"{pid} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {cid} 0 R /Resources << /Font << /F1 {font_f1_id} 0 R /F2 {font_f2_id} 0 R >>{xobj_str} >> >>\nendobj\n".encode("ascii")
        )
        objs.append(
            f"{cid} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n"
        )
    objs.append(f"{font_f1_id} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>\nendobj\n".encode("ascii"))
    objs.append(f"{font_f2_id} 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold >>\nendobj\n".encode("ascii"))
    if im_its_id:
        objs.append(
            f"{im_its_id} 0 obj\n<< /Type /XObject /Subtype /Image /Width 280 /Height 280 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(its_jpg_bytes)} >>\nstream\n".encode("ascii")
            + its_jpg_bytes
            + b"\nendstream\nendobj\n"
        )
    if im_dept_id:
        objs.append(
            f"{im_dept_id} 0 obj\n<< /Type /XObject /Subtype /Image /Width 200 /Height 200 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(dept_jpg_bytes)} >>\nstream\n".encode("ascii")
            + dept_jpg_bytes
            + b"\nendstream\nendobj\n"
        )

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


def ambil_ringkasan(path_db: Path, menit: int = 60, batas_mandek_s: int = 300, limit_inf: int = 50) -> dict[str, Any]:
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

    conn = sqlite3.connect(str(path_db), timeout=10.0)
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

        # D3: Deret waktu inferensi dengan filter rentang waktu presisi (UTC), urut terbaru masuk
        semua_inf = conn.execute(
            """
            SELECT ts_efektif, device_id, mode, synthetic, di_luar_rentang,
                   co_ppm, methane_ppm, ethylene_ppm, latensi_inferensi_us
            FROM telemetri_inferensi
            ORDER BY id DESC LIMIT 5000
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
                if limit_inf > 0 and len(inf_rows) >= limit_inf:
                    break
        else:
            inf_rows = semua_inf[:limit_inf] if limit_inf > 0 else semua_inf

        # D4: Gabungkan status terakhir dari perangkat (ota_status_riwayat) & kampanye server (ota_kampanye)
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
        seen_campaigns: set[str] = set()
        for r in ota_rows:
            d = dict(r)
            seen_campaigns.add(d["campaign_id"])
            try:
                t_st = dt.datetime.strptime(d["ts_terima"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
                lama = int((sekarang - t_st).total_seconds())
            except ValueError:
                lama = 0
            d["lama_detik"] = max(lama, 0)
            d["mandek"] = d["state"] in ("DOWNLOADING", "VERIFYING", "SELF_TEST") and lama > batas_mandek_s
            ota_list.append(d)

        for kr in conn.execute("SELECT campaign_id, device_id, status_akhir, mulai_pada FROM ota_kampanye ORDER BY mulai_pada DESC LIMIT 10"):
            if kr["campaign_id"] not in seen_campaigns:
                ck_sent = OTA_PROGRES["terkirim"] if OTA_PROGRES.get("campaign_id") == kr["campaign_id"] else None
                ck_tot = OTA_PROGRES["total"] if OTA_PROGRES.get("campaign_id") == kr["campaign_id"] else None
                ota_list.append({
                    "device_id": kr["device_id"],
                    "campaign_id": kr["campaign_id"],
                    "state": kr["status_akhir"],
                    "chunk_diterima": ck_sent,
                    "chunk_total": ck_tot,
                    "ts_terima": kr["mulai_pada"],
                    "lama_detik": 0,
                    "mandek": False,
                })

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
            "ota_progres": dict(OTA_PROGRES),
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
                    conn = sqlite3.connect(str(path_db), timeout=10.0)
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

                def _update_prog(terkirim: int, total: int, pesan: str) -> None:
                    OTA_PROGRES.update({
                        "aktif": terkirim < total,
                        "campaign_id": campaign,
                        "device_id": device,
                        "terkirim": terkirim,
                        "total": total,
                        "pesan": pesan,
                    })

                def _run_ota() -> None:
                    c = sqlite3.connect(str(path_db), timeout=10.0)
                    OTA_PROGRES.update({
                        "aktif": True,
                        "campaign_id": campaign,
                        "device_id": device,
                        "terkirim": 0,
                        "total": 0,
                        "pesan": "Menghubungkan ke broker MQTT...",
                    })
                    try:
                        jalankan_kampanye_mqtt(c, host, port, tenant, device, campaign, kode, laju, progress_cb=_update_prog)
                        OTA_PROGRES["aktif"] = False
                        OTA_PROGRES["pesan"] = f"Selesai dikirim ({OTA_PROGRES['terkirim']}/{OTA_PROGRES['total']} potongan)"
                    except Exception as exc:
                        print(f"[OTA-SERVER] Galat kampanye {campaign}: {exc}", flush=True)
                        OTA_PROGRES["aktif"] = False
                        OTA_PROGRES["pesan"] = f"Gagal: {str(exc)[:80]}"
                        c.execute(
                            "UPDATE ota_kampanye SET status_akhir='FAILED', alasan_gagal=? WHERE campaign_id=?",
                            (str(exc)[:120], campaign),
                        )
                        c.commit()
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
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/api/laporan-pdf":
                qs = parse_qs(parsed.query)
                menit_pdf = int(qs.get("menit", ["0"])[0])
                sekarang_utc = dt.datetime.now(dt.timezone.utc)
                awal_pdf = (
                    (sekarang_utc - dt.timedelta(minutes=menit_pdf)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if menit_pdf > 0
                    else "2026-01-01T00:00:00Z"
                )
                akhir_pdf = "2027-12-31T23:59:59Z"
                st = hitung_statistik(path_db, hasil_dir / "dat", awal_pdf, akhir_pdf)
                ring = ambil_ringkasan(path_db, menit=menit_pdf, limit_inf=0)
                pdf_bytes = _buat_pdf_sederhana(st, ring)
                nama_dl = f"laporan_iot5_5c_g03_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Content-Disposition", f'attachment; filename="{nama_dl}"')
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self.send_header("Connection", "close")
                self.end_headers()
                for off in range(0, len(pdf_bytes), 32768):
                    self.wfile.write(pdf_bytes[off : off + 32768])
                self.wfile.flush()
                self.close_connection = True
                return

            if parsed.path in (
                "/assets/logo_its.png",
                "/assets/logo_dept.png",
                "/assets/foto_nailah.jpg",
                "/assets/foto_luthfiana.jpg",
                "/assets/foto_angelena.jpg",
                "/assets/foto_erlysa.jpg",
            ):
                asset_file = Path(__file__).resolve().parent / "assets" / Path(parsed.path).name
                if asset_file.exists():
                    img_bytes = asset_file.read_bytes()
                    ctype = "image/jpeg" if asset_file.suffix.lower() == ".jpg" else "image/png"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.send_header("Content-Length", str(len(img_bytes)))
                    self.end_headers()
                    self.wfile.write(img_bytes)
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
