# JARVIS Mobile (Android)

## Current mobile delivery: installable PWA

The existing JARVIS Command Center can be installed on Android as a Progressive Web App (PWA). It uses the current account system and the same server as the desktop browser; it is not a second account or a separate backend.

1. Open the deployed JARVIS address in Chrome on Android.
2. Sign in with the existing account.
3. Use Chrome's **Install app** prompt, or open the three-dot menu and choose **Install app** / **Add to Home screen**.
4. Launch JARVIS from the new home-screen icon.

The PWA includes:
- Standalone app presentation and Android home-screen icon.
- Cached interface assets and an offline fallback screen.
- Online/offline status feedback.
- Local Vosk speech recognition assets cached after their first successful download.
- Account, API, and user-specific responses are deliberately never cached by the service worker.

## Online and offline behavior

When online, JARVIS uses the existing authenticated backend. The same account can be used on multiple devices; each device has its own login cookie.

When offline, the cached shell and offline page remain available. The local Vosk engine can recognize speech after its model has been downloaded once, but generating an intelligent answer, synchronizing history, and using server integrations still require a connection to the JARVIS Core. Commands are not silently queued for later execution.

## Native Android APK (next build stage)

The repository already uses Tauri 2 for its desktop application, which also supports Android. Initializing the Android target was attempted, but this computer currently has no Java/JDK installation and no Android SDK configured. The native project and APK cannot be generated until the Android build toolchain is installed.

Required on the build computer:
- JDK supported by the installed Tauri 2 release (use JDK 17 or the version required by its current documentation).
- Android SDK and platform tools.
- Android SDK platform and build tools.
- Android NDK and Rust Android target for the selected device architecture.

After installing and configuring the toolchain, initialize and build from `frontend/` using the Tauri Android commands:

```bash
npx tauri android init
npx tauri android build --apk
```

The APK stage must also wire native microphone/notification permissions and test background behavior on a physical Android device. Continuous wake-word listening is not promised by the PWA: Android background execution and battery restrictions require a dedicated native implementation.

## Security

The service worker caches only static interface assets. It bypasses `/auth/*`, `/api/*`, and `/health`; it does not cache login responses, cookies, account data, or API results. HTTPS is required for service workers and microphone access outside localhost.
