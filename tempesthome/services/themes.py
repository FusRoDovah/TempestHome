"""TempestHome's Theme Manager, on top of the shared Tempest theme folder (tempest_themes).

TempestHome is just one of the apps using the shared folder; it adds the overview over every app.
"""

from __future__ import annotations

from pathlib import Path

from tempest_themes import (MODES, ThemeError, ThemeStore, accessibility_report, compatibility,
                            known_apps)

from tempesthome.core.errors import AppError

APP_ID = "tempesthome"


def _summary(theme, cfg: dict) -> dict:
    data = theme.data
    return {
        "id": data["id"], "name": data["name"], "mode": data["mode"], "version": data["version"],
        "author": data.get("author", ""), "builtIn": bool(data.get("builtIn")),
        "colors": {k: data["colors"][k] for k in ("primary", "secondary", "accent", "background", "surface", "onSurface", "border")},
        "shape": data["shape"], "typography": data["typography"],
        "motifLabel": (data.get("motif") or {}).get("label", ""),
        "favorite": data["id"] in cfg.get("favorites", []),
        "recent": data["id"] in cfg.get("recent", []),
    }


class Themes:
    def __init__(self, store: ThemeStore | None = None) -> None:
        self.store = store or ThemeStore(APP_ID)
        self.store.ensure()

    def current(self) -> dict:
        """What TempestHome itself shows now: the theme and its background art."""
        r = self.store.resolve()
        return {"theme": r.theme.data, "motif": r.motif_svg, "source": r.source, "reason": r.reason,
                "requested": r.requested}

    def state(self, installed: dict[str, bool]) -> dict:
        cfg = self.store.read_config()
        themes = self.store.list_themes()
        by_id = {t.id: t for t in themes}
        apps = []
        for app in known_apps():
            entry = cfg["apps"].get(app["id"], {})
            store = ThemeStore(app["id"], self.store.root)
            r = store.resolve()
            assigned = r.theme
            apps.append({
                "id": app["id"], "name": app["name"],
                "installed": True if app["id"] == APP_ID else installed.get(app["id"], False),
                "theme": assigned.id, "themeName": assigned.data["name"],
                "follows": r.reason == "global",
                "override": bool(entry.get("override")), "ownTheme": entry.get("theme"),
                "reason": r.reason,
                "compat": compatibility(assigned.data, app["capabilities"], assigned.animations),
            })
        return {
            "mode": cfg["mode"], "modes": list(MODES), "global": cfg["global"],
            "recent": [t for t in cfg.get("recent", []) if t in by_id],
            "themes": [_summary(t, cfg) for t in themes],
            "apps": apps, "folder": str(self.store.root),
        }

    def details(self, theme_id: str) -> dict:
        for t in self.store.list_themes():
            if t.id == theme_id:
                motif = (t.folder / "motif.svg").read_text(encoding="utf-8") if t.data.get("motif") else None
                return {"theme": t.data, "motif": motif, "contrast": accessibility_report(t.data)}
        raise AppError("Unknown theme")

    # changes -----------------------------------------------------------------------------
    def _guard(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, ThemeError) as problem:
            raise AppError(str(problem)) from problem

    def set_mode(self, mode: str) -> None:
        self._guard(self.store.set_mode, mode)

    def set_global(self, theme_id: str) -> None:
        self._guard(self.store.set_global, theme_id)

    def set_app(self, app_id: str, theme_id: str | None) -> None:
        if app_id not in {a["id"] for a in known_apps()}:
            raise AppError("Unknown Tempest app")
        self._guard(self.store.set_app_theme, theme_id, app_id=app_id)

    def favorite(self, theme_id: str, on: bool) -> None:
        def change(cfg):
            favs = [t for t in cfg.get("favorites", []) if t != theme_id]
            cfg["favorites"] = ([theme_id] + favs) if on else favs
        self._guard(self.store.update_config, change)

    def import_file(self, file: str) -> dict:
        theme = self._guard(self.store.import_theme, Path(file))
        return {"id": theme.id, "name": theme.data["name"]}

    def export_file(self, theme_id: str, file: str) -> None:
        self._guard(self.store.export_theme, theme_id, Path(file))

    def delete(self, theme_id: str) -> None:
        cfg = self.store.read_config()
        if cfg["global"] == theme_id or any(e.get("theme") == theme_id for e in cfg["apps"].values()):
            raise AppError("This theme is in use. Choose another theme for those apps first.")
        self._guard(self.store.delete_theme, theme_id)
