# To do

Planned, in this order. The details and what was found out are in [IDEAS.md](IDEAS.md).

## VRChat projects module

- [ ] **Project list** (read-only): the projects from the VCC's `settings.json`, with name, avatar or world, Unity version, where it is and last opened (Unity Hub's `projects-v1.json`). Open one in its Unity version (`Unity.exe -projectPath`, editor from `editors-v2.json`) or its folder. Maybe a dashboard widget.
- [ ] **Packages** through `vrc-get`: see a project's VRChat packages and updates, add, update or remove them, choose the package lists. Decide whether `vrc-get` is bundled or asked for. Refuse changes while the VCC is open. Test on a copy of a project only.
- [ ] **Create projects** (last, maybe): a new avatar or world project from a VCC template, then `vrc-get resolve`. First check how the VCC fills in a new project.
