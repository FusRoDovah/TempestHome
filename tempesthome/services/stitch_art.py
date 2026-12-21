"""The animated background art of a Stitch design, as a Tempest motif (motif.svg).

Designs made for Tempest draw their background as one large inline <svg> behind the page, animated
with the classes of Tempest's motif library (tm-spin, tm-slime, ...). That is what a theme's motif is,
so the art can come along. It is not copied as it is: the SVG is read with a forgiving HTML parser
and written out again with only what schema/motif-allowlist.json allows, then checked the way every
theme is checked. Scripts, styles, pictures, links and filters cannot get in. On the way:

- inline style="fill: ..." becomes the attribute it stands for, var(--t-...) becomes the page's color;
- Tailwind's animate-spin / animate-pulse / animate-bounce become the nearest library animation;
- the layer's opacity (opacity-65 on the <svg>) becomes the motif's opacity;
- a viewBox other than Tempest's 1280 x 900 is scaled to it.

Animations the page defines itself cannot be carried (a theme cannot hold CSS), so those parts stay
still, and the result says so.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from tempest_themes.motif import MotifError, check_motif, load_allowlist
from tempest_themes.paths import data_dir

WIDTH, HEIGHT = 1280, 900
_SVG_OPEN = re.compile(r"<svg\b", re.IGNORECASE)
_SVG_TAG = re.compile(r"</?svg\b[^>]*>", re.IGNORECASE)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_VIEWBOX = re.compile(r"""viewBox\s*=\s*["']\s*([-\d.]+)[\s,]+([-\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*["']""", re.IGNORECASE)
_ATTR = re.compile(r"""\b([a-zA-Z-]+)\s*=\s*["']([^"']*)["']""")
_OPACITY_CLASS = re.compile(r"^opacity-(\d{1,3})$")
_ANIMATED_CLASS = re.compile(r"\.([A-Za-z_][\w-]*)\s*(?:,[^{]*)?\{[^}]*\banimation(?:-name)?\s*:", re.IGNORECASE)
_VAR = re.compile(r"var\(\s*--t-([a-z-]+)\s*(?:,[^)]*)?\)")
_LOCAL_URL = re.compile(r"^url\(\s*#[A-Za-z][\w-]*\s*\)$")
# Tailwind's built-in animations, as the nearest animation of the motif library
TAILWIND = {"animate-spin": "tm-spin", "animate-pulse": "tm-sun", "animate-bounce": "tm-slime"}
OPACITY_OF = {"fill": "fill-opacity", "stroke": "stroke-opacity", "stop-color": "stop-opacity"}
LARGEST_SVG = 1024 * 1024


def allowlist() -> dict:
    return load_allowlist(str(data_dir() / "schema" / "motif-allowlist.json"))


def _svgs(text: str) -> list[str]:
    """Every outermost <svg>...</svg> of the page."""
    found, depth, start = [], 0, 0
    for tag in _SVG_TAG.finditer(text):
        if tag.group(0).startswith("</"):
            if depth:
                depth -= 1
                if not depth:
                    found.append(text[start:tag.end()])
        elif not tag.group(0).endswith("/>"):
            if not depth:
                start = tag.start()
            depth += 1
    return found


def _box(svg: str) -> tuple[float, float, float, float] | None:
    head = svg[:svg.find(">") + 1]
    box = _VIEWBOX.search(head)
    if box:
        return tuple(float(v) for v in box.groups())  # type: ignore[return-value]
    attrs = dict((k.lower(), v) for k, v in _ATTR.findall(head))
    try:
        return 0.0, 0.0, float(attrs["width"].rstrip("px")), float(attrs["height"].rstrip("px"))
    except (KeyError, ValueError):
        return None


def _is_background(svg: str) -> bool:
    """A large drawing behind the page, not an icon or a logo."""
    head = svg[:svg.find(">") + 1].lower()
    box = _box(svg)
    big = box is not None and box[2] >= 400 and box[3] >= 300
    behind = any(w in head for w in ("motif", "background", "bg-", "inset-0", "w-full h-full", "w-screen"))
    return big and (behind or "tm-" in svg)


def _elements(svg: str) -> int:
    return len(re.findall(r"<[a-zA-Z]", svg))


class _Rebuild(HTMLParser):
    """Writes the SVG out again with only allowed elements, attributes and classes."""

    def __init__(self, allow: dict, colors: dict[str, tuple[str, float]], animated: set[str]):
        super().__init__(convert_charrefs=True)
        self.elements = {e.lower(): e for e in allow["elements"]}
        self.attributes = {a.lower(): a for a in allow["attributes"]}
        self.paint = set(allow["paintAttributes"])
        self.classes = set(allow["animationClasses"])
        self.colors, self.animated = colors, animated
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0                     # inside an element that is left out
        self.root: dict[str, str] | None = None
        self.used: set[str] = set()
        self.dropped: set[str] = set()    # elements left out
        self.still: set[str] = set()      # animations of the page itself
        self.mapped: set[str] = set()     # Tailwind animations replaced

    # -- values -----------------------------------------------------------------------------------
    def _color_var(self, value: str) -> tuple[str, float] | None:
        def sub(match: re.Match) -> str:
            name = re.sub(r"-([a-z])", lambda m: m.group(1).upper(), match.group(1))
            found = self.colors.get(name)
            return found[0] if found else "\0"
        resolved = _VAR.sub(sub, value)
        if "\0" in resolved or "var(" in resolved:
            return None
        single = _VAR.fullmatch(value.strip())
        if single:
            name = re.sub(r"-([a-z])", lambda m: m.group(1).upper(), single.group(1))
            return self.colors[name]
        return resolved, 1.0

    def _attributes(self, tag: str, attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        given = [(k.lower(), v or "") for k, v in attrs]
        style = next((v for k, v in given if k == "style"), "")
        pairs = given + [(p.strip().lower(), v.strip()) for p, _, v in
                         (d.partition(":") for d in style.split(";")) if p.strip() and v.strip()]
        out: dict[str, str] = {}
        for key, value in pairs:
            if key == "class":
                kept = []
                for cls in value.split():
                    if cls in TAILWIND and cls not in self.classes:
                        self.mapped.add(cls)
                        cls = TAILWIND[cls]
                    if cls in self.classes:
                        kept.append(cls)
                    elif (m := _OPACITY_CLASS.match(cls)) and tag != "svg":
                        out.setdefault("opacity", str(min(int(m.group(1)), 100) / 100))
                    elif cls in self.animated:
                        self.still.add(cls)
                if kept:
                    out["class"] = " ".join(dict.fromkeys(kept))
                    self.used.update(kept)
                continue
            name = self.attributes.get(key)
            if name is None or name in out:
                continue
            lowered = value.lower()
            if any(bad in lowered for bad in ("javascript:", "data:", "expression(", "\\")):
                continue
            if "url(" in lowered:
                if name in self.paint and _LOCAL_URL.match(value.strip()):
                    out[name] = re.sub(r"\s+", "", value)
                continue
            if "var(" in value:
                color = self._color_var(value)
                if color is None:
                    continue
                value = color[0]
                if color[1] < 0.999 and name in OPACITY_OF:
                    out.setdefault(OPACITY_OF[name], f"{color[1]:.3g}")
            out[name] = value
        return out

    # -- parsing ----------------------------------------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, closed=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, closed=True)

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], closed: bool) -> None:
        if self.skip:
            if not closed:
                self.skip += 1
            return
        name = self.elements.get(tag)
        if name is None:
            self.dropped.add(tag)
            if not closed:
                self.skip = 1
            return
        if self.root is None and name == "svg":
            self.root = {k.lower(): v or "" for k, v in attrs}
            self.open.append("svg")
            return
        if name == "svg":   # a nested <svg> becomes a group
            name = "g"
        kept = self._attributes(name, attrs)
        written = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in kept.items())
        if closed:
            self.out.append(f"<{name}{written}/>")
        else:
            self.out.append(f"<{name}{written}>")
            self.open.append(name)

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            self.skip -= 1
            return
        name = self.elements.get(tag)
        if name == "svg" and len(self.open) > 1:
            name = "g"
        if name is None or name not in self.open:
            return
        while self.open:
            last = self.open.pop()
            if last == "svg" and not self.open:
                return
            self.out.append(f"</{last}>")
            if last == name:
                return

    def handle_data(self, data: str) -> None:
        if not self.skip and self.open and self.open[-1] == "text" and data.strip():
            self.out.append(html.escape(data.strip(), quote=False))


