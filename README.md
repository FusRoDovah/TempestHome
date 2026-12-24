# TempestHome

The optional hub for the Tempest apps. It manages themes for every Tempest app, installs and updates Tempest software from GitHub Releases, and puts a launcher in the taskbar: right-click the TempestHome icon next to the clock to open any installed Tempest app.

**TempestHome is never required.** Every Tempest app works and keeps its theme without it. Themes come from the shared [TempestThemes](https://github.com/FusRoDovah/TempestThemes) package that each app bundles.

## Install

Download the ZIP file of the [latest release](https://github.com/FusRoDovah/TempestHome/releases/latest), unpack it anywhere and start `TempestHome.exe`. It needs no Python and no installation; Windows 10 or 11 (64-bit). From 1.9.0 on, TempestHome updates itself: when GitHub has a new version, the side bar shows **Update to …** (also in Settings → About and on the Applications page). The download is checked against GitHub's SHA-256, then TempestHome restarts once and puts the new version into its own folder, so shortcuts and Start with Windows keep working; if anything fails, the old version is put back. Older versions: replace the folder with the new one. Your data is kept elsewhere (see below), so nothing is lost. To move TempestHome later, use Settings → Data → **Move…** (or **Move to the apps**, next to the Tempest apps): it copies its own files to `<folder>\TempestHome`, starts again from there and removes the old copy. Only the release's files are moved and removed, never anything else in the old folder. Start with Windows and shortcuts to it on the desktop, in the Start menu and on the taskbar follow.

TempestHome and the apps it installed get entries in your own Start menu (folder “Tempest”), so Windows search finds them. TempestHome only changes entries it made itself, and an entry you delete stays away. **Settings → Startup & taskbar → Show in the Start menu and Windows search** removes them all; switch it off (and Start with Windows too) before you delete TempestHome's folder by hand.

## Run from source

Requires Windows and Python 3.12 or newer.

```
TempestHome.bat
```

The first start creates `.venv` and installs the dependencies from `requirements.txt`, with the pinned TempestThemes release. If `..\TempestThemes` exists next to this folder, that checkout is installed in editable mode instead.

Tests and a build:

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
.venv\Scripts\python tools\build.py           (dist\TempestHome-…-windows-x64.zip)
.venv\Scripts\python tools\check_build.py     (starts the built program with empty data)
```

A release is made by a tag: raise `__version__` in `tempesthome/__init__.py`, describe it in `CHANGELOG.md`, and push a tag such as `v1.0.0`. GitHub then tests, builds, starts and publishes it.

## What it does

| Area | What it covers |
|---|---|
| Setup | First start: choose modules, date and time format, and a theme with a live preview. Can be skipped. |
| Dashboard | Widgets of the switched-on modules: welcome and clock, today's tasks, priorities, calendar overview, reminders, weekly overview, recent activity, finance, learning, reading, games, media, recent file work, recent VRChat projects, quick shortcuts and the Tempest apps. **Customize** adds, removes, moves (drag or arrows), resizes, hides and configures them; layouts can be saved, and built-in ones are offered. |
| Tasks, Calendar, Reminders | Module “Calendar & Tasks”: tasks with priorities, due dates, categories, tags, subtasks and repetition; views, search and filters. Calendar with month, week, day and agenda views, repeating appointments and task deadlines. Reminders with snoozing, linked to tasks or appointments; Windows notifications while Home runs. Times are the local time of this computer. |
| Applications | Finds installed Tempest apps, installs and updates them from GitHub Releases, uninstalls the ones it installed, locates manually installed ones. Your own shortcuts to programs, folders, files and web pages, with categories and pins. A program starts only after you confirmed it once. |
| Finance | Income and expenses you enter, repeating payments, monthly budgets per category, savings goals, a 12-month chart, CSV import (English and German bank exports) and export. No bank connection. Amounts can be hidden. |
| Learning | Subjects with goals, courses with lesson progress, notes, resources, milestones and a study log. Study tasks and study times go into the planner with the subject as category. |
| Music & Media | Shortcuts to music, videos and folders (files open in TempestPlayer when installed), and what TempestPlayer, TempestWatch and TempestDL share. |
| Reading | Books with status, pages, ratings, reading lists, a yearly goal and statistics; what TempestRead shares, also as the “Continue reading” widget, which continues a book in TempestRead. |
| Games | Game library with statuses, ratings, covers, playtime, platforms and collections. **Find installed games** adds games from Steam, Epic Games, Riot Games, HoYoPlay and GOG, with Steam's covers and playtime, Epic's covers, and the game's icon for the others, read from this computer only; they start through their launcher. Other games can be started from Home after one confirmation. |
| Editing | Opens TempestEdit, favorite files and folders, and TempestEdit's recent work. |
| VRChat Projects | The avatar and world projects of the VRChat Creator Companion: Unity version, VRChat SDK and packages, last opened, and whether VRChat still accepts its Unity version (read from the VCC's own package list). **Open** starts the project in the Unity version it was made with, as the VCC does. **Packages** shows a project's packages and what needs what; check for updates, update one or all, add packages from your package lists, and remove ones nothing else needs. **Package lists** adds and removes community lists. These changes are made by [vrc-get](https://github.com/vrc-get/vrc-get), which Home downloads from GitHub when you ask (or uses yours, if installed) and checks against GitHub's checksum. Changes are refused while the VCC, ALCOM or the project in Unity is open. |
| Theme Manager | Theme modes (global with overrides, global, individual), the theme for each app, the theme library, import, export and favorites. |
| Theme Creator | Make or change themes: all 19 colors with opacity, light or dark, roundness, border width, fonts and background art. Live preview for Home and an approximate one for each app, contrast checks with suggested fixes, presets, saved palettes, undo and redo, and earlier saved versions. Built-in themes are never changed; editing one makes a copy. **From Stitch** starts a theme from a design exported from Google Stitch (its `code.html` or ZIP): colors, fonts, corners and the animated background art are read from the file, which is never run, and nothing is sent anywhere. The art is rebuilt with only the drawing elements and animations a Tempest theme allows. |
| Modules | Switch parts of Home on and off and reorder them. Switching off hides a module; its data stays. |
| Desktop | **Settings → Desktop** makes the whole of TempestHome the desktop: it fills a screen up to the taskbar, behind all your windows, without a frame or taskbar button. Show the desktop (Win+D) or click the TempestHome icon next to the clock to get to it. |
| Taskbar | Tray icon. Its right-click menu opens any installed Tempest app, opens Home or quits. Closing the window keeps Home in the tray (can be turned off). |

## Privacy

- No account, everything stays on this computer.
- Home only connects to GitHub (api.github.com and the release downloads): when you press **Check GitHub**, **Install** or **Update**, and once at every start to see whether TempestHome itself has a new version. That start check can be switched off in Settings → About (**Look for updates at the start**); updating always waits for you.
- Fonts and icons are bundled. Nothing loads from Google or any other online source.
- Other Tempest apps can share their recent activity in `%APPDATA%\Tempest\activity\<app>.json`. Home only reads these files, and each app can be switched off in Settings → Integrations. TempestWatch also shares upcoming episode, chapter and film releases there, which the calendar shows; its **Releases** switch hides them.
- VRChat Projects reads the Creator Companion's files in `%LOCALAPPDATA%\VRChatCreatorCompanion` and the Unity Hub's in `%APPDATA%\UnityHub`. Home writes nothing there itself; vrc-get, when you change packages or package lists, updates the VCC's package lists and settings as the VCC would. Checking for updates, adding and updating packages connect to the package lists' servers, and only when you press the button. vrc-get is downloaded from GitHub only when you press **Download vrc-get**.
- Covers you add are copied into Home's data folder. Web links open in your normal browser.

## Your data

- Everything is in one SQLite database in Home's data folder (Settings → Data shows where), plus the pictures you added.
- **Back up** writes one zip with the database and pictures; **Restore** reads it back. **Export** writes a readable JSON file of all data (without pictures); **Import** reads such a file.
- Restore and import replace the current data. A safety copy is always made first, and also before every update of Home; the newest 12 are kept in `backups/`.
- Files are checked before they are used: the backup's database must pass SQLite's integrity check and be from this or an older version, picture names and contents are verified, and anything unexpected is refused.

## Installing apps

- The newest stable release is used, or the newest prerelease if an app has no stable release yet.
- A download is only accepted if GitHub publishes a SHA-256 digest for it and the file matches that digest and its size.
- The zip is checked before unpacking: no absolute paths, no `..`, and the app's `.exe` must be inside.
- Apps are installed to `%LOCALAPPDATA%\Programs\Tempest\<App>`. An update unpacks into a staging folder and only replaces the old version once it is complete. If the app is still running, Home asks you to close it first.
- Another folder can be chosen in the first-run setup or in Settings → Data (**Change…**, **Use default**). The installed apps and vrc-get are moved there, all or nothing: a running app stops the move before anything changed, and on another drive the old copies are only deleted once everything arrived. Recorded installs and your shortcuts to them follow. Folders that belong to another program (as Windows lists them), hold a program of their own, or are Home's data or program folder are refused. The choice is kept in `folders.json` in Home's data folder, so restoring a backup does not change it.
- Uninstall only removes apps inside that folder. Apps installed elsewhere are only forgotten, never deleted.

## Where data lives

| What | Where | Override (for testing) |
|---|---|---|
| Home's database, log, backups | `%LOCALAPPDATA%\TempestHome` | `TEMPESTHOME_HOME` |
| Apps installed by Home | `%LOCALAPPDATA%\Programs\Tempest`, or the folder chosen in Settings | `TEMPESTHOME_PROGRAMS` (the default) |
| Shared themes and theme settings | `%APPDATA%\Tempest` | `TEMPEST_DIR` |

The shared folder belongs to no app. Whichever Tempest app starts first creates it. See the TempestThemes README for its layout and rules.

## Project layout

```
tempesthome/
  app.py            starts the window, local server, tray and theme watcher
  api.py            every call the UI can make
  server.py         local HTTP server (random key, CSP, serves UI and theme files)
  core/             paths, errors, module list, app catalog
  services/         settings, modules, apps, installer, themes
  storage/          SQLite database and migrations
  system/           tray, single instance, start with Windows, desktop mode
  ui/               HTML, CSS, JS, bundled icon font
tests/              backend tests (no network: GitHub is faked)
UI/                 Stitch reference screens
Specification       product specification
```

## License

TempestHome is free software under the [GNU General Public License, version 3](LICENSE).

Interface icons: Material Symbols (Apache License 2.0, `tempesthome/ui/fonts/MaterialSymbols-LICENSE.txt`). Fonts come from TempestThemes and keep their own licenses.
