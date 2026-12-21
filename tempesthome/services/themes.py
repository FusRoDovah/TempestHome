"""TempestHome's Theme Manager, on top of the shared Tempest theme folder (tempest_themes).

TempestHome is just one of the apps using the shared folder; it adds the overview over every app.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import json
import re

from tempest_themes import (MODES, ThemeError, ThemeStore, accessibility_report, compatibility,
                            data_dir, known_apps, validate_theme)
from tempest_themes.colors import is_color
from tempest_themes.validate import COLOR_KEYS

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.core.presets import PRESETS

APP_ID = "tempesthome"


def _changed(theme) -> str | None:
    """When a custom theme was last saved (built-in themes come with the apps)."""
    if theme.data.get("builtIn"):
        return None
    try:
        stamp = (theme.folder / "theme.json").stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _summary(theme, cfg: dict, imported: set[str] | None = None) -> dict:
    data = theme.data
    return {
        "id": data["id"], "name": data["name"], "mode": data["mode"], "version": data["version"],
        "author": data.get("author", ""), "builtIn": bool(data.get("builtIn")),
        "colors": {k: data["colors"][k] for k in ("primary", "secondary", "accent", "background", "surface", "onSurface", "border")},
        "shape": data["shape"], "typography": data["typography"],
        "motifLabel": (data.get("motif") or {}).get("label", ""),
        "favorite": data["id"] in cfg.get("favorites", []),
        "recent": data["id"] in cfg.get("recent", []),
        "imported": data["id"] in (imported or set()),
        "changed": _changed(theme),
        # how well each Tempest app can show this theme: full, partial or none
        "support": {app["id"]: compatibility(data, app["capabilities"], theme.animations)["status"] for app in known_apps()},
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

    def state(self, installed: dict[str, bool], imported: list[str] | None = None) -> dict:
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
            "themes": [_summary(t, cfg, set(imported or [])) for t in themes],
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

    def apply(self, theme_id: str, target: str, app_id: str | None = None) -> None:
        """Use a theme (spec section 25): for TempestHome only, for one app, or for every app, either with the
        apps' own choices kept (global with overrides) or for all of them (global, own choices kept for later)."""
        mode = self.store.read_config()["mode"]
        if target in ("home", "app"):
            app_id = APP_ID if target == "home" else app_id
            if mode == "global":  # per-app choices are not used in Global mode
                self.set_mode("global-with-overrides")
            self.set_app(app_id or "", theme_id)
        elif target in ("global", "global-overrides"):
            self.set_global(theme_id)
            self.set_mode("global" if target == "global" else "global-with-overrides")
        else:
            raise AppError("Unknown way to apply a theme")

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

    # Theme Creator (spec section 23) ------------------------------------------------------------
    def creator(self) -> dict:
        """What the Theme Creator offers: fonts, starting points, motifs and what each app shows."""
        fonts = json.loads((data_dir() / "fonts" / "fonts.json").read_text(encoding="utf-8"))
        themes = self.store.list_themes()
        return {
            "colorKeys": list(COLOR_KEYS),
            "fonts": [{"id": f["id"], "family": f["family"], "roles": f["roles"]} for f in fonts["fonts"]],
            "themes": [{"id": t.id, "name": t.data["name"], "builtIn": bool(t.data.get("builtIn")), "mode": t.data["mode"],
                        "motif": (t.data.get("motif") or {}).get("label") if t.data.get("motif") else None} for t in themes],
            "presets": list(PRESETS),
            "apps": [{"id": a["id"], "name": a["name"], "capabilities": a["capabilities"]} for a in known_apps()],
        }

    def check(self, data: object) -> dict:
        """Problems that would stop saving, and the readability of the color pairs. Changes nothing."""
        problem = None
        try:
            validate_theme(data)
        except ThemeError as error:
            problem = str(error)
        contrast = []
        if isinstance(data, dict) and isinstance(data.get("colors"), dict) and data.get("mode") in ("dark", "light") \
                and all(is_color(data["colors"].get(k)) for k in COLOR_KEYS):
            contrast = accessibility_report(data)
        return {"problem": problem, "contrast": contrast}

    def _motif_of(self, theme_id: str) -> str:
        for t in self.store.list_themes():
            if t.id == theme_id and t.data.get("motif"):
                return (t.folder / "motif.svg").read_text(encoding="utf-8")
        raise AppError("That background art is not available any more")

    def save(self, data: object, motif_from: str | None = None, motif_svg: str | None = None, copy: bool = False) -> dict:
        """Saves the theme as a custom theme. A built-in theme, or copy=True, gives a new theme;
        a custom theme with the same id gets a new version (the old one is kept in its history)."""
        if not isinstance(data, dict):
            raise AppError("This is not a theme")
        data = dict(data)
        name = F.text(data.get("name"), "Name", 64, required=True)
        existing = {t.id: t for t in self.store.list_themes()}
        current = existing.get(data.get("id")) if isinstance(data.get("id"), str) else None
        if copy or current is None or current.data.get("builtIn"):
            data["id"] = self.store.new_theme_id(name)
            data["version"] = "1.0.0"
        else:
            old = current.data.get("version", "1.0.0")
            if data.get("version") == old and re.match(r"^\d+\.\d+\.\d+$", old):
                major, minor, patch = (int(x) for x in old.split("."))
                data["version"] = f"{major}.{minor}.{patch + 1}"
        data["schemaVersion"] = 1
        if data.get("motif"):
            svg = motif_svg if isinstance(motif_svg, str) else self._motif_of(motif_from) if isinstance(motif_from, str) else None
            if svg is None:
                raise AppError("Choose the background art again")
        else:
            data.pop("motif", None)
            svg = None
        theme = self._guard(self.store.save_theme, data, svg)
        return {"id": theme.id, "name": theme.data["name"], "version": theme.data["version"]}

    def history(self, theme_id: str) -> list[dict]:
        return self._guard(self.store.theme_history, theme_id)

    def version(self, theme_id: str, version: str) -> dict:
        data, motif = self._guard(self.store.read_version, theme_id, version)
        return {"theme": data, "motif": motif}
