# TempestHome

The optional hub for the Tempest apps. It manages themes for every Tempest app, installs and updates Tempest software from GitHub Releases, and puts a launcher in the taskbar: right-click the TempestHome icon next to the clock to open any installed Tempest app.

**TempestHome is never required.** Every Tempest app works and keeps its theme without it. Themes come from the shared [TempestThemes](https://github.com/FusRoDovah/TempestThemes) package that each app bundles.

## Run from source

Requires Windows and Python 3.12 or newer.

```
TempestHome.bat
```

The first start creates `.venv` and installs the dependencies. If `..\TempestThemes` exists next to this folder, it is installed in editable mode (`requirements-dev.txt`). Otherwise the pinned release from GitHub is used (`requirements.txt`).

Tests:

```
.venv\Scripts\python -m pytest tests
```

## What it does

| Area | What it covers |
|---|---|
| Setup | First start: choose modules, date and time format, and a theme with a live preview. Can be skipped. |
| Dashboard | Clock, shortcuts to the Tempest apps, the current theme, active modules. |
| Tasks, Calendar, Reminders | Module “Calendar & Tasks”: tasks with priorities, due dates, categories, tags, subtasks and repetition; views, search and filters. Calendar with month, week, day and agenda views, repeating appointments and task deadlines. Reminders with snoozing, linked to tasks or appointments; Windows notifications while Home runs. Times are the local time of this computer. |
| Applications | Finds installed Tempest apps, installs and updates them from GitHub Releases, uninstalls the ones it installed, locates manually installed ones. |
| Theme Manager | Theme modes (global with overrides, global, individual), the theme for each app, the theme library, import, export and favorites. |
| Modules | Switch parts of Home on and off and reorder them. Planned modules are shown but cannot be switched on yet. |
| Taskbar | Tray icon. Its right-click menu opens any installed Tempest app, opens Home or quits. Closing the window keeps Home in the tray (can be turned off). |

## Privacy

- No account, everything stays on this computer.
- Home only connects to GitHub (api.github.com and the release downloads), and only when you press **Check GitHub** or **Install**.
- Fonts and icons are bundled. Nothing loads from Google or any other online source.

## Installing apps

- The newest stable release is used, or the newest prerelease if an app has no stable release yet.
- A download is only accepted if GitHub publishes a SHA-256 digest for it and the file matches that digest and its size.
- The zip is checked before unpacking: no absolute paths, no `..`, and the app's `.exe` must be inside.
- Apps are installed to `%LOCALAPPDATA%\Programs\Tempest\<App>`. An update unpacks into a staging folder and only replaces the old version once it is complete. If the app is still running, Home asks you to close it first.
- Uninstall only removes apps inside that folder. Apps installed elsewhere are only forgotten, never deleted.

## Where data lives

| What | Where | Override (for testing) |
|---|---|---|
| Home's database, log, backups | `%LOCALAPPDATA%\TempestHome` | `TEMPESTHOME_HOME` |
| Apps installed by Home | `%LOCALAPPDATA%\Programs\Tempest` | `TEMPESTHOME_PROGRAMS` |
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
  system/           tray, single instance, start with Windows
  ui/               HTML, CSS, JS, bundled icon font
tests/              backend tests (no network: GitHub is faked)
UI/                 Stitch reference screens
Specification       product specification
```

## License

TempestHome is free software under the [GNU General Public License, version 3](LICENSE).

Interface icons: Material Symbols (Apache License 2.0, `tempesthome/ui/fonts/MaterialSymbols-LICENSE.txt`). Fonts come from TempestThemes and keep their own licenses.
