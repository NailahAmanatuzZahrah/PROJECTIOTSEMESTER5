#!/usr/bin/env bash
# Satu perintah untuk seluruh rantai laporan otomatis Kelas 5C Kelompok 3 (Bagian 12 & Listing D.8).
# Pemakaian: ./jalankan.sh <awal> <akhir> [waktu_bangkit_tetap]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -n "${IOT5_PYTHON:-}" ]; then
  PY_BIN="$IOT5_PYTHON"
elif [ -x "$ROOT_DIR/.venv/Scripts/python.exe" ]; then
  PY_BIN="$ROOT_DIR/.venv/Scripts/python.exe"
elif [ -x "$ROOT_DIR/.venv/bin/python" ]; then
  PY_BIN="$ROOT_DIR/.venv/bin/python"
else
  PY_BIN="python3"
fi

AWAL="${1:?periode awal wajib diisi, mis. 2026-12-17T00:00:00Z}"
AKHIR="${2:?periode akhir wajib diisi, mis. 2026-12-17T23:59:59Z}"
WAKTU_TETAP="${3:-}"

KERJA="$(mktemp -d)"
trap 'rm -rf "$KERJA"' EXIT

mkdir -p "$ROOT_DIR/hasil/dat" "$ROOT_DIR/hasil/gbr"
cd "$SCRIPT_DIR"

# 1 & 2. Kueri & Agregasi -> hasil/dat/*.dat
"$PY_BIN" tools/agregasi.py --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/dat"

# 3. Statistik -> hasil/stat.json + .sha256
if [ -n "$WAKTU_TETAP" ]; then
  "$PY_BIN" tools/statistik.py --masukan "$ROOT_DIR/hasil/dat" --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/stat.json" --waktu-bangkit "$WAKTU_TETAP"
else
  "$PY_BIN" tools/statistik.py --masukan "$ROOT_DIR/hasil/dat" --awal "$AWAL" --akhir "$AKHIR" --keluar "$ROOT_DIR/hasil/stat.json"
fi
"$PY_BIN" -c "import hashlib, pathlib; p = pathlib.Path(r'$ROOT_DIR/hasil/stat.json'); h = hashlib.sha256(p.read_bytes()).hexdigest(); pathlib.Path(r'$ROOT_DIR/hasil/stat.json.sha256').write_text(f'{h}  stat.json\n', encoding='utf-8')"

# 4. Gnuplot -> hasil/gbr/*.pdf
for gp in gnuplot/penerimaan_laju.gp gnuplot/ketersediaan_perangkat.gp gnuplot/sebaran_inferensi_P3.gp gnuplot/latensi_cdf.gp gnuplot/ota_timeline.gp; do
  gnuplot "$gp"
done

# Salin pasangan .dat, .gp, dan .pdf ke dok/ (Bagian 15.1.2)
mkdir -p "$ROOT_DIR/dok/dat" "$ROOT_DIR/dok/gnuplot" "$ROOT_DIR/dok/gbr"
cp "$ROOT_DIR/hasil/dat/"*.dat "$ROOT_DIR/dok/dat/"
cp "$SCRIPT_DIR/gnuplot/"*.gp "$ROOT_DIR/dok/gnuplot/"
cp "$ROOT_DIR/hasil/gbr/"*.pdf "$ROOT_DIR/dok/gbr/"

# 5. Bangkitkan nilai.tex
"$PY_BIN" tools/bangkit_nilai.py --stat "$ROOT_DIR/hasil/stat.json" --keluar "$SCRIPT_DIR/nilai.tex"

# 6. pdflatex TANPA shell-escape, DENGAN batas waktu 120s & direktori kerja terpisah (T-SEC-03)
if command -v pdflatex >/dev/null 2>&1; then
  for _ in 1 2; do
    TEXINPUTS="$SCRIPT_DIR:$SCRIPT_DIR/templat:" timeout 120 pdflatex -interaction=nonstopmode -no-shell-escape -output-directory "$KERJA" "$SCRIPT_DIR/templat/laporan.tex" >"$KERJA/pdflatex.log"
  done
  TGL="$(date -u +%Y%m%d)"
  OUT_PDF="$ROOT_DIR/hasil/laporan_${TGL}.pdf"
  cp "$KERJA/laporan.pdf" "$OUT_PDF"
  "$PY_BIN" -c "import hashlib, pathlib; p = pathlib.Path(r'$OUT_PDF'); h = hashlib.sha256(p.read_bytes()).hexdigest(); pathlib.Path(r'${OUT_PDF}.sha256').write_text(f'{h}  ' + p.name + '\n', encoding='utf-8')"
  echo "Selesai: $OUT_PDF"
else
  echo "PERINGATAN: pdflatex tidak ditemukan. Tahap 1-5 selesai (stat.json, gbr/*.pdf, nilai.tex); kompilasi PDF menunggu instalasi TeX Live / MiKTeX."
fi
