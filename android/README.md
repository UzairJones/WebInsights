# WebInsights for Android

This folder holds the Android version of WebInsights. How to install and use it is in [docs/android.md](../docs/android.md).

## How it works

| Part | Where | What it does |
|---|---|---|
| The engine | `../webinsights`, unchanged | Checks a website, knows cookies and companies, and counts the risk. It runs inside the app with Python 3.11, through [Chaquopy](https://chaquo.com/chaquopy) |
| The phone's side of it | `app/src/main/python` | Lets the engine steer the phone's web view instead of Chrome, and says "phone" where the Windows app says "computer" |
| The pages | `app/src/main/assets/web` | Made for the web view of phones from 2019 (Chromium 74) |
| The browser for checks | `CheckActivity.kt` | A web view in a process of its own, with its own folder, which is emptied before and after every check |
| Staying alive | `Anchor.kt` | Keeps Android from ending the engine while a greedy website is being checked |
| The app around them | The other files in `app/src/main/java` | The window, sharing, saving and the back button |

The engine talks to the web view for checks through Chromium's developer tools. Android opens those as a socket inside the phone, and only for
apps that run under the same user and for the `shell` user of a connected computer with USB debugging. They are on while a check runs.

The app's own window only ever shows the app's own pages, under `https://webinsights.invalid/`, a name that can't exist on the internet, and everything it asks
for is answered inside the app (`Pages.kt`). Besides Chaquopy the app uses AndroidX Webkit, to keep the web view from connecting anywhere by itself. It works
without Google's or Huawei's services.

## Build it

You need Python 3.11, JDK 17, and the Android SDK with platform 37.2 and build tools 36.

```bash
cd android
./gradlew :app:assembleDebug
```

Add `-Pcomputer` for a virtual phone on a computer. Android Studio can open the `android` folder, too.

## Test it

`python -m pytest tests` in this folder tests the phone's side of the engine on a computer. It needs pytest.

## Release it

Raise `versionCode` and `versionName` in `app/build.gradle.kts`, and run `android\release.ps1`. It tests, builds, checks what the finished file may do, and
puts it in `android/release/<version>`.

Releases are signed with a key that is not in this repository. Its place is in `android/keystore.properties`, which git ignores:

```properties
storeFile=C\:/Users/you/your-key/your-key.p12
storePassword=...
keyAlias=...
```

Phones only accept an update that is signed with the same key, so keep two copies of it. Without that file, the app is signed with the test key of your computer.
The certificate of the releases on GitHub has this SHA-256 fingerprint:

```
F0:37:D2:DA:2D:6A:D4:C8:38:80:5B:16:E2:AD:65:40:C6:38:0E:71:F5:D0:D0:D8:2D:40:80:32:84:69:12:55
```
