# Ideas

Things to build later. Nothing here is promised or started.

## Modules

### VRChat projects

A module for Unity projects made for VRChat, along the lines of the VRChat Creator Companion (VCC):

- **List the projects** on this computer: name, avatar or world, Unity version, where it is, last opened. Open one in its Unity version, or its folder.
- **Manage packages** of a project: see which VRChat packages (VPM) it uses and their versions, add, update or remove them, from the official and community package lists the user chooses.
- **Maybe create projects**: a new avatar or world project from a template, with the right Unity version and the base packages.

To find out first:
- How far the VCC's own files (its project list and settings) can be read and kept in step, so both programs agree. The VCC must keep working next to it.
- Whether the `vrc-get` command-line tool (open source) can do the package work, instead of building it again.
- Which Unity versions VRChat currently requires, and how the Unity Hub is told to open a project.
