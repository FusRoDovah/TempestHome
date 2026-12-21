"""Turns a design exported from Google Stitch into the start of a Tempest theme (Theme Creator).

Stitch exports each screen as code.html (alone, or in a ZIP with a picture of the screen). Its
Tailwind configuration names the colors like Material 3 (primary, on-primary, surface-container-low,
outline-variant, ...), sometimes twice with "light-" and "dark-" in front. That maps almost one to one
onto the 19 colors of a Tempest theme. Fonts are matched by name against the fonts every Tempest app
bundles, and the default corner radius becomes the roundness.

The file is only read as text: nothing in it is run, loaded or fetched, and nothing is sent anywhere.
What Stitch does not have (success and warning colors, fonts Tempest does not bundle) comes from the
preset of the same mode, and the result says so. Nothing is saved here: the Creator opens the result
as an unsaved theme, with its contrast checks.
"""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

from tempesthome.core.errors import AppError
from tempesthome.core.presets import PRESETS

LARGEST_FILE = 2 * 1024 * 1024         # one code.html
LARGEST_ZIP = 50 * 1024 * 1024         # a whole export with its pictures
MOST_ENTRIES = 500

# Tempest color: the Material 3 names Stitch uses, in order of preference
COLORS: dict[str, tuple[str, ...]] = {
    "primary": ("primary",),
    "onPrimary": ("on-primary",),
    "secondary": ("secondary",),
    "onSecondary": ("on-secondary",),
    "accent": ("tertiary", "tertiary-container", "primary-container"),
    "danger": ("error",),
    "onDanger": ("on-error",),
    "success": ("success",),
    "warning": ("warning",),
    "background": ("background", "surface"),
    "surfaceLowest": ("surface-container-lowest", "surface-dim", "background"),
    "surfaceLow": ("surface-container-low",),
    "surface": ("surface-container", "surface"),
    "surfaceHigh": ("surface-container-high",),
    "surfaceHighest": ("surface-container-highest", "surface-bright"),
    "onSurface": ("on-surface", "on-background"),
    "onSurfaceVariant": ("on-surface-variant",),
    "outline": ("outline",),
    "border": ("outline-variant", "outline"),
}
HEADING = ("headline", "display", "title", "heading", "h1")
BODY = ("body", "label", "sans", "base")
_PAIR = re.compile(r"""["']?([A-Za-z0-9_-]+)["']?\s*:\s*["'](#[0-9A-Fa-f]{3,8})["']""")
_FONT = re.compile(r"""["']?([A-Za-z0-9_-]+)["']?\s*:\s*\[\s*["']\s*"?([^"',\]]+?)"?\s*["']""")
_RADIUS = re.compile(r"""["']?DEFAULT["']?\s*:\s*["']([\d.]+)(px|rem)["']""")
_TITLE = re.compile(r"<title>([^<]{1,80})</title>", re.IGNORECASE)


