param([Parameter(Mandatory=$true)][string]$AndroidProject)
$ErrorActionPreference = "Stop"
$project = (Resolve-Path $AndroidProject).Path
$wrapper = Join-Path $project "gradlew.bat"
if (-not (Test-Path $wrapper)) { throw "Missing gradlew.bat: provide the COMPLETE Android Studio project" }
Push-Location $project
try {
  & $wrapper --no-daemon :app:assembleDebug
  if ($LASTEXITCODE -ne 0) { throw "Gradle build failed" }
  $apk = Join-Path $project "app\build\outputs\apk\debug\app-debug.apk"
  if (-not (Test-Path $apk)) { throw "Build returned success but APK not found: $apk" }
  Write-Host "APK created: $apk"
} finally { Pop-Location }
