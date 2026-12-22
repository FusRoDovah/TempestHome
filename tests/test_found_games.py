"""Games found in launchers: Steam's files, Windows' list of programs, GOG, and starting them safely."""

from __future__ import annotations

import json
import struct
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from test_library import LibraryBase

from tempesthome.core.errors import AppError
from tempesthome.services import found_games as fg
from tempesthome.services import icons

JPG = b"\xff\xd8\xff\xe0" + b"\0" * 64


def steam_folder(root: Path, library: Path) -> None:
    (root / "steamapps").mkdir(parents=True)
    (library / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n'
        % (str(root).replace("\\", "\\\\"), str(library).replace("\\", "\\\\")), encoding="utf-8")

    def manifest(folder: Path, appid: str, name: str, extra: str = "") -> None:
        (folder / "steamapps" / f"appmanifest_{appid}.acf").write_text(
            f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{name}"\n\t"LastOwner"\t\t"76561197960265738"\n{extra}}}\n',
            encoding="utf-8")
    manifest(root, "367520", "Hollow Knight")
    manifest(library, "105600", 'Terraria \\"Journey\\"')       # escaped quotes
    manifest(library, "228980", "Steamworks Common Redistributables")
    manifest(library, "3288620", "Elin Demo", '\t"LastPlayed"\t\t"1700000000"\n')
    manifest(library, "431960", "Wallpaper Engine")
    (library / "steamapps" / "appmanifest_bad.acf").write_text("not valve", encoding="utf-8")
    config = root / "userdata" / "10" / "config"
    config.mkdir(parents=True)
    (config / "localconfig.vdf").write_text(
        '"UserLocalConfigStore"\n{\n\t"Software"\n\t{\n\t\t"valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n\t\t\t\t"apps"\n\t\t\t\t{\n'
        '\t\t\t\t\t"367520"\n\t\t\t\t\t{\n\t\t\t\t\t\t"LastPlayed"\t\t"1797019336"\n\t\t\t\t\t\t"Playtime"\t\t"17"\n\t\t\t\t\t}\n'
        '\t\t\t\t\t"105600"\n\t\t\t\t\t{\n\t\t\t\t\t\t"Playtime"\t\t"12100"\n\t\t\t\t\t}\n'
        '\t\t\t\t}\n\t\t\t}\n\t\t}\n\t}\n}\n', encoding="utf-8")
    cover = root / "appcache" / "librarycache" / "367520" / "abc"
    cover.mkdir(parents=True)
    (cover / "library_capsule.jpg").write_bytes(JPG)


ENTRIES = [
    {"DisplayName": "League of Legends", "Publisher": "Riot Games, Inc",
     "UninstallString": '"C:\\No Such Folder\\Riot Client\\RiotClientServices.exe" --uninstall-product=league_of_legends --uninstall-patchline=live'},
    {"DisplayName": "Riot Client", "Publisher": "Riot Games, Inc",
     "UninstallString": '"C:\\Riot Games\\Riot Client\\RiotClientServices.exe" --uninstall-product=riot_client --uninstall-patchline=live'},
    {"DisplayName": "Fortnite", "Publisher": "Epic Games",
     "UninstallString": '"C:\\Epic\\EpicGamesLauncher.exe" "com.epicgames.launcher://apps/fn:4fe7:Fortnite?action=uninstall"'},
    {"DisplayName": "Zenless Zone Zero", "Publisher": "COGNOSPHERE PTE. LTD.",
     "UninstallString": "C:\\Program Files\\HoYoPlay\\launcher.exe --uninstall_game=nap_global",
     "DisplayIcon": "C:\\Program Files\\HoYoPlay\\ico\\nap_global.ico"},
    {"DisplayName": "Something", "Publisher": "Someone", "UninstallString": "C:\\x\\launcher.exe --uninstall_game=evil"},
    {"DisplayName": "Hollow Knight", "Publisher": "Team Cherry", "UninstallString": '"C:\\Steam\\steam.exe" steam://uninstall/367520'},
]