def _block(text: str, name: str) -> str:
    """The text between the braces after `name:` (colors, fontFamily, borderRadius), or ''."""
    found = re.search(rf"""["']?{name}["']?\s*:\s*\{{""", text)
    if not found:
        return ""
    depth, start = 0, found.end() - 1
    for i in range(start, min(len(text), start + 200_000)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
    return ""


def _hex(value: str) -> str | None:
    v = value[1:]
    if len(v) in (3, 4):
        v = "".join(c * 2 for c in v)
    return f"#{v.upper()}" if len(v) in (6, 8) else None


def _luminance(color: str) -> float:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _texts(file: Path) -> list[tuple[str, str]]:
    """(name, text) of the HTML pages in the file: a single page, or the pages of a ZIP export."""
    try:
        size = file.stat().st_size
    except OSError as problem:
        raise AppError("The file could not be read") from problem
    if file.suffix.lower() == ".zip":
        if size > LARGEST_ZIP:
            raise AppError("This ZIP file is larger than a Stitch export can be")
        try:
            with zipfile.ZipFile(file) as archive:
                entries = archive.infolist()[:MOST_ENTRIES]
                pages = [e for e in entries if e.filename.lower().endswith((".html", ".htm")) and e.file_size <= LARGEST_FILE]
                pages.sort(key=lambda e: (Path(e.filename).name.lower() != "code.html", e.filename))
                return [(str(Path(e.filename).parent.name or Path(e.filename).stem),
                         archive.read(e).decode("utf-8", errors="replace")) for e in pages[:20]]
        except (zipfile.BadZipFile, OSError) as problem:
            raise AppError("This is not a readable ZIP file") from problem
    if size > LARGEST_FILE:
        raise AppError("This file is larger than a Stitch page can be")
    try:
        return [(file.parent.name if file.stem.lower() == "code" else file.stem, file.read_text(encoding="utf-8", errors="replace"))]
    except OSError as problem:
        raise AppError("The file could not be read") from problem


def _nice(name: str) -> str:
    words = re.sub(r"[_-]+", " ", name).strip()
    return (words[:1].upper() + words[1:])[:64] or "Stitch theme"


def read(file: str | Path, fonts: list[dict]) -> dict:
    """{"name", "variants": [{"mode", "colors", "shape", "typography", "notes": [...]}]}."""
    for page_name, text in _texts(Path(file)):
        colors = dict((k.lower(), _hex(v)) for k, v in _PAIR.findall(_block(text, "colors")))
        colors = {k: v for k, v in colors.items() if v}
        if not colors:
            continue
        groups: dict[str, dict[str, str]] = {}
        for key, value in colors.items():
            prefix = next((p for p in ("light", "dark") if key.startswith(f"{p}-")), "")
            groups.setdefault(prefix, {})[key[len(prefix) + 1:] if prefix else key] = value
        title = _TITLE.search(text)
        name = _nice(html.unescape(title.group(1)) if title else page_name)
        variants = []
        for prefix, tokens in groups.items():
            if not any(t in tokens for t in ("primary", "background", "surface")):
                continue  # only a few extra colors (status-…, neon-…), not a palette
            variants.append(_variant(prefix, tokens, colors, text, fonts))
        if variants:
            variants.sort(key=lambda v: v["mode"] != "dark")
            return {"name": name, "variants": variants}
    raise AppError("No Stitch colors were found in this file. Choose the code.html of a Stitch screen, or the ZIP file Stitch exports.")


def _uses(text: str, prefix: str, token: str) -> int:
    """How often the page's classes use a color token (bg-dark-primary-container, text-primary, ...)."""
    lead = f"{prefix}-" if prefix else ""
    return len(re.findall(rf"(?:bg|text|border|ring|fill|stroke|from|to|via|outline|shadow|accent|decoration)-{lead}{re.escape(token)}(?![\w-])", text))


def _variant(prefix: str, tokens: dict[str, str], every: dict[str, str], text: str, fonts: list[dict]) -> dict:
    background = tokens.get("background") or tokens.get("surface") or "#000000"
    mode = prefix or ("dark" if _luminance(background) < 0.5 else "light")
    base = next(p for p in PRESETS if p["id"] == mode)
    notes, taken = [], []
    result: dict[str, str] = {}
    for key, names in COLORS.items():
        found = next((tokens[n] for n in names if n in tokens), None)
        if found is None and key in ("success", "warning"):  # sometimes outside the palette, without prefix
            found = next((v for k, v in every.items() if k.endswith(key) and not k.startswith("on-")), None)
        if found is None:
            taken.append(key)
            found = base["colors"][key]
        result[key] = found
    # Material 3 keeps the bright brand color in primary-container in dark designs; use what the page uses
    for role in ("primary", "secondary"):
        box = f"{role}-container"
        if box in tokens and f"on-{box}" in tokens and _uses(text, prefix, box) > _uses(text, prefix, role):
            on = "onPrimary" if role == "primary" else "onSecondary"
            result[role], result[on] = tokens[box], tokens[f"on-{box}"]
            notes.append(f"The design uses {box} for its {role} color, so that is taken.")
    if taken:
        notes.append(f"Not in the Stitch design, taken from the {base['name']} preset: {', '.join(taken)}.")

    typography = dict(base["typography"])
    families = {k.lower(): v.strip() for k, v in _FONT.findall(_block(text, "fontFamily"))}
    for role, keys in (("heading", HEADING), ("body", BODY)):
        wanted = next((families[k] for k in keys if k in families), None)
        if not wanted:
            continue
        match = next((f for f in fonts if f["family"].lower() == wanted.lower() and role in f["roles"]), None)
        if match:
            typography[role] = match["id"]
        else:
            fallback = next((f["family"] for f in fonts if f["id"] == typography[role]), typography[role])
            notes.append(f"The {role} font “{wanted}” is not one of the fonts Tempest apps bundle; {fallback} is used.")

    shape = dict(base["shape"])
    radius = _RADIUS.search(_block(text, "borderRadius"))
    if radius:
        px = float(radius.group(1)) * (16 if radius.group(2) == "rem" else 1)
        shape["roundness"] = max(0, min(20, round(px)))
    return {"mode": mode, "colors": result, "shape": shape, "typography": typography, "notes": notes}
