<img src="packaging/icon.svg" width="88" alt="">

# WebInsights

An app for Windows and Android that shows what websites look up about you and your computer or phone, what they keep, and how much
risk each one is to your privacy.

**[Download for Windows](https://github.com/UzairJones/WebInsights/releases/latest)** · **[Download for Android](https://github.com/UzairJones/WebInsights/releases?q=android)** · **[Website](https://uzairjones.github.io/WebInsights/)**

![The page of one website: a high risk, the reasons for it, and what you can do](docs/website.png)

*The website in this picture is made up.*

## On Android

You need Android 7 or newer. No Google services are needed, so it also runs on Huawei phones.

![Three pages of the Android app: checking a website, the risk of one website with the reasons, and the companies that can follow you](docs/android.png)

*The websites and companies in these pictures are made up.*

Download the file ending in `.apk` on your phone, open it, and allow your browser to install it. Then type an address, or share a page
from your browser to WebInsights. **[The guide for Android](docs/android.md)** has each step, also for Huawei phones, and explains what the
app shows and what it can't: Android doesn't let it see what your own browsers keep. The rest of this page is about Windows.

## Install on Windows

You need Windows 10 or 11 (64-bit). So far it has only been tested on Windows 11.

1. Download the file ending in `setup.exe` from the [latest release](https://github.com/UzairJones/WebInsights/releases/latest)
   and run it. Installed just for you, it doesn't need an administrator password.
2. Windows may say that it *protected your PC*, because the app isn't signed with a paid certificate. If you downloaded it
   from that page, choose **More info > Run anyway**.

To run it without installing, download the file ending in `windows.zip`, unpack it and start `WebInsights.exe`.

## What it shows

| Page | What you see |
|---|---|
| **Websites** | Every website that keeps something in your browsers: its risk, who can follow you there, its cookies, and what it looks for. The list can be saved as a spreadsheet |
| **Check a website** | What a website does when you open it, live |
| **Companies** | Who can follow you, on how many of your websites, and with which cookies |
| **Your computer** | What any website can find out about your computer, and which of yours did |
| **Browsers** | How much each browser keeps, and whether it lets companies follow you from website to website |

## Where it gets that from

| | Works with | Shows |
|---|---|---|
| **Reading your browsers** | Chrome, Edge, Firefox, Brave, Opera, Vivaldi, Chromium | Cookies (their names, owners and how long they stay), cache, databases and other storage, and what websites may use, such as your location |
| **Checking a website** | Chrome or Edge | What it looks up: 45 kinds of things, such as your graphics card, fonts, battery, screen and language. Also who does it, which cookies it sets, which other companies it brings along, and whether it is encrypted |
| **Open and watch** | Chrome or Edge | The same, while you look around yourself: accept the cookies, search, or sign in, and see what that adds |

Reading works by itself. Checking only starts when you ask for it. It uses a clean browser of its own, so your own windows,
cookies and accounts stay out of it.

## The risk

Every website starts at 0, and its page lists each point it gets and why:

| Part | Most | What counts |
|---|---|---|
| Following you | 40 | Companies that can follow you, their cookies that recognise you, recording your visit, others that notice what you type, a website that belongs to such a company itself |
| Recognising your computer | 25 | Collecting enough details to recognise it without cookies, looking for programs or browser extensions |
| Protection | 40 | No encryption, or not for every part; outdated encryption; a warning from your browser; a sign-in cookie that is poorly protected |
| Access | 15 | Asking for your location, camera, microphone or notifications right away, or being allowed to use them |
| What it keeps | 10 | Very many cookies, recognising you for more than half a year, a script that stays in your browser, large storage |

Below 20 is low, 20 to 49 is medium, and from 50 is high. A website that you haven't checked only counts what your browsers
keep, and says so.

## Limits

- **It says nothing about whether a website is honest.** A scam can have a low risk here. *Check on VirusTotal* on a website's
  page helps with that.
- **A check touches nothing.** Many websites only do everything after you accept their cookies, so the real risk can be
  higher. Use *Open and watch* to see that.
- **Some websites refuse an automatic visit**, or show it a puzzle. WebInsights says so when it notices.
- **Chrome and Edge lock their cookies while they are open.** WebInsights reads them when you close the browser. It can also
  close it for a few seconds and bring your windows back, if you say so twice.
- **Your own browser may block more.** Checks run without extensions, and in Edge without its tracking prevention, so they
  can show companies that never reach you.
- **Cookies are recognised by name.** For a name that isn't known, WebInsights says that it is guessing.
- **Firefox can be read, but not used for checks.** Brave, Opera, Vivaldi and Chromium should work, but haven't been tried.

## Your data

- Everything stays on your computer, in `%LOCALAPPDATA%\WebInsights`. WebInsights sends nothing to anyone. A website you check
  does see a visit from your internet address, like any other visit.
- It never opens the files with your passwords and history, and never changes a browser's files.
- From the cookies in your browsers it takes the length, never the value. In a check it looks at the values to tell an ID from
  a setting, and doesn't keep them.
- The browser used for checks starts empty, can't download anything, and is deleted afterwards. If something is still in use,
  that happens at the next start.
- Checks are deleted after 90 days unless you change that. *Clear everything* overwrites what it deletes.
- Uninstalling the app leaves that folder, with the names of your websites in it. Use *Clear everything* first, or delete the
  folder.
- *Check on VirusTotal* opens your browser with the name of the website. The window uses Microsoft WebView2, which can make
  connections of its own.

## Run it from the source

You need Python 3.11 or newer:

```powershell
git clone https://github.com/UzairJones/WebInsights
cd WebInsights
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m webinsights
```

To test and build (the result is in `dist`):

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

The tests use made-up websites on your own computer, and browsers with empty profiles. Building takes Python 3.14 or newer,
because the app gets its own copy of Python. An installer is made too if [Inno Setup](https://jrsoftware.org/isinfo.php) 6.5.2
or newer is installed. After changing a version in the `requirements` files, update `packaging\requirements.lock` with the
command at its top.

The Android app is in the folder `android`, with a [README of its own](android/README.md).

## Licence

Copyright 2026 Uzair Jones. Licensed under the [Apache License 2.0](LICENSE).

What common cookies are for comes partly from the [Open Cookie Database](https://github.com/jkwakman/Open-Cookie-Database)
(Apache License 2.0), and the list of domain endings is the [Public Suffix List](https://publicsuffix.org) (Mozilla Public
License 2.0). The font, Overpass, has the [SIL Open Font License](webinsights/web/overpass-OFL.txt). See [NOTICE](NOTICE).
