# Changelog

## 1.11.0

**Changed**

- TempestWatch is now called TempestTrack. A copy of TempestWatch that is installed already is still found and started, and
  its next update replaces it with TempestTrack, including its Start menu entry and your shortcuts to it. Your library,
  its theme and what it shares with TempestHome stay as they are

**Fixed**

- Showing TempestHome where an app is installed: the dialog to choose the program opens again

## 1.10.2

**Changed**

- Themes: all twelve built-in themes are now shown as fully supported by every Tempest app. TempestDL 1.5.0, TempestEdit
  1.6.0, TempestWatch 1.8.0 and TempestPlayer 0.10.0 follow a theme's corners and borders too, so update them
  first (tempest-themes 0.2.8)

## 1.10.1

**Fixed**

- Settings: the buttons of a line stay together instead of breaking unevenly when the window is narrow

## 1.10.0

**New**

- TempestHome and the Tempest apps it installed appear in the Start menu and in Windows search. Entries come and go with
  the apps, follow when you move them, and are added at the next start for what is installed already. Switch them off in
  Settings → Startup & taskbar

## 1.9.0

**New**

- TempestHome updates itself. At the start it asks GitHub whether there is a new version (switch this off in Settings →
  About) and then shows **Update to …** in the side bar, in Settings → About and in its own row on the Applications
  page. The download is checked against GitHub's checksum; TempestHome restarts once and stays in its folder, and the old
  version is put back if anything fails. From this version on, updates no longer need a new download by hand

**Fixed**

- Applications: after **Check GitHub**, Update buttons stay while you are on the page, also after installing or
  updating another app

## 1.8.0

**New**

- Move TempestHome itself to another folder, or next to the Tempest apps, in Settings → Data. It starts again from the
  new folder and removes the old copy; Start with Windows and your shortcuts to it follow. Only TempestHome's own files
  are moved

## 1.7.0

**New**

- Choose where Tempest apps are installed, in the first-run setup or in Settings → Data. The apps already installed and
  vrc-get are moved to the new folder, all or nothing; close them first. Shortcuts to them follow. **Use default** goes
  back to `%LOCALAPPDATA%\Programs\Tempest`

**Fixed**

- The buttons of the Edit game window no longer run past its edge

## 1.6.0

**New**

- VRChat Projects module (off at first, switch it on in Manage Modules): the avatar and world projects of the VRChat
  Creator Companion, with their Unity version, VRChat SDK, packages and when they were last opened. Projects on a Unity
  version VRChat no longer accepts, or with an older SDK, are marked; what VRChat needs is read from the VCC's own
  package list. **Open** starts a project in its own Unity version, and refuses when that version is not installed or
  the project is already open. Also as the “Recent VRChat projects” widget. Read only: nothing the VCC or the Unity Hub
  writes is changed
- Packages of a VRChat project: see what a project uses and what needs what, check for updates, update one or all,
  add packages from your package lists and remove ones nothing else needs. **Package lists** adds and removes community
  lists, shared with the Creator Companion. The changes are made by vrc-get: **Download vrc-get** fetches it from GitHub
  and checks it against GitHub's checksum (a vrc-get you installed yourself is used instead). Changes are refused while
  the Creator Companion, ALCOM or the project in Unity is open, and Home refuses to remove a package another one needs

## 1.5.0

**New**

- “Continue reading” widget (Reading): the books you are reading in TempestRead, with their progress, and followed titles
  with new chapters. The play button continues a book in TempestRead. Needs TempestRead 0.3.0, which shares this; switch
  it off in Settings → Integrations

**Changed**

- The Theme Manager knows that TempestRead shows every part of a theme: colours, shape, fonts, background art, its
  animation and translucency (tempest-themes 0.2.7)

## 1.4.1

**Changed**

- Desktop mode now makes the whole of TempestHome the desktop, instead of a panel with the dashboard's widgets: every page, the sidebar, customizing and settings. The window fills the chosen screen up to the taskbar, without a frame or taskbar button, and stays behind all other windows, also when clicked. Show the desktop (Win+D) or click the TempestHome icon next to the clock to get to it; switched off, it is a normal window again. Desktop icons on that screen are covered

