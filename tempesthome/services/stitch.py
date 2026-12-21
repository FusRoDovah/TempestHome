"""Turns a design exported from Google Stitch into the start of a Tempest theme (Theme Creator).

Stitch exports each screen as code.html (alone, or in a ZIP with a picture of the screen). Its
Tailwind configuration names the colors like Material 3 (primary, on-primary, surface-container-low,
outline-variant, ...), sometimes twice with "light-" and "dark-" in front. That maps almost one to one
onto the 19 colors of a Tempest theme. Fonts are matched by name against the fonts every Tempest app
bundles, and the default corner radius becomes the roundness.

Designs made for Tempest also set Tempest's own colors as CSS variables (--t-primary: #4ADE80;
--t-surface: rgba(...)), often on top of a generic palette they share with other designs. The page
draws with those, so they come first: they are applied to the look the page shows (its <html> has
class="dark" or not), and that look alone is kept. Translucent colors stay translucent (#RRGGBBAA),
as the theme format allows; apps that cannot show transparency use them opaque. Their animated
background art becomes the theme's background art (stitch_art).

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
from tempesthome.services import stitch_art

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
_VAR = re.compile(r"--t-([a-z][a-z-]{1,40})\s*:\s*([^;{}\n]{1,80})")
_RGB = re.compile(r"rgba?\(\s*([\d.]+%?)[\s,]+([\d.]+%?)[\s,]+([\d.]+%?)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", re.IGNORECASE)
_HTML_TAG = re.compile(r"<html\b[^>]*>", re.IGNORECASE)
_CLASS = re.compile(r"""class\s*=\s*["']([^"']*)["']""", re.IGNORECASE)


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


def _camel(name: str) -> str:
    head, *rest = name.split("-")
    return head + "".join(word.title() for word in rest)


def _channel(value: str) -> float:
    return float(value[:-1]) * 2.55 if value.endswith("%") else float(value)


def _css_color(value: str) -> tuple[str, float] | None:
    """(#RRGGBB, opacity) of a hex or rgb()/rgba() color, or None."""
    value = value.strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{3,8}", value):
        full = _hex(value)
        if full is None:
            return None
        return full[:7], (int(full[7:9], 16) / 255 if len(full) == 9 else 1.0)
    match = _RGB.fullmatch(value)
    if not match:
        return None
    try:
        r, g, b = (max(0, min(255, round(_channel(v)))) for v in match.groups()[:3])
        alpha = match.group(4)
        opacity = 1.0 if alpha is None else (float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha))
    except ValueError:
        return None
    return f"#{r:02X}{g:02X}{b:02X}", max(0.0, min(1.0, opacity))


def _mix(color: str, under: str, share: float) -> str:
    """`share` of color over `under`, as an opaque color."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(under[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * share + y * (1 - share)):02X}" for x, y in zip(a, b, strict=True))


def _tempest_vars(text: str) -> dict[str, tuple[str, float]]:
    """Tempest colors the page sets as CSS variables, by Tempest name. The first value of each counts."""
    found: dict[str, tuple[str, float]] = {}
    for name, value in _VAR.findall(text):
        key = _camel(name)
        if key in COLORS and key not in found and (color := _css_color(value)):
            found[key] = color
    return found


def _page_mode(text: str) -> str | None:
    tag = _HTML_TAG.search(text)
    if not tag:
        return None
    classes = _CLASS.search(tag.group(0))
    words = classes.group(1).split() if classes else []
    return "dark" if "dark" in words else "light" if "light" in words else None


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
    """{"name", "variants": [{"mode", "colors", "shape", "typography", "notes": [...], "motif"?}]}.

    "motif" is {"svg", "opacity", "label"}: the design's background art, see stitch_art."""
    for page_name, text in _texts(Path(file)):
        colors = dict((k.lower(), _hex(v)) for k, v in _PAIR.findall(_block(text, "colors")))
        colors = {k: v for k, v in colors.items() if v}
        own = _tempest_vars(text)
        if not colors and not own:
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
        if own:
            variants = [_with_own(variants, own, _page_mode(text), text, fonts)]
        if variants:
            variants.sort(key=lambda v: v["mode"] != "dark")
            art = stitch_art.background(text, own, name)
            for variant in variants:
                if art:
                    variant["notes"] = variant["notes"] + art["notes"]
                if art and art.get("svg"):
                    variant["motif"] = {k: art[k] for k in ("svg", "opacity", "label")}
            return {"name": name, "variants": variants}
    raise AppError("No Stitch colors were found in this file. Choose the code.html of a Stitch screen, or the ZIP file Stitch exports.")


def _with_own(variants: list[dict], own: dict[str, tuple[str, float]], shown: str | None, text: str, fonts: list[dict]) -> dict:
    """The look the page shows, with the Tempest colors it sets itself."""
    if shown is None:
        probe = own.get("background") or own.get("surface")
        shown = ("dark" if _luminance(probe[0]) < 0.5 else "light") if probe else (variants[0]["mode"] if variants else "dark")
    variant = next((v for v in variants if v["mode"] == shown), None)
    if variant is None:
        variant = _variant("", {}, {}, text, fonts)
        variant["mode"] = shown
        base = next(p for p in PRESETS if p["id"] == shown)
        variant["colors"] = dict(base["colors"])
        variant["notes"] = []
    colors, notes = variant["colors"], [n for n in variant["notes"] if not n.startswith("The design uses")]
    see_through = [key for key, (_, opacity) in own.items() if opacity < 0.999]

    def written(color: str, opacity: float) -> str:
        return color if opacity >= 0.999 else f"{color}{round(opacity * 255):02X}"

    for key, (color, opacity) in own.items():
        colors[key] = written(color, opacity)
    # Shades the page does not set follow its own surface, not the palette it shares with other designs.
    if "surface" in own:
        surface, opacity = own["surface"]
        light, deep = colors["onSurface"][:7], colors["background"][:7]
        for key, share in (("surfaceHigh", 0.06), ("surfaceHighest", 0.11)):
            if key not in own:
                colors[key] = written(_mix(light, surface, share), opacity)
        low = own.get("surfaceLow", (_mix(deep, surface, 0.5), opacity))
        if "surfaceLow" not in own:
            colors["surfaceLow"] = written(*low)
        if "surfaceLowest" not in own:
            colors["surfaceLowest"] = written(_mix(deep, low[0], 0.5), low[1])
    if "border" in own and "outline" not in own:
        colors["outline"] = _mix(own["border"][0], colors["onSurface"][:7], 0.75)

    notes.insert(0, f"Taken from the Tempest colors the page sets itself: {', '.join(own)}.")
    if see_through:
        notes.append(f"Translucent as in the design, so background art shows through where an app supports it: {', '.join(see_through)}.")
    others = [v["mode"] for v in variants if v["mode"] != shown]
    if others:
        notes.append(f"The page shows only its {shown} look, so its {others[0]} palette, which does not match it, was left out.")
    variant["notes"] = notes
    return variant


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
