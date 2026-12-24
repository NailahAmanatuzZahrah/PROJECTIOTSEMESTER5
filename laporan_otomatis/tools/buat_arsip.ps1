<#
.SYNOPSIS
Mengemas arsip penyerahan Kelas 5C Kelompok 3 sesuai Bagian 15.1.2 (IoT5_5C_3_M<n>.zip) tanpa .venv/.db/.env.
#>
param(
    [int]$Milestone = 8
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$ParentDir = Split-Path -Parent $RootDir
$NamaFolder = "IoT5_5C_3_M$Milestone"
$TempDir = Join-Path $env:TEMP $NamaFolder
$ZipOut = Join-Path $ParentDir "$NamaFolder.zip"

if (Test-Path $TempDir) { Remove-Item -Recurse -Force $TempDir }
New-Item -ItemType Directory -Force -Path $TempDir | Out-Null

$ExcludeDirs = @(".venv", "__pycache__", ".git")
Get-ChildItem -Path $RootDir -Force | Where-Object {
    $_.Name -notin $ExcludeDirs -and $_.Name -notin @(".env", "mqtt_settings.json")
} | ForEach-Object {
    Copy-Item -Path $_.FullName -Destination $TempDir -Recurse -Force
}

# Bersihkan berkas sementara/rahasia jika ada
Get-ChildItem -Path $TempDir -Recurse -Include *.db,*.db-wal,*.db-shm,*.pyc,*.aux,*.log,*.bbl,*.blg,*.pem,*.key,.env | Remove-Item -Force -ErrorAction SilentlyContinue
# Jangan hapus log bukti resmi di hasil/
Copy-Item -Path "$RootDir\hasil\*.log" -Destination "$TempDir\hasil\" -Force -ErrorAction SilentlyContinue

if (Test-Path $ZipOut) { Remove-Item -Force $ZipOut }
Compress-Archive -Path $TempDir -DestinationPath $ZipOut -Force
Remove-Item -Recurse -Force $TempDir
Write-Host "Arsip penyerahan siap: $ZipOut"
