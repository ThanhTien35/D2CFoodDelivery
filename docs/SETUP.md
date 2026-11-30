# Setup Guide

## 1. Prerequisites
- **OS:** Windows 10/11 (PowerShell)
- **Python:** `3.11.9` (Python 3.11+ recommended)
- **Java:** JDK 17+ (Gradle 9.6.0 / AGP 9.x)
- **Android SDK:** `minSdk 24`, `compileSdk 37`, `targetSdk 37`
- **Android Emulator:** AVD with Play Services / API 34+ (configured to reach host via `http://10.0.2.2:8000/`)

---

## 2. Backend Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

1. Edit `backend/.env` and set `DELIVERY_PROVIDER_MODE=MOCK_DEMO` (for offline demo) or `AHAMOVE_STAGING` (with Staging credentials).
2. Use a **dedicated persistent demo database** via `DATABASE_URL` (e.g. `sqlite:///./d2c_demo.db`) so schema creation (`Base.metadata.create_all`) and seed data initialize cleanly on startup without touching any historical database.
3. Launch the backend from `backend/`:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 30
   ```
   > **Note (`--timeout-keep-alive 30`):** Preserves stable HTTP keep-alive connections for Android OkHttp/Retrofit clients on the emulator.

---

## 3. Android Setup & Build

> **Important (`app/google-services.json` Requirement):**  
> `app/build.gradle.kts` applies `alias(libs.plugins.google.services)` unconditionally. Therefore, a valid `app/google-services.json` file is **mandatory for all Android builds**, even when `FCM_REGISTRATION_ENABLED=false`. Obtain your Firebase Android client config from the Firebase Console (Project Settings -> Your Apps -> Android `com.example.d2cfooddelivery`) and place it at `app/google-services.json` (ignored by Git).

### Android SDK Configuration (Windows PowerShell)
When building from PowerShell before opening the project in Android Studio (which may generate `local.properties` automatically), set `ANDROID_HOME` and add `platform-tools` to `PATH` (assuming the default Windows SDK location; adjust if installed elsewhere):
```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:Path += ";$env:ANDROID_HOME\platform-tools"
```
- Keep `local.properties` untracked (already ignored by `.gitignore`).

### Build Commands (from repo root)
- **Local Debug APK (`FCM_REGISTRATION_ENABLED=false`):**
  ```powershell
  .\gradlew.bat :app:assembleDebug --no-daemon
  ```
- **FCM-Enabled Debug APK (`FCM_REGISTRATION_ENABLED=true`):**
  ```powershell
  .\gradlew.bat :app:assembleDebug -PfcmRegistrationEnabled=true --no-daemon
  ```
  - `-PfcmRegistrationEnabled=true` enables `BuildConfig.FCM_REGISTRATION_ENABLED` so the app registers FCM tokens with `/notifications/devices/register`.

### Running on Emulator
- Start your Android Emulator (`emulator-5554`). If `adb` is not in `PATH`, use `$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe`.
- The Android client connects to the backend at `http://10.0.2.2:8000/`.
