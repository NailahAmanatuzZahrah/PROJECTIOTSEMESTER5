<#
.SYNOPSIS
Satu perintah untuk seluruh rantai laporan otomatis Kelas 5C Kelompok 3 di Windows (Bagian 12 & Listing D.8).
.EXAMPLE
.\laporan_otomatis\jalankan.ps1 -Awal "2026-12-17T00:00:00Z" -Akhir "2026-12-17T23:59:59Z"
#>
param(
    [Parameter(Mandatory=$true)][string]$Awal,
    [Parameter(Mandatory=$true)][string]$Akhir,
    [string]$WaktuBangkit = ""
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir

$PyBin = if ($env:IOT5_PYTHON) { $env:IOT5_PYTHON }
         elseif (Test-Path "$RootDir\.venv\Scripts\python.exe") { "$RootDir\.venv\Scripts\python.exe" }
         else { "python" }

$GnuplotBin = if (Get-Command gnuplot -ErrorAction SilentlyContinue) { "gnuplot" }
              elseif (Test-Path "C:\Program Files\gnuplot\bin\gnuplot.exe") { "C:\Program Files\gnuplot\bin\gnuplot.exe" }
              else { throw "gnuplot tidak ditemukan." }

$Kerja = Join-Path $env:TEMP ("iot5_latex_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $Kerja | Out-Null

try {
    New-Item -ItemType Directory -Force -Path "$RootDir\hasil\dat", "$RootDir\hasil\gbr", "$RootDir\dok\dat", "$RootDir\dok\gnuplot", "$RootDir\dok\gbr" | Out-Null
    Push-Location $ScriptDir

    # 1 & 2. Kueri & Agregasi -> hasil/dat/*.dat
    & $PyBin "tools\agregasi.py" --awal $Awal --akhir $Akhir --keluar "$RootDir\hasil\dat"
    if ($LASTEXITCODE -ne 0) { throw "agregasi.py gagal" }

    # 3. Statistik -> hasil/stat.json + .sha256
    if ($WaktuBangkit) {
        & $PyBin "tools\statistik.py" --masukan "$RootDir\hasil\dat" --awal $Awal --akhir $Akhir --keluar "$RootDir\hasil\stat.json" --waktu-bangkit $WaktuBangkit
    } else {
        & $PyBin "tools\statistik.py" --masukan "$RootDir\hasil\dat" --awal $Awal --akhir $Akhir --keluar "$RootDir\hasil\stat.json"
    }
    if ($LASTEXITCODE -ne 0) { throw "statistik.py gagal" }

    $shaStat = (Get-FileHash "$RootDir\hasil\stat.json" -Algorithm SHA256).Hash.ToLowerInvariant()
    "$shaStat  stat.json" | Set-Content -Encoding UTF8 "$RootDir\hasil\stat.json.sha256"

    # 4. Gnuplot -> hasil/gbr/*.pdf
    $gpScripts = @(
        "gnuplot\penerimaan_laju.gp",
        "gnuplot\ketersediaan_perangkat.gp",
        "gnuplot\sebaran_inferensi_P3.gp",
        "gnuplot\latensi_cdf.gp",
        "gnuplot\ota_timeline.gp"
    )
    foreach ($gp in $gpScripts) {
        & $GnuplotBin $gp
        if ($LASTEXITCODE -ne 0) { throw "gnuplot gagal pada $gp" }
    }

    Copy-Item "$RootDir\hasil\dat\*.dat" "$RootDir\dok\dat\" -Force
    Copy-Item "$ScriptDir\gnuplot\*.gp" "$RootDir\dok\gnuplot\" -Force
    Copy-Item "$RootDir\hasil\gbr\*.pdf" "$RootDir\dok\gbr\" -Force

    # 5. Bangkitkan nilai.tex
    & $PyBin "tools\bangkit_nilai.py" --stat "$RootDir\hasil\stat.json" --keluar "$ScriptDir\nilai.tex"
    if ($LASTEXITCODE -ne 0) { throw "bangkit_nilai.py gagal" }

    # 6. pdflatex TANPA shell-escape, batas waktu 120s, di direktori terpisah ($Kerja)
    $PdfLatex = Get-Command pdflatex -ErrorAction SilentlyContinue
    if ($PdfLatex) {
        $env:TEXINPUTS = "$ScriptDir;$ScriptDir\templat;"
        for ($i = 0; $i -lt 2; $i++) {
            $proc = Start-Process -FilePath $PdfLatex.Source `
                -ArgumentList @("-interaction=nonstopmode", "-no-shell-escape", "-output-directory", $Kerja, "$ScriptDir\templat\laporan.tex") `
                -NoNewWindow -PassThru -RedirectStandardOutput "$Kerja\pdflatex.log"
            if (-not $proc.WaitForExit(120000)) {
                $proc.Kill()
                throw "pdflatex melebihi batas waktu 120 detik."
            }
            if ($proc.ExitCode -ne 0) {
                Get-Content "$Kerja\pdflatex.log" -Tail 30
                throw "pdflatex gagal dengan exit code $($proc.ExitCode)"
            }
        }
        $tgl = (Get-Date).ToUniversalTime().ToString("yyyyMMdd")
        $outPdf = "$RootDir\hasil\laporan_$tgl.pdf"
        Copy-Item "$Kerja\laporan.pdf" $outPdf -Force
        $shaPdf = (Get-FileHash $outPdf -Algorithm SHA256).Hash.ToLowerInvariant()
        "$shaPdf  laporan_$tgl.pdf" | Set-Content -Encoding UTF8 "$outPdf.sha256"
        Write-Host "Selesai: $outPdf (berkas perantara di hasil/dat dan hasil/stat.json disimpan)."
    } else {
        Write-Warning "pdflatex tidak ditemukan di PATH. Tahap 1-5 (agregasi, statistik, gnuplot, nilai.tex) selesai; instal MiKTeX/TeX Live untuk menghasilkan PDF."
    }
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $Kerja -ErrorAction SilentlyContinue
}
