"""Starting points for the Theme Creator (spec section 23.5). Each one is a complete, valid theme
that passes every readability check of tempest_themes.accessibility_report (tests/test_creator.py).
They are examples to start from, not fixed designs, and carry no background art."""

from __future__ import annotations

KEYS = ("primary", "onPrimary", "secondary", "onSecondary", "accent", "danger", "onDanger", "success", "warning",
        "background", "surfaceLowest", "surfaceLow", "surface", "surfaceHigh", "surfaceHighest",
        "onSurface", "onSurfaceVariant", "outline", "border")


def _preset(pid: str, name: str, mode: str, colors: str, heading: str, body: str, roundness: int = 8, border: int = 1) -> dict:
    values = colors.split()
    assert len(values) == len(KEYS), pid
    return {"id": pid, "name": name, "mode": mode, "colors": dict(zip(KEYS, values)),
            "shape": {"roundness": roundness, "borderWidth": border}, "typography": {"heading": heading, "body": body}}


PRESETS = (
    _preset("dark", "Dark", "dark",
            "#7AA2F7 #0B1530 #9AA5CE #10131C #BB9AF7 #F7768E #1A0B10 #9ECE6A #E0AF68 "
            "#111318 #0C0E12 #16191F #1B1F26 #242933 #2E3440 #E6E9EF #B4BCCB #7C8597 #343B48", "space-grotesk", "inter"),
    _preset("light", "Light", "light",
            "#1F5FD1 #FFFFFF #4A5568 #FFFFFF #7C3AED #C62828 #FFFFFF #2E7D32 #B26A00 "
            "#F4F6F9 #FFFFFF #EEF1F5 #FFFFFF #E8ECF2 #DDE3EB #14181F #3F4756 #6B7385 #CBD2DD", "inter", "inter"),
    _preset("midnight", "Midnight", "dark",
            "#5EEAD4 #042F2E #818CF8 #0F1035 #A5B4FC #FB7185 #2A0A12 #4ADE80 #FBBF24 "
            "#070B1A #050816 #0C1226 #10172E #18213D #212B4B #E2E8F8 #A9B4D0 #7884A8 #26304F", "exo-2", "ubuntu", 10),
    _preset("ocean", "Ocean", "dark",
            "#38BDF8 #082F49 #2DD4BF #042F2E #7DD3FC #F87171 #2B0A0A #34D399 #FCD34D "
            "#0A1A24 #06131B #0E212D #122836 #1A3444 #234154 #E0F2FE #A5C8DA #7299AE #24465A", "space-grotesk", "alegreya-sans", 12),
    _preset("forest", "Forest", "dark",
            "#86EFAC #052E16 #D9B26F #2A1A04 #BEF264 #F87171 #2B0A0A #4ADE80 #FACC15 "
            "#0D1510 #09100B #121C15 #16231A #1E2E23 #283A2D #E3F1E6 #ADC4B3 #7A9581 #2C4032", "alegreya-sans", "alegreya-sans", 6),
    _preset("sunset", "Sunset", "dark",
            "#FB923C #3B1300 #F472B6 #3A0821 #FDBA74 #F43F5E #2A0510 #4ADE80 #FDE047 "
            "#1A0F14 #140B0F #21141A #28171F #33202A #402935 #FCE7EF #D9B3C2 #A5828F #4A2E3B", "space-grotesk", "ubuntu", 14),
    _preset("monochrome", "Monochrome", "dark",
            "#E5E5E5 #111111 #A3A3A3 #111111 #FFFFFF #FF6B6B #1A0000 #86EFAC #FDE68A "
            "#0A0A0A #050505 #121212 #171717 #212121 #2B2B2B #F5F5F5 #BDBDBD #8A8A8A #333333", "inter", "inter", 4),
    _preset("high-contrast", "High Contrast", "dark",
            "#FFD600 #000000 #00E5FF #000000 #FFFFFF #FF5252 #000000 #69F0AE #FFAB40 "
            "#000000 #000000 #0A0A0A #000000 #1A1A1A #262626 #FFFFFF #F0F0F0 #BDBDBD #FFFFFF",
            "atkinson-hyperlegible", "atkinson-hyperlegible", 4, 2),
)
