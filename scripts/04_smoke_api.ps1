$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:8000"
foreach ($path in @("/health", "/health/ready", "/foods", "/vouchers", "/store/status")) {
  $response = Invoke-RestMethod -Uri ($base + $path) -Method Get
  Write-Host "PASS GET $path"
}
Write-Host "Smoke tests passed. This does NOT validate Android or full order flow."
