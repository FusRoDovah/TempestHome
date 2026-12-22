"""Cover pictures for games and books. A picture the user chooses is checked and copied into
TempestHome's data folder (images/), so it stays even if the original is moved. Only real PNG, JPEG,
GIF and WebP files are accepted; nothing is downloaded."""

from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path

from tempesthome.core.errors import AppError

LARGEST = 8 * 1024 * 1024
NAME = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")


def kind_of(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


class Pictures:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def add(self, source: str | Path) -> str:
        src = Path(source)
        if not src.is_file():
            raise AppError("The picture could not be found")
        if src.stat().st_size > LARGEST:
            raise AppError("The picture is larger than 8 MB")
        with src.open("rb") as f:
            kind = kind_of(f.read(16))
        if kind is None:
            raise AppError("Only PNG, JPEG, GIF and WebP pictures can be used")
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}.{kind}"
        shutil.copyfile(src, self.folder / name)
        return name

    def add_data(self, data: bytes) -> str:
        """A picture made here (an icon turned into PNG), checked like a chosen one."""
        if len(data) > LARGEST:
            raise AppError("The picture is larger than 8 MB")
        kind = kind_of(data[:16])
        if kind is None:
            raise AppError("Only PNG, JPEG, GIF and WebP pictures can be used")
        self.folder.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}.{kind}"
        (self.folder / name).write_bytes(data)
        return name

    def remove(self, name: str | None) -> None:
        if name and NAME.match(name):
            (self.folder / name).unlink(missing_ok=True)

    def path(self, name: str) -> Path | None:
        return self.folder / name if NAME.match(name) and (self.folder / name).is_file() else None
