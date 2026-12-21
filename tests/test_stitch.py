"""Reading designs exported from Google Stitch into the start of a theme."""

from __future__ import annotations

import zipfile

from tempest_themes import accessibility_report, validate_theme

from test_library import LibraryBase

from tempesthome.core.errors import AppError

PAGE = """<!DOCTYPE html><html><head><title>Night &amp; Day</title>
<script id="tailwind-config">tailwind.config = { darkMode: 'class', theme: { extend: {
  colors: {
    'status-ok': '#34D399',
    'dark-primary': '#C3F5FF', 'dark-on-primary': '#00363D', 'dark-primary-container': '#00E5FF', 'dark-on-primary-container': '#00363D',
    'dark-secondary': '#98D0DA', 'dark-on-secondary': '#00363D', 'dark-tertiary': '#FFEAC0',
    'dark-error': '#FFB4AB', 'dark-on-error': '#690005', 'dark-background': '#080F11', 'dark-surface': '#0D1516',
    'dark-surface-container-lowest': '#080F11', 'dark-surface-container-low': '#151D1E', 'dark-surface-container': '#192122',
    'dark-surface-container-high': '#242B2D', 'dark-surface-container-highest': '#2E3638', 'dark-on-surface': '#DCE4E5',
    'dark-on-surface-variant': '#BAC9CC', 'dark-outline': '#849396', 'dark-outline-variant': '#3B494C',
    'light-primary': '#006875', 'light-on-primary': '#FFF', 'light-background': '#F3FBFC', 'light-on-surface': '#151D1E',
  },
  borderRadius: { 'sm': '6px', 'DEFAULT': '0.75rem' },
  fontFamily: { 'headline': ['"Space Grotesk"', 'sans-serif'], 'body': ['"Comic Sans MS"', 'sans-serif'] },
}}}</script></head>
<body><button class="bg-dark-primary-container text-dark-on-primary-container">Go</button></body></html>"""


