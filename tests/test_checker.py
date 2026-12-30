import asyncio
import json
import logging
import os
import sqlite3
import struct
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "py_modules")]
decky = types.ModuleType("decky")
decky.logger = logging.getLogger("decky")


async def _emit(*_):
    pass
decky.emit = _emit
sys.modules["decky"] = decky

import checker  # noqa: E402
import game_files  # noqa: E402
import lutris_library  # noqa: E402
import main  # noqa: E402
import pe_version  # noqa: E402
import stores  # noqa: E402
import update_service  # noqa: E402

DAY = 86400
NOW = 1_790_000_000


def exe(version="1.2.3", built=NOW - 100 * DAY):
    """A minimal 64-bit program with a version resource."""
    key = "ProductVersion\0".encode("utf-16-le")
    blob = b"\0" * 6 + key + b"\0" * (-(6 + len(key)) % 4) + f"{version}\0".encode("utf-16-le")
    rva = 0x1000
    rsrc = b"".join(struct.pack("<IIHHHHII", 0, 0, 0, 0, 0, 1, name, target) for name, target in
                    ((16, 0x80000018), (1, 0x80000030), (1033, 0x48)))
    rsrc += struct.pack("<IIII", rva + 0x58, len(blob), 0, 0) + blob
    head = bytearray(0x200)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    struct.pack_into("<4sHHIIIHH", head, 0x40, b"PE\0\0", 0x8664, 1, built, 0, 0, 240, 0)
    struct.pack_into("<H", head, 0x58, 0x20B)
    struct.pack_into("<I", head, 0x58 + 112 + 16, rva)
    struct.pack_into("<8sIIII", head, 0x58 + 240, b".rsrc", len(rsrc), rva, len(rsrc), 0x200)
    return bytes(head) + rsrc


@pytest.fixture
def add(tmp_path):
    def make(name="Quest", folder=None, age=50, **kw):
        folder = folder or tmp_path / "Games" / name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "game.exe"
        path.write_bytes(exe(**kw))
        os.utime(path, (NOW - age * DAY,) * 2)
        return {"key": "native:1", "name": name, "exe": str(path), "prefix": ""}
    return make


class Web:
    """Answers like the stores do."""

    def __init__(self, build_age=10, dlcs=(), build="100"):
        self.build_age, self.dlcs, self.build, self.calls = build_age, list(dlcs), build, []
        self.search = [{"type": "app", "id": 7, "name": "Quest™"}, {"type": "app", "id": 8, "name": "Quest 2"}]
        self.soon = set()

    def __call__(self, url):
        self.calls.append(url)
        if "storesearch" in url:
            return {"items": self.search}
        if "steamcmd" in url:
            return {"data": {"7": {"depots": {"branches": {"public": {
                "buildid": self.build, "timeupdated": str(NOW - self.build_age * DAY)}}}}}}
        if "GetNews" in url:
            return {"appnews": {"newsitems": [{"title": "Sale!", "date": NOW}, {"title": "Patch 1.3", "date": NOW, "tags": ["patchnotes"]}]}}
        if "appids=7&" in url:
            return {"7": {"success": True, "data": {"name": "Quest", "type": "game", "dlc": self.dlcs}}}
        if "appdetails" in url:
            appid = url.split("appids=")[1].split("&")[0]
            return {appid: {"success": True, "data": {"name": f"DLC {appid}", "type": "dlc",
                                                      "release_date": {"coming_soon": int(appid) in self.soon}}}}
        if "content-system" in url:
            return {"items": [
                {"build_id": "b2", "version_name": "1.3", "date_published": "2026-05-02T10:00:00+0000", "public": True, "branch": None},
                {"build_id": "beta", "version_name": "2.0", "date_published": "2026-06-02T10:00:00+0000", "public": True, "branch": "beta"},
                {"build_id": "b1", "version_name": "1.2", "date_published": "2026-01-02T10:00:00+0000", "public": True, "branch": None}]}
        if "api.gog.com" in url:
            return {"expanded_dlcs": [{"id": 21, "title": "Owned"}, {"id": 22, "title": "Missing"}]}
        raise AssertionError(url)


def check(game, entry, web):
    return checker.check(game, entry, stores.Steam(web), stores.Gog(web), NOW)


def test_reads_version_and_date_from_exe(add):
    assert pe_version.read(add()["exe"]) == {"version": "1.2.3", "built": NOW - 100 * DAY}


@pytest.mark.parametrize("content", [b"", b"MZ", b"MZ" + b"\xff" * 200, b"#!/bin/sh\n" * 30, exe()[:0x210], exe()[:0x160]])
def test_damaged_exe_is_no_problem(tmp_path, content):
    path = tmp_path / "x.exe"
    path.write_bytes(content)
    assert pe_version.read(str(path))["version"] is None


def test_update_is_told_once(add):
    game, entry, web = add(), {}, Web()
    assert [n["kind"] for n in check(game, entry, web)] == ["update"]
    assert entry["result"]["status"] == "update" and entry["result"]["notes"]["title"] == "Patch 1.3"
    assert check(game, entry, web) == []
    web.build, web.build_age = "101", 1
    assert len(check(game, entry, web)) == 1


