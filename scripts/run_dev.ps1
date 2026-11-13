param(
    [int]$ApiPort = 8000,
    [int]$UiPort = 8501
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

if (-not $env:SAAS_CHECKPOINT_DB) {
    $env:SAAS_CHECKPOINT_DB = Join-Path $env:TEMP "saas-checkpoints.sqlite"
}
if (-not $env:SAAS_MEMORY_DB) {
    $env:SAAS_MEMORY_DB = Join-Path $env:TEMP "saas-memories.sqlite"
}
$env:SAAS_API_URL = "http://127.0.0.1:$ApiPort"

$ApiOut = Join-Path $env:TEMP "saas-api-$ApiPort.out"
$ApiErr = Join-Path $env:TEMP "saas-api-$ApiPort.err"
$Python = (Get-Command python).Source

Write-Host "Starting API on $env:SAAS_API_URL ..."
$ApiProcess = Start-Process `
    -FilePath $Python `
    -ArgumentList @(
        "-m", "uvicorn", "api.app:app",
        "--host", "127.0.0.1",
        "--port", "$ApiPort"
    ) `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden `
    -PassThru `
    -RedirectStandardOutput $ApiOut `
    -RedirectStandardError $ApiErr

try {
    $Ready = $false
    for ($Attempt = 0; $Attempt -lt 40; $Attempt++) {
        try {
            Invoke-RestMethod `
                -Uri "$env:SAAS_API_URL/health" `
                -TimeoutSec 2 | Out-Null
            $Ready = $true
            break
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $Ready) {
        $ApiLog = Get-Content -Raw -ErrorAction SilentlyContinue $ApiErr
        throw "API failed to start.`n$ApiLog"
    }

    Write-Host "API ready. Starting Streamlit on http://127.0.0.1:$UiPort ..."
    & $Python -m streamlit run ui/app.py `
        --server.port $UiPort `
        --browser.gatherUsageStats false
}
finally {
    if ($ApiProcess -and -not $ApiProcess.HasExited) {
        Stop-Process -Id $ApiProcess.Id -Force
        Write-Host "API stopped."
    }
}
