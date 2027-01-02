# WebInsights for Android

Shows what a website looks up about you and your phone, what it keeps, who can follow you there, and how much risk that is to your
privacy.

## What it needs

- Android 7 or newer, on a phone or tablet with an ARM processor (nearly all of them).
- *Android System WebView* (or *Chrome*) 74 or newer. Phones update it through their app store. If yours is older, WebInsights
  says so when it starts.
- No Google services, so it also runs on **Huawei and Honor** phones with EMUI, HarmonyOS 2 to 4 or MagicOS. It does not run on
  HarmonyOS 5 (also called HarmonyOS NEXT), which can't run Android apps at all.

## Install

1. Download `WebInsights-android-<version>.apk` from the [releases page](https://github.com/UzairJones/WebInsights/releases) on
   the phone itself, and open it. Some browsers first ask whether you want to keep this type of file.
2. Android asks whether this browser or file manager may install apps. Allow it, then choose **Install**. On an older phone, go back
   first, and open the file again if nothing happens. You can switch it off again afterwards.
3. Your phone may warn that it doesn't know the app, because it isn't from an app store. If the file came from that page, install it
   anyway. The release notes list its SHA-256 checksum.
4. **On a Huawei phone**, *Pure mode* may stop the installation. Switch it off under **Settings > System & updates > Pure mode** (on some
   phones **Settings > Security > Pure mode**), install WebInsights, and switch it on again if you like.

To update, install the newer file over the old one. Your checks stay.

## Check a website

There are three ways:

- **Check** opens the website in a clean browser of its own, and touches nothing.
- **Open and watch** does the same, but you look around yourself: accept the cookies, search or sign in, and see what that adds.
- **Share** a page from Chrome, Huawei Browser or any other browser, and choose WebInsights. It is checked right away.

| Page | What you see |
|---|---|
| **Check** | Where you start, and what you checked before |
| **Websites** | Every website you checked, with its risk. A tap shows the reasons, what you can do, what it looked up, who else is on it, and its cookies |
| **Companies** | Who can follow you, and on how many of the websites you checked |
| **Your phone** | What any website can find out about your phone, and which ones did |

The risk is counted [as on Windows](../README.md#the-risk): every website starts at 0, and its page lists each point it gets and why. Below 20 is low, 20 to
49 is medium, and from 50 is high.

## Limits

- **It can't see which websites you visited**, or what your own browsers keep for them, as it can on Windows. Android keeps every app's
  files to itself.
- **It says nothing about whether a website is honest.** A scam can have a low risk here. *Check on VirusTotal* on a website's page helps
  with that.
- **A check touches nothing.** Many websites only do everything after you accept their cookies, so the real risk can be higher. Use *Open and
  watch* to see that.
- **Some websites refuse an automatic visit**, or show it a puzzle. WebInsights says so when it notices.
- **Websites are opened with the web view of your phone.** It is made from the same parts as Chrome, but a website can tell the two apart, and may act
  a little differently.

## Your data

- Everything stays on your phone. WebInsights sends nothing to anyone. A website you check does see a visit from your internet address, like any
  other visit.
- The browser for checks starts empty, can't download anything, can't use your camera, microphone or location, and is emptied afterwards.
- Of cookies it keeps the name and how long they stay, never the value. What you type isn't kept either.
- Checks are deleted after 90 days unless you change that. Android's own backup leaves them out.
- *Check on VirusTotal* opens your browser with the name of the website.

WebInsights asks Android for one permission: to use the internet, for the checks.

Tested on virtual phones with Android 7, 10, 11, 12 and 16, with and without Google services. It was not tested on a real Huawei phone.
To build it yourself, see [android/README.md](../android/README.md).