def test_recently_installed_is_current(add):
    entry = {}
    assert check(add(age=5, built=NOW - 30 * DAY), entry, Web()) == []
    assert entry["result"]["status"] == "current"


def test_old_program_installed_recently_is_only_maybe(add):
    entry = {}
    assert check(add(age=5, built=NOW - 400 * DAY), entry, Web()) == []
    assert entry["result"]["status"] == "maybe"


def test_confirmed_build_is_current_until_the_next(add):
    game, entry, web = add(), {"confirmed": "100"}, Web()
    assert check(game, entry, web) == [] and entry["result"]["status"] == "current"
    web.build = "101"
    assert len(check(game, entry, web)) == 1


def test_new_dlc_only_after_first_look_and_release(add):
    game, entry, web = add(age=5), {}, Web(dlcs=[11])
    assert check(game, entry, web) == []
    web.dlcs, web.soon = [11, 12, 13], {13}
    assert [n["text"] for n in check(game, entry, web)] == ["DLC 12"]
    web.soon = set()
    assert [n["text"] for n in check(game, entry, web)] == ["DLC 13"]
    assert check(game, entry, web) == []


def test_ambiguous_name_is_left_to_the_user(add):
    entry, web = {}, Web()
    web.search = [{"type": "app", "id": 8, "name": "Quest 2"}]
    assert check(add(), entry, web) == []
    assert entry["result"]["status"] == "unknown" and entry["candidates"][0]["id"] == 8


def test_steam_appid_file_wins_over_search(add):
    game = add()
    (Path(game["exe"]).parent / "steam_appid.txt").write_text("7\n")
    assert game_files.inspect(game["exe"])["steam_id"] is None  # too short to be one
    (Path(game["exe"]).parent / "steam_appid.txt").write_text("1234\n")
    assert game_files.inspect(game["exe"])["steam_id"] == 1234


def test_gog_compares_builds(add):
    game, entry = add(age=1), {}
    folder = Path(game["exe"]).parent
    for gid, extra in (("20", {"buildId": "b1"}), ("21", {})):
        (folder / f"goggame-{gid}.info").write_text(json.dumps({"gameId": gid, "rootGameId": "20", **extra}))
    news = check(game, entry, Web())
    assert [(n["kind"], n["text"]) for n in news] == [("update", "1.3")]
    assert entry["result"]["installed"] == "1.2" and entry["result"]["dlcs"] == ["Missing"]


def test_missing_drive_keeps_last_answer(add):
    game, entry = add(), {"result": {"status": "update"}}
    os.unlink(game["exe"])
    assert check(game, entry, Web()) == [] and entry["result"] == {"status": "update"}


def test_unreal_layout_uses_whole_folder(add, tmp_path):
    root = tmp_path / "Games" / "Quest"
    (root / "Engine").mkdir(parents=True)
    game = add(folder=root / "Quest" / "Binaries" / "Win64")
    assert game_files.game_folder(game["exe"], "") == root


def test_titles():
    assert stores.normal("The Witcher® III: Wild Hunt") == stores.normal("the witcher 3 - wild hunt")
    assert stores.normal("Quest") != stores.normal("Quest Deluxe Edition")


def test_plugin_from_lutris_to_news(add, tmp_path, monkeypatch):
    game = add()
    data = tmp_path / ".local" / "share" / "lutris"
    (data / "games").mkdir(parents=True)
    with sqlite3.connect(data / "pga.db") as con:
        con.execute("CREATE TABLE games (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, runner TEXT, directory TEXT, installed INTEGER, configpath TEXT)")
        con.execute("INSERT INTO games VALUES (1,'Quest','quest','wine','',1,'quest-1'),(2,'Native','native','linux','',1,'native-1')")
    (data / "games" / "quest-1.yml").write_text(f"game:\n  exe: {game['exe']}\n")
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "settings")
    web = Web()
    monkeypatch.setattr(update_service, "Steam", lambda: stores.Steam(web))
    monkeypatch.setattr(update_service, "Gog", lambda: stores.Gog(web))

    async def go():
        plugin = update_service.Service()
        await plugin.start()
        await plugin.check_all()
        overview = await plugin.get_overview()
        assert [g["name"] for g in overview["games"]] == ["Quest"] and overview["last_check"]
        await plugin.stop()
        again = update_service.Service()  # news survive a restart, and are handed out once
        await again.start()
        assert len(await again.get_news()) == 1
        await again.news_shown([n["id"] for n in await again.get_news()])
        assert await again.get_news() == []
        await again.confirm_current("native:1")
        assert (await again.get_overview())["games"][0]["result"]["status"] == "current"
        await again.stop()
    asyncio.run(go())
    assert json.loads((tmp_path / "settings" / "games.json").read_text())["games"]["native:1"]["steam_id"] == 7