## 1.4.0

**New**

- Desktop mode (Settings → Desktop): the dashboard's widgets as a panel on the Windows desktop, along the left or right edge of any screen, narrow or wide. It stays behind your windows, has no taskbar button, never takes the focus, and stays when you show the desktop (Win+D). Its links open the page in the main window; it catches up with changes when the mouse comes over it. Quitting TempestHome closes it too

**Fixed**

- "Install more apps…" in the taskbar icon's menu could freeze TempestHome: the window waited for itself while switching the page

## 1.3.3

**New**

- Games found in Epic Games, Riot Games, HoYoPlay and GOG get a picture too. Epic games get the cover the Epic Games Launcher keeps on this computer; the others get their icon, shown whole in the middle of the card. Games added before get theirs with the next **Find installed games**. Nothing is downloaded

## 1.3.2

**Changed**

- Theme Creator lists TempestPlayer among the apps that show background art: Player 0.6.2 draws and animates it too (tempest-themes 0.2.6)

## 1.3.1

**Changed**

- Theme Creator names the apps that show background art from the shared app list: TempestDL and TempestEdit now show it too (tempest-themes 0.2.5)

## 1.3.0

**New**

- From Stitch brings the design's animated background art along as the theme's background art, with its animations (spinning rings, floating sparks, swaying plants, bouncing slimes, ...) and the design's opacity. The art is rebuilt with only the drawing elements, attributes and animations a Tempest theme allows: scripts, pictures, links and filters stay out. Inline styles and the page's Tempest colors are resolved, Tailwind's spin/pulse/bounce become the nearest Tempest animation, and other sizes are scaled to fit. Animations a page defines itself cannot be part of a theme; those parts stand still, and the notes say which. The Background tab shows it as "From the Stitch design"

## 1.2.1

**Fixed**

- From Stitch: designs that set Tempest's own colors as CSS variables (`--t-primary`, `--t-surface`, ...) on top of a palette they share with other designs were read as that shared palette, so every such design came out the same. Now the colors the page draws with are taken, translucent ones stay translucent, missing surface shades follow the design's own surface, and only the look the page shows (dark or light) is kept. A page with only these variables and no Tailwind palette works as well

## 1.2.0

**New**

- Games: **Find installed games** looks in Steam (every library folder), Epic Games, Riot Games, HoYoPlay and GOG on this computer and lets you choose which go into your library. Steam games come with their cover and playtime, read from Steam's own files; nothing is downloaded and no account is needed. Added games start through their launcher, and a game you entered by hand is joined with the one found instead of being added twice. Searching again brings playtime and covers up to date

## 1.1.0

**New**

- Use a theme straight from the Theme Creator or the Theme Manager: choose whether it applies to TempestHome, to one app or to every Tempest app, and see beforehand what changes
- Start a theme from a Google Stitch design: choose the design's `code.html` or its ZIP file. Colours, fonts and corner rounding are taken over, and the fonts are matched to the ones built into the Tempest apps, so nothing is loaded from the internet
- Theme library: filter imported themes, see when a custom theme was last changed and which apps support a theme fully or partly

## 1.0.0

The first release. TempestHome is the optional hub of the Tempest apps; every Tempest app works without it.

**What is in it**

- Dashboard with widgets you add, remove, move, resize and configure, and layouts you can save
- Tasks with priorities and subtasks, a calendar with month, week, day and agenda views, and reminders with Windows notifications
- Libraries for games, music and media, reading, learning and finance, and a module for recent file work. Every module can be switched off; its data is kept
- Install, update and start Tempest apps from GitHub Releases, with a launcher in the taskbar
- Theme Manager: one theme for every Tempest app, or a theme for each, with import, export and favorites
- Theme Creator: make or change themes with a live preview, contrast checks, presets, palettes, undo and redo
- What other Tempest apps share: recent activity on the dashboard, and TempestWatch releases in the calendar
- Back up and restore everything, and export and import your data as JSON. Everything stays on this computer