class StitchTest(LibraryBase):
    def page(self, text=PAGE, name="code.html"):
        path = self.dir / "stitch" / "night_and_day" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_page_with_dark_and_light_colors(self):
        api, _, _ = self.make(picks=[str(self.page())])
        found = api.theme_from_stitch()
        self.assertEqual(found["name"], "Night & Day")
        self.assertEqual([v["mode"] for v in found["variants"]], ["dark", "light"])
        dark = found["variants"][0]
        self.assertEqual(dark["colors"]["primary"], "#00E5FF")  # the page uses primary-container for buttons
        self.assertEqual(dark["colors"]["border"], "#3B494C")
        self.assertEqual(dark["colors"]["accent"], "#FFEAC0")
        self.assertEqual(dark["shape"]["roundness"], 12)
        self.assertEqual(dark["typography"]["heading"], "space-grotesk")
        notes = " ".join(dark["notes"])
        self.assertIn("Comic Sans MS", notes)
        self.assertIn("success", notes)
        theme = {"schemaVersion": 1, "id": "night", "name": "Night", "version": "1.0.0", **{k: dark[k] for k in ("mode", "colors", "shape", "typography")}}
        validate_theme(theme)
        self.assertEqual([c["pair"] for c in accessibility_report(theme) if not c["ok"]], [])
        light = found["variants"][1]
        self.assertEqual(light["colors"]["onPrimary"], "#FFFFFF")  # short hex written out
        self.assertIn("surfaceHigh", " ".join(light["notes"]))  # missing ones are named

    def test_zip_export_and_bad_files(self):
        archive = self.dir / "stitch.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("screen/screen.png", b"\x89PNG")
            z.writestr("screen/code.html", PAGE)
        api, _, _ = self.make(picks=[str(archive), str(self.page("<html>nothing</html>", "other.html")), str(self.dir / "missing.html")])
        self.assertEqual(api.theme_from_stitch()["variants"][0]["colors"]["primary"], "#00E5FF")
        for _ in range(2):
            with self.assertRaises(AppError):
                api.theme_from_stitch()
        self.assertIsNone(api.theme_from_stitch())  # cancelled

    def test_tempest_colors_set_by_the_page(self):
        # A shared palette, and the design's own Tempest colors on top, some of them translucent.
        own = PAGE.replace("<html>", '<html lang="en" class="dark">').replace("</script></head>", """</script>
<style>
  #app-shell {
    --t-primary: #4ADE80; --t-on-primary: #052010; --t-secondary: #A3E635;
    --t-border: rgba(74, 222, 128, 0.42);
    --t-surface: rgba(10, 22, 15, 0.88);
    --t-unknown: #123456; --t-accent: var(--x);
  }
  .t-card { background-color: var(--t-surface); }
</style></head>""")
        api, _, _ = self.make(picks=[str(self.page(own)), str(self.page(
            '<html><style>:root { --t-primary: rgb(255 0 128); --t-surface: #F4F4F4; --t-background: #FFFFFF; }</style></html>', "only.html"))])
        found = api.theme_from_stitch()
        self.assertEqual([v["mode"] for v in found["variants"]], ["dark"])   # the light palette is not this design
        colors = found["variants"][0]["colors"]
        self.assertEqual((colors["primary"], colors["onPrimary"], colors["secondary"]), ("#4ADE80", "#052010", "#A3E635"))
        self.assertEqual(colors["accent"], "#FFEAC0")                         # var(...) is no color: the palette stays
        self.assertEqual(colors["surface"], "#0A160FE0")                      # translucent as in the design (88 %)
        self.assertEqual(colors["border"], "#4ADE806B")
        self.assertTrue(colors["surfaceHigh"].endswith("E0") and colors["surfaceHigh"] != "#242B2D")  # follows the design's surface
        notes = " ".join(found["variants"][0]["notes"])
        self.assertIn("sets itself", notes)
        self.assertIn("Translucent", notes)
        self.assertIn("left out", notes)
        theme = {"schemaVersion": 1, "id": "own", "name": "Own", "version": "1.0.0",
                 **{k: found["variants"][0][k] for k in ("mode", "colors", "shape", "typography")}}
        validate_theme(theme)

        # Only Tempest variables, no Tailwind palette: a light theme from the preset with them on top.
        only = api.theme_from_stitch()["variants"]
        self.assertEqual([v["mode"] for v in only], ["light"])
        self.assertEqual((only[0]["colors"]["primary"], only[0]["colors"]["background"]), ("#FF0080", "#FFFFFF"))

    def test_background_art_with_its_animations(self):
        art = PAGE.replace("</script></head>", """</script>
<style>
  #app-shell { --t-primary: #4ADE80; --t-surface: rgba(10, 22, 15, 0.5); }
  @keyframes myDrift { to { transform: translateX(9px); } }
  .my-drift { animation: myDrift 3s infinite; }
</style></head>""").replace('<body>', """<body>
<svg viewBox="0 0 24 24" class="w-6 h-6"><path d="M0 0h24v24H0z" class="tm-spin"/></svg>
<div aria-hidden="true" class="fixed inset-0">
  <!-- the art -->
  <svg id="bg-motif-svg" viewBox="0 0 640 450" class="absolute inset-0 w-full h-full opacity-40" fill="none" onload="alert(1)">
    <defs><radialGradient id="glow"><stop offset="0" stop-color="var(--t-primary)"></stop></radialGradient></defs>
    <script>alert(1)</script>
    <image href="https://example.com/x.png" width="10" height="10"></image>
    <g class="tm-spin w-4"><circle cx="10" cy="10" r="5" style="fill: var(--t-surface); stroke: url(https://example.com/#x)"></circle></g>
    <rect class="animate-pulse" x="1" y="1" width="5" height="5" fill="url(#glow)" filter="url(#blur)"/>
    <path class="my-drift opacity-50" d="M0 0 L5 5" stroke="#FDE047"></path>
    <text x="3" y="3">Slime &amp; co</text>
  </svg>
</div>""")
        api, _, _ = self.make(picks=[str(self.page(art, "art.html")), str(self.page(name="plain.html"))])
        variant = api.theme_from_stitch()["variants"][0]
        motif = variant["motif"]
        svg = motif["svg"]
        self.assertEqual(motif["opacity"], 0.4)                       # the layer's opacity-40
        self.assertIn('viewBox="0 0 1280 900"', svg)
        self.assertIn('transform="matrix(2 0 0 2 0 0)"', svg)         # 640 x 450 scaled to Tempest's size
        self.assertIn('class="tm-spin"', svg)                         # library animations kept, the icon is not the art
        self.assertIn('class="tm-sun"', svg)                          # Tailwind's animate-pulse
        self.assertIn('fill-opacity="0.5" fill="#0A160F"', svg)       # style and var(--t-...) resolved
        self.assertIn('stop-color="#4ADE80"', svg)
        self.assertIn('fill="url(#glow)"', svg)
        self.assertIn('opacity="0.5"', svg)
        self.assertIn("Slime &amp; co", svg)
        for bad in ("script", "alert", "image", "example.com", "filter", "onload", "my-drift", "w-4"):
            self.assertNotIn(bad, svg)
        notes = " ".join(variant["notes"])
        for part in ("Background art taken", "animate-pulse", "stand still: my-drift", "Left out", "image", "script"):
            self.assertIn(part, notes)

        # A page without background art has no motif; Theme Creator saves the art with the theme.
        self.assertNotIn("motif", api.theme_from_stitch()["variants"][0])
        theme = {"schemaVersion": 1, "id": "art", "name": "With art", "version": "1.0.0",
                 **{k: variant[k] for k in ("mode", "colors", "shape", "typography")},
                 "motif": {"file": "motif.svg", "label": motif["label"], "opacity": motif["opacity"]}}
        saved = api.theme_save(theme, motif_svg=svg)
        details = api.theme_details(saved["saved"]["id"] if "saved" in saved else saved["id"])
        self.assertEqual(details["motif"], svg)
