"""The Tempest apps TempestHome knows about, and where their releases come from."""

from __future__ import annotations

from dataclasses import dataclass

GITHUB_OWNER = "FusRoDovah"


@dataclass(frozen=True)
class TempestApp:
    id: str          # also the app id in the shared theme config
    name: str        # also the GitHub repository, the folder in the zip and the program name
    description: str
    icon: str        # Material Symbols name
    former: tuple[str, ...] = ()     # earlier names: older releases and installed copies still have them

    @property
    def repo(self) -> str:
        return self.name

    @property
    def exe(self) -> str:
        return f"{self.name}.exe"

    @property
    def names(self) -> tuple[str, ...]:
        """The name, then the earlier ones."""
        return (self.name, *self.former)

    def is_exe(self, file: str) -> bool:
        return file.lower() in {f"{name}.exe".lower() for name in self.names}


APPS: tuple[TempestApp, ...] = (
    TempestApp("tempestplayer", "TempestPlayer", "Local music and video player.", "play_circle"),
    TempestApp("tempestdl", "TempestDL", "Downloads playlists, albums, tracks and videos.", "download"),
    TempestApp("tempestread", "TempestRead", "Reader for books and comics.", "auto_stories"),
    TempestApp("tempestedit", "TempestEdit", "Edits, converts and compresses files on your computer.", "handyman"),
    TempestApp("tempestwatch", "TempestTrack", "Tracks anime, manga, TV shows and movies.", "live_tv",
               former=("TempestWatch",)),
)

BY_ID = {a.id: a for a in APPS}
# TempestHome itself: only its releases are looked up (self-update); it is never installed like the apps above.
HOME = TempestApp("tempesthome", "TempestHome", "The optional hub of the Tempest apps.", "home")
