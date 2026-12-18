$ErrorActionPreference = "Stop"

Write-Host "Memeriksa port 8010..." -ForegroundColor Cyan

$connections = Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue

if (-not $connections) {
    Write-Host "[INFO] Server sudah berhenti." -ForegroundColor Yellow
    exit 0
}

foreach ($connection in $connections) {
    $pidTarget = $connection.OwningProcess

    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $pidTarget"

    if (-not $proc) {
        Write-Host "[ABORT] Proses tidak ditemukan." -ForegroundColor Red
        exit 1
    }

    $parent = Get-CimInstance Win32_Process -Filter "ProcessId = $($proc.ParentProcessId)"

    $validChild = (
        $proc.Name -match '^python(w)?\.exe$' -and
        $proc.CommandLine -match 'server\.py'
    )

    $validParent = (
        $parent.Name -eq 'py.exe' -and
        $parent.CommandLine -match 'server\.py'
    )

    if ($validChild -and $validParent) {
        Write-Host "[STOP] Gemini-JSON-MCP PID $pidTarget" -ForegroundColor Yellow
        Stop-Process -Id $pidTarget -Force
    }
    else {
        Write-Host "[ABORT] Identitas proses tidak cocok. Tidak dihentikan." -ForegroundColor Red
        exit 1
    }
}

Start-Sleep -Seconds 2

$remaining = Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue

if (-not $remaining) {
    Write-Host "[OK] Gemini-JSON-MCP berhasil dihentikan." -ForegroundColor Green
}
else {
    Write-Host "[GAGAL] Port 8010 masih aktif." -ForegroundColor Red
    exit 1
}