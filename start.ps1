# Starts News4me on this machine: API, news worker and web app. Logs go to the logs folder.
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
$root = $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
$logs = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logs | Out-Null

Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'python' -and $_.CommandLine -match 'uvicorn app\.main|app\.workers\.run' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 2

Start-Process $py -ArgumentList "-m","uvicorn","app.main:app","--port","8000" -WorkingDirectory "$root\backend" -WindowStyle Hidden `
    -RedirectStandardOutput "$logs\api.log" -RedirectStandardError "$logs\api.err.log"
Start-Process $py -ArgumentList "-m","app.workers.run" -WorkingDirectory "$root\backend" -WindowStyle Hidden `
    -RedirectStandardOutput "$logs\worker.log" -RedirectStandardError "$logs\worker.err.log"
if (-not (Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process cmd.exe -ArgumentList "/c","npm run dev -- --port 5173" -WorkingDirectory "$root\frontend" -WindowStyle Hidden
}
Write-Host "App: http://localhost:5173   API: http://localhost:8000   Logs: $logs"