def test_patch_notes_without_the_tag_and_no_previews():
    titles = [("REDstreams: Update 2.6 is coming!", None), ("Check out what's coming", ["patchnotes"]),
              ("A new keycap has arrived!", None), ("Patch 2.51 hits Quest!", ["mod_reviewed"])]
    items = [{"title": t, "date": 1, "tags": tags} for t, tags in titles]
    steam = stores.Steam(lambda _: {"appnews": {"newsitems": items}})
    assert steam.patch_notes(7)["title"] == "Patch 2.51 hits Quest!"


def test_steam_answers_when_gog_fails(add):
    game, entry, web = add(), {}, Web()
    (Path(game["exe"]).parent / "goggame-20.info").write_text(json.dumps({"gameId": "20", "buildId": "b1"}))

    def get(url):
        if "gog.com" in url:
            raise stores.StoreError("HTTP 500")
        return web(url)
    assert len(check(game, entry, get)) == 1 and entry["result"]["source"] == "steam"


def test_broken_second_lutris_install_doesnt_hide_the_games(tmp_path):
    good = tmp_path / ".local" / "share" / "lutris"
    bad = tmp_path / ".var" / "app" / "net.lutris.Lutris" / "data" / "lutris"
    (good / "games").mkdir(parents=True)
    bad.mkdir(parents=True)
    sqlite3.connect(bad / "pga.db").execute("CREATE TABLE other (id)")
    with pytest.raises(sqlite3.Error):  # nothing readable at all is worth a message
        lutris_library.installed_games(tmp_path)
    with sqlite3.connect(good / "pga.db") as con:
        con.execute("CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, directory TEXT, installed INTEGER, configpath TEXT)")
        con.execute("INSERT INTO games VALUES (1,'Quest','quest','wine','',1,'quest-1')")
    (good / "games" / "quest-1.yml").write_text("game:\n  exe: /x/game.exe\n")
    assert [g["name"] for g in lutris_library.installed_games(tmp_path)] == ["Quest"]


def test_interrupted_check_goes_on_where_it_stopped(tmp_path, monkeypatch):
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")
    games = [{"key": str(i), "name": f"G{i}", "exe": "", "prefix": ""} for i in range(3)]
    asked, limited = [], {"G1"}

    def fake(game, entry, *_):
        if game["name"] in limited:
            raise stores.RateLimited("HTTP 429")
        asked.append(game["name"])
        entry["result"] = {"checked": update_service.time.time()}
        return []
    monkeypatch.setattr(update_service.checker, "check", fake)
    monkeypatch.setattr(update_service, "PAUSE", 0)
    monkeypatch.setattr(update_service.Service, "_games", staticmethod(lambda: games))

    async def go():
        plugin = update_service.Service()
        await plugin.start()
        await plugin.check_all(skip_recent=True)
        first = await plugin.get_overview()
        assert first["error"] and not first["last_check"] and not first["checking"]
        limited.clear()
        await plugin.check_all(skip_recent=True)
        assert asked == ["G0", "G1", "G2"] and (await plugin.get_overview())["last_check"]
        await plugin.stop()
    asyncio.run(go())


def ask(method="get_overview"):
    async def go():
        plugin = main.Plugin()
        await plugin._main()
        try:
            answer = await plugin.ask("t1", method)
            assert answer["token"] == "t1"
            return answer
        finally:
            await plugin._unload()
    return asyncio.run(go())


def test_plugin_says_why_it_cant_start(monkeypatch):
    def broken(_):
        raise ImportError("no module named ssl")
    monkeypatch.setattr(main.importlib, "import_module", broken)
    assert "no module named ssl" in ask()["problem"]


def test_plugin_says_where_it_hangs(tmp_path, monkeypatch):
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")
    assert ask()["value"]["games"] == [] and "Unknown" in ask("stop")["problem"]
    monkeypatch.setattr(main, "ANSWER_TIME", 0.1)
    monkeypatch.setattr(update_service.lutris_library, "installed_games", lambda _: update_service.time.sleep(0.5))
    assert "sleep" in ask()["problem"]


def test_installed_programs_dont_replace_the_plugins_modules(tmp_path):
    """Bazzite has Lutris installed as a Python package, which Decky's Python finds as well."""
    names = [p.stem for p in (ROOT / "py_modules").iterdir() if p.name != "__pycache__"]
    assert "lutris" not in names
    for name in names:
        (tmp_path / f"{name}.py").write_text("raise ImportError('the wrong one')")
    (tmp_path / "decky.py").write_text("import logging\nlogger = logging.getLogger()")
    code = (f"import sys; sys.path[:0] = [{str(tmp_path)!r}]; sys.path.append({str(ROOT / 'py_modules')!r})\n"
            f"import importlib.util as u; s = u.spec_from_file_location('_', {str(ROOT / 'main.py')!r})\n"
            "m = u.module_from_spec(s); s.loader.exec_module(m); import update_service, yaml; print(yaml.__file__)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert str(ROOT) in done.stdout, done.stderr
