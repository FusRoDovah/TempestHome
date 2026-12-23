# Ideas

Things to build later. Nothing here is promised or started.

## Modules

### VRChat projects

A module for Unity projects made for VRChat, along the lines of the VRChat Creator Companion (VCC):

- **List the projects** on this computer: name, avatar or world, Unity version, where it is, last opened. Open one in its Unity version, or its folder.
- **Manage packages** of a project: see which VRChat packages (VPM) it uses and their versions, add, update or remove them, from the official and community package lists the user chooses.
- **Maybe create projects**: a new avatar or world project from a template, with the right Unity version and the base packages.

What was found out (December 2026):

**The VCC's files.** Everything for the list can be read from plain JSON, without touching what the VCC writes:
- `%LOCALAPPDATA%\VRChatCreatorCompanion\settings.json`: `userProjects` (the project paths), `preferredUnityEditors`, `userRepos` (the community package lists), `defaultProjectPath`.
- `%LOCALAPPDATA%\VRChatCreatorCompanion\Repos\*.json`: the VCC's cached package lists (`vrc-official.json`, `vrc-curated.json`, the community ones).
- In each project: `Packages\vpm-manifest.json` (the VRChat packages and versions; `com.vrchat.avatars` means an avatar project, `com.vrchat.worlds` a world) and `ProjectSettings\ProjectVersion.txt` (the Unity version).
- `%APPDATA%\UnityHub\projects-v1.json` (last opened, favourite, size) and `%APPDATA%\UnityHub\editors-v2.json` (installed Unity versions and their `Unity.exe`).
- The VCC also keeps `vcc.liteDb`, a LiteDB database with the collections `projects` (Path, Type, UnityVersion, Favorite, CreatedAt, LastModified) and `unityVersions`. Python has no dependable way to write LiteDB, so Home never writes it itself.

So the list is read-only and cannot upset the VCC. Adding or removing projects goes through `vrc-get`.

**vrc-get.** Can do the package work. Open source (MPL-2.0), one Windows exe, also through `winget install anatawa12.vrc-get`; 1.9.3 when this was written.
- `install`, `remove`, `upgrade`, `downgrade`, `resolve`, each with `-p <project path>`.
- JSON output: `info project --json-format 1` (Unity version and packages), `outdated --json-format 1` (updates).
- `repo add` and `repo remove` for package lists; `repo list` has no JSON, but `settings.json` can be read instead.
- Works next to the VCC: it uses LiteDB's own lock, and ALCOM (its app) runs beside the VCC. Still better not to change anything while the VCC is open.
- `vcc project …` and `vcc unity …` are experimental and may be missing from the release exe. It cannot create projects.

**Unity versions and opening a project.**
- Now: SDK 3.10.x on Unity 2022.3.22f1. A Unity 6 SDK (3.11.0 beta, Unity 6000.0.67f1) has been in open beta since November 2026, with no release date; VRChat still tells creators not to upgrade.
- Not to be written into Home: each SDK version in `vrc-official.json` names its Unity version (`"unity": "2022.3"`), so the requirement can be read from there and a change noticed.
- The Unity Hub has no documented command to open a project. Like the VCC, Home finds the `Unity.exe` of the project's version in `editors-v2.json` and runs `Unity.exe -projectPath "<path>"`. Unity's new `unity open <path>` command is still experimental.

Order to build in: the list first (quick, read-only), then packages through `vrc-get` (bundled or asked for). Creating projects is the most work, as neither tool does it: copy a template from `%LOCALAPPDATA%\VRChatCreatorCompanion\VRCTemplates\`, then `vrc-get resolve`.

### Texture transfer between avatar models

A tool for VRChat avatars that "converts" a texture made for one model so it fits another: makeup, a body texture, tattoos, or anything else painted onto a model's UV layout.

- Different models lay out their UVs differently, so a texture cannot simply be copied over. The tool would carry each painted spot over to the same place on the other model's surface.
- Likely way: load both models (FBX), line them up in 3D (same pose and size, by hand or with help), then for every texel of the target texture find the closest point on the source model's surface and take the colour from the source texture there. Seams, holes and stretched areas need filling and blending afterwards.
- Works best for models that are close in shape, such as bases that share a body, like many of the popular avatar bases. Faces and very different bodies will need the user to place matching points.
- Could go in the VRChat Projects module (pick the models from a project) or be a tool of its own. Open questions: Python libraries for reading FBX and doing the surface lookup fast, and how good the result is on real avatars before building any interface.

## TempestHome

### Choosing where files go

An option, in the first-run setup and later in Settings, to choose where TempestHome keeps things instead of the fixed folders:

- Home's own data (`%LOCALAPPDATA%\TempestHome`: database, covers, backups, log).
- Where Tempest apps and tools such as vrc-get are installed (`%LOCALAPPDATA%\Programs\Tempest`) and where their downloads go first.
- Maybe a default folder for what other parts save or export.

To think through: changing a folder later must move what is already there (or offer to), and refuse folders that cannot be written or lie inside another app's folder. Apps installed before must still be found after the move. The shared theme folder (`%APPDATA%\Tempest`) stays where it is, because every Tempest app looks for it there.

## Tempest apps

### A new name for TempestWatch

"Watch" sounds like a video player or a clock, but TempestWatch tracks anime, manga, TV shows and movies. A name that says "tracking" or "list" would fit better. If it is renamed, these change with it: the GitHub repository and release names, the app id in the shared theme config (`tempestwatch`), its activity file in `%APPDATA%\Tempest\activity\`, Home's catalog (`core/catalog.py`) and the integration switch in Settings. Old installs must be found and moved over, so the rename needs a plan of its own.
