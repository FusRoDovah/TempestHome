# Changelog

## Unreleased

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