def background(text: str, colors: dict[str, tuple[str, float]], label: str) -> dict | None:
    """{"svg", "opacity", "label", "notes"} for the page's background art, or None if it has none."""
    candidates = [s for s in _svgs(_COMMENT.sub("", text)) if len(s) <= LARGEST_SVG and _is_background(s)]
    if not candidates:
        return None
    svg = max(candidates, key=_elements)
    allow = allowlist()
    animated = set(_ANIMATED_CLASS.findall(text)) - set(allow["animationClasses"])
    rebuild = _Rebuild(allow, colors, animated)
    rebuild.feed(svg)
    rebuild.close()
    root = rebuild.root or {}
    if not "".join(rebuild.out).strip():
        return None

    x, y, w, h = _box(svg) or (0.0, 0.0, float(WIDTH), float(HEIGHT))
    body = "".join(rebuild.out)
    if (x, y, w, h) != (0.0, 0.0, float(WIDTH), float(HEIGHT)) and w > 0 and h > 0:
        sx, sy = WIDTH / w, HEIGHT / h
        body = f'<g transform="matrix({sx:.6g} 0 0 {sy:.6g} {0.0 - x * sx:.6g} {0.0 - y * sy:.6g})">{body}</g>'
    fill = root.get("fill", "")
    head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}"'
    if re.fullmatch(r"none|#[0-9A-Fa-f]{3,8}", fill):
        head += f' fill="{fill}"'
    result = f"{head}>{body}</svg>"

    notes = []
    try:
        check_motif(result, allow)
    except MotifError as problem:
        return {"svg": None, "notes": [f"The design's background art could not be used as Tempest background art ({problem})."]}

    opacity = 1.0
    for cls in root.get("class", "").split():
        if m := _OPACITY_CLASS.match(cls):
            opacity = min(int(m.group(1)), 100) / 100
    styled = re.search(r"opacity\s*:\s*([\d.]+)", root.get("style", ""))
    for value in (root.get("opacity"), styled.group(1) if styled else None):
        try:
            opacity = max(0.0, min(1.0, float(value))) if value else opacity
        except ValueError:
            pass

    moving = sorted(rebuild.used)
    notes.append("Background art taken from the design" + (f", with its animations: {', '.join(moving)}." if moving else ", without animations."))
    if rebuild.mapped:
        notes.append(f"Tailwind animations in the art were replaced by the nearest Tempest ones: {', '.join(sorted(rebuild.mapped))}.")
    if rebuild.still:
        notes.append(f"Animations the page defines itself cannot be part of a theme, so these parts of the art stand still: {', '.join(sorted(rebuild.still))}.")
    dropped = sorted(rebuild.dropped - {"title", "desc", "metadata"})
    if dropped:
        notes.append(f"Left out of the background art, as Tempest themes do not allow them: {', '.join(dropped)}.")
    return {"svg": result, "opacity": round(opacity, 2), "label": f"{label} art"[:120], "notes": notes}