def ico(*entries: tuple[int, bytes]) -> bytes:
    """An icon file of (side, body) entries."""
    head = struct.pack("<HHH", 0, 1, len(entries))
    offset, table, bodies = 6 + 16 * len(entries), b"", b""
    for side, body in entries:
        table += struct.pack("<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(body), offset + len(bodies))
        bodies += body
    return head + table + bodies


def dib(side: int, bgra: bytes) -> bytes:
    """A 32-bit icon bitmap of one colour, stored bottom up with its (empty) mask."""
    header = struct.pack("<IiiHHIIiiII", 40, side, side * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    return header + bgra * side * side + b"\0" * (((side + 31) // 32) * 4 * side)


def png_size(data: bytes) -> tuple[int, int]:
    assert data.startswith(icons.PNG_HEAD)
    return struct.unpack(">II", data[16:24])


class IconTest(unittest.TestCase):
    def test_icon_files(self):
        small_png = icons.png(16, 16, b"\1\2\3\4" * 256)
        picture = icons.from_ico(ico((16, small_png), (48, dib(48, b"\x10\x20\x30\x80")), (32, dib(32, b"\0\0\0\0"))))
        self.assertEqual(png_size(picture), (48, 48))                     # the largest one
        import zlib
        idat = picture[picture.index(b"IDAT") + 4:]
        self.assertEqual(zlib.decompressobj().decompress(idat)[1:5], b"\x30\x20\x10\x80")   # BGRA turned into RGBA
        self.assertEqual(icons.from_ico(ico((0, small_png), (48, b"x" * 60))), small_png)    # 0 means 256; a broken entry is left out
        no_alpha = icons.from_ico(ico((8, dib(8, b"\1\2\3\0"))))
        self.assertEqual(zlib.decompressobj().decompress(no_alpha[no_alpha.index(b"IDAT") + 4:])[1:5], b"\3\2\1\xff")
        for bad in (b"", b"not an icon", ico((48, b"\0" * 10)), b"\0\0\1\0\xff\xff"):
            self.assertIsNone(icons.from_ico(bad))

    def test_picture_from_a_path(self):
        folder = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (folder / "game.ico").write_bytes(ico((16, icons.png(16, 16, b"\0" * 1024))))
        (folder / "notes.txt").write_text("x")
        self.assertEqual(png_size(icons.picture(f'"{folder / "game.ico"}"')), (16, 16))
        for spec in ("", str(folder / "notes.txt"), str(folder / "gone.ico"), "game.ico", "C:\\x.exe,abc"):
            self.assertIsNone(icons.picture(spec), spec)

    @unittest.skipUnless(sys.platform == "win32", "asks Windows for a program's icon")
    def test_program_icon(self):
        picture = icons.picture(f"{sys.executable},0")
        self.assertIsNotNone(picture)
        width, height = png_size(picture)
        self.assertTrue(16 <= width <= 256 and width == height)


class ReadingTest(unittest.TestCase):
    def test_vdf(self):
        tree = fg.read_vdf('// comment\n"a" { "b" "1" "c" { "d" "x\\\\y" } }')
        self.assertEqual(tree, {"a": {"b": "1", "c": {"d": "x\\y"}}})
        self.assertEqual(fg.read_vdf('"a" { "b"'), {"a": {}})   # cut off: no error

    def test_steam(self):
        base = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        steam_folder(base / "Steam", base / "Library")
        games = {g.source_id: g for g in fg.steam_games(base / "Steam")}
        self.assertEqual(sorted(games), ["105600", "3288620", "367520", "431960"])   # no redistributables
        knight = games["367520"]
        self.assertEqual((knight.title, knight.minutes, knight.last_played), ("Hollow Knight", 17, "2026-12-11"))
        self.assertEqual(knight.cover.name, "library_capsule.jpg")
        self.assertEqual(knight.launch, {"uri": "steam://rungameid/367520"})
        self.assertEqual(games["105600"].title, 'Terraria "Journey"')
        self.assertTrue(games["3288620"].extra and games["431960"].extra)
        self.assertFalse(knight.extra)
        self.assertEqual(fg.steam_games(base / "Nothing"), [])

    def test_registry_and_gog(self):
        games = {g.key: g for g in fg.registry_games(ENTRIES)}
        self.assertEqual(sorted(games), ["epic:fn:4fe7:Fortnite", "hoyoplay:nap_global", "riot:league_of_legends.live"])
        self.assertEqual(games["riot:league_of_legends.live"].launch["args"], ["--launch-product=league_of_legends", "--launch-patchline=live"])
        self.assertEqual(games["epic:fn:4fe7:Fortnite"].launch["uri"], "com.epicgames.launcher://apps/fn:4fe7:Fortnite?action=launch&silent=true")
        self.assertEqual(games["hoyoplay:nap_global"].icon, "C:\\Program Files\\HoYoPlay\\ico\\nap_global.ico")
        self.assertIsNone(games["riot:league_of_legends.live"].icon)
        gog = fg.gog_games([{"id": "1207658924", "gameName": "Witcher", "exe": "D:\\GOG\\witcher.exe"}, {"id": "x", "gameName": "Bad", "exe": "a.exe"}])
        self.assertEqual([g.title for g in gog], ["Witcher"])
        self.assertEqual(gog[0].icon, "D:\\GOG\\witcher.exe")             # no icon file: the program's icon
        folder = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (folder / "goggame-1207658924.ico").write_bytes(b"\0\0\1\0")
        gog = fg.gog_games([{"id": "1207658924", "gameName": "Witcher", "exe": "D:\\GOG\\witcher.exe", "path": str(folder)}])
        self.assertEqual(gog[0].icon, str(folder / "goggame-1207658924.ico"))

    def test_epic_covers(self):
        folder = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (folder / "cache" / "prod").mkdir(parents=True)
        (folder / "images").mkdir()
        tall, wide = "a" * 32, "b" * 32
        (folder / "images" / f"{wide}.jpg").write_bytes(JPG)
        (folder / "cache" / "prod" / "catalog-cache.json").write_text(json.dumps({"items": {
            "4fe7": {"item": {"keyImages": [{"type": "DieselGameBox", "md5": wide}, {"type": "DieselGameBoxTall", "md5": tall}]}},
            "gone": {"item": {"keyImages": [{"type": "DieselGameBoxTall", "md5": "c" * 32}]}},
            "odd": {"item": {"keyImages": [{"type": "DieselGameBoxTall", "md5": "../../x"}]}},
            "bad": "nonsense"}}), encoding="utf-8")
        covers = fg.epic_covers(folder)
        self.assertEqual(covers, {"4fe7": folder / "images" / f"{wide}.jpg"})   # the tall one is not cached
        (folder / "images" / f"{tall}.jpg").write_bytes(JPG)
        covers = fg.epic_covers(folder)
        self.assertEqual(covers["4fe7"].name, f"{tall}.jpg")
        games = fg.registry_games(ENTRIES)
        fg.add_epic_covers(games, covers)
        self.assertEqual([g.cover for g in games if g.source == "epic"], [covers["4fe7"]])
        self.assertEqual(fg.epic_covers(folder / "nothing"), {})
        (folder / "cache" / "prod" / "catalog-cache.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(fg.epic_covers(folder), {})

    def test_commands_are_checked(self):
        exe = Path(self.enterContext(__import__("tempfile").TemporaryDirectory())) / "RiotClientServices.exe"
        exe.write_bytes(b"MZ")
        self.assertEqual(fg.command("steam", {"uri": "steam://rungameid/42"}), (None, "steam://rungameid/42"))
        self.assertEqual(fg.command("riot", {"program": str(exe), "args": ["--launch-product=valorant", "--launch-patchline=live"]})[0],
                         [str(exe), "--launch-product=valorant", "--launch-patchline=live"])
        for source, launch in [("steam", {"uri": "steam://install/42"}), ("steam", {"uri": "steam://rungameid/42 & calc"}),
                               ("epic", {"uri": "steam://rungameid/42"}), ("steam", {"uri": "https://example.com"}),
                               ("riot", {"program": str(exe), "args": ["--launch-product=x", "--evil"]}),
                               ("riot", {"program": str(exe.with_name("cmd.exe")), "args": ["--launch-product=x", "--launch-patchline=y"]}),
                               ("gog", {"program": str(exe), "args": ["/c"]}), ("hoyoplay", {"program": "launcher.exe", "args": ["--game=x"]}),
                               ("steam", "nonsense")]:
            with self.assertRaises(AppError, msg=(source, launch)):
                fg.command(source, launch)
        with self.assertRaises(AppError):   # gone
            fg.command("riot", {"program": str(exe.with_name("x")) + "\\RiotClientServices.exe", "args": ["--launch-product=x", "--launch-patchline=y"]})

    def test_status_guess(self):
        today = date(2026, 12, 21)
        self.assertEqual(fg.status_for(fg.Found("steam", "1", "A", {}), today), "backlog")
        self.assertEqual(fg.status_for(fg.Found("steam", "1", "A", {}, 10, "2026-12-01"), today), "playing")
        self.assertEqual(fg.status_for(fg.Found("steam", "1", "A", {}, 10, "2025-01-01"), today), "on_hold")


class LibraryTest(LibraryBase):
    def test_find_add_link_refresh_and_start(self):
        base = self.dir / "launchers"
        steam_folder(base / "Steam", base / "Library")
        found = fg.steam_games(base / "Steam") + fg.registry_games(ENTRIES)
        api, started, _ = self.make()
        mine = api.game_save({"title": "Hollow Knight™", "status": "completed", "minutes": 600, "rating": 10})["saved"]

        with mock.patch.object(fg, "scan", return_value=found):
            answer = api.games_find()
        offered = {f["key"]: f for f in answer["found"]}
        self.assertEqual(offered["steam:367520"]["match"], "Hollow Knight™")
        self.assertTrue(offered["steam:431960"]["extra"])
        keys = ["steam:367520", "steam:105600", "riot:league_of_legends.live", "epic:fn:4fe7:Fortnite", "unknown:1"]
        state = api.games_add_found(keys)
        self.assertEqual(state["added"], 4)
        games = {g["title"]: g for g in state["games"]}
        self.assertEqual(len(games), 4)                                   # Hollow Knight joined the own entry
        knight = games["Hollow Knight™"]
        self.assertEqual((knight["source"], knight["status"], knight["rating"], knight["minutes"]), ("steam", "completed", 10, 600))
        self.assertIsNotNone(knight["cover"])
        terraria = games['Terraria "Journey"']
        self.assertEqual((terraria["platform"], terraria["minutes"], terraria["status"]), ("Steam", 12100, "on_hold"))
        self.assertTrue(terraria["launchable"])

        # Chosen games start through their launcher without asking again.
        state = api.game_launch(terraria["id"])
        self.assertFalse(state["confirm"])
        self.assertEqual(started.calls[-1], (None, "steam://rungameid/105600"))
        # Riot's launcher is not on this computer.
        with self.assertRaises(AppError):
            api.game_launch(games["League of Legends"]["id"])

        # Searching again: known games are kept up to date and not offered again.
        found[1].minutes = 13000
        with mock.patch.object(fg, "scan", return_value=found):
            answer = api.games_find()
        self.assertEqual(answer["updated"], 1)
        self.assertNotIn("steam:105600", {f["key"] for f in answer["found"]})
        self.assertEqual({g["title"]: g for g in answer["games"]}['Terraria "Journey"']["minutes"], 13000)

        # A changed launch in the database is refused.
        api._db.run("UPDATE games SET launch = ? WHERE id = ?", json.dumps({"uri": "steam://open/console"}), terraria["id"])
        with self.assertRaises(AppError):
            api.game_launch(terraria["id"])
        with self.assertRaises(AppError):
            api.games_add_found("steam:1")

    def test_games_without_a_cover_get_their_icon(self):
        icon = self.dir / "valorant.ico"
        icon.write_bytes(ico((32, icons.png(32, 32, b"\x10\x20\x30\xff" * 1024))))
        found = fg.registry_games(ENTRIES)
        api, _, _ = self.make()
        with mock.patch.object(fg, "scan", return_value=found):
            api.games_find()
        games = {g["title"]: g for g in api.games_add_found([f.key for f in found])["games"]}
        self.assertIsNone(games["League of Legends"]["cover"])            # no icon known
        self.assertIsNone(games["Zenless Zone Zero"]["cover"])            # its icon is not on this computer

        # Searching again gives the games added before their icon, once it is there.
        for f in found:
            if f.source == "riot":
                f.icon = f'"{icon}"'
        with mock.patch.object(fg, "scan", return_value=found):
            api.games_find()
        league = {g["title"]: g for g in api.games()["games"]}["League of Legends"]
        self.assertTrue(league["cover"].endswith(".png"))
        self.assertEqual((api._pictures.folder / league["cover"]).read_bytes()[:8], icons.PNG_HEAD)


if __name__ == "__main__":
    unittest.main()
