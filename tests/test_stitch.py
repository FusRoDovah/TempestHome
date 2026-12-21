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
