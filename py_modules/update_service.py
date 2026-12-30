import asyncio
import copy
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Coroutine, Dict, List
from uuid import uuid4

import decky

import checker
import lutris_library
from checker import Entry, News
from lutris_library import Game
from stores import Gog, RateLimited, Steam

INTERVAL = 24 * 3600
RECENT = 20 * 3600  # a check that was cut short goes on with the games it is still missing
WAKE = 1800  # how often to look whether something is due. Short, because a sleeping Deck doesn't count the time.
RETRIES = 3  # for single games that failed, until the next daily check
GIVE_UP = 3  # so many failures in a row mean that the network or a store is down
ALL, FAILED = "all", "failed"
PAUSE = 2.0  # seconds between games, to go easy on the stores
# The panel translates it and shows these games in a group, see backend.ts
NO_FILES = "The game's files can't be reached. Is the drive connected?"


def _within(seconds: float, stamp: float) -> bool:
    return 0 <= time.time() - stamp < seconds  # a stamp from the future comes from a wrong clock


class Service:
    async def start(self) -> None:
        self._file = Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "games.json"
        self._take_over()
        self._state: Dict[str, Any] = self._load()
        self._error = ""  # why the last check stopped early
        self._retries = 0
        self._progress: Dict[str, Any] = {}
        self._checks: Dict[asyncio.Task, str] = {}  # running and waiting ones: ALL, FAILED or the key of a game
        self._one_at_a_time = asyncio.Lock()
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        for task in (self._loop_task, *self._checks):
            task.cancel()

    def _take_over(self) -> None:
        """Up to 0.1.0-test.7 the plugin had another name, so its data is in another folder."""
        old = self._file.parent.parent / "LutrisUpdateChecker" / self._file.name
        if self._file.exists() or not old.is_file():
            return
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old, self._file)
        except OSError:
            decky.logger.exception("Can't take over %s", old)

    def _load(self) -> Dict[str, Any]:
        try:
            state = json.loads(self._file.read_text("utf-8"))
            return {
                "games": {k: dict(v) for k, v in state["games"].items()},
                "last_check": float(state["last_check"]),
                "news": [{"id": uuid4().hex, **n} for n in state["news"]],
            }
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            decky.logger.exception("Can't read %s, starting afresh", self._file)
            try:  # it has the user's choices in it
                os.replace(self._file, self._file.with_suffix(".broken"))
            except OSError:
                pass
        return {"games": {}, "last_check": 0, "news": []}

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state), "utf-8")
        os.replace(tmp, self._file)

    @staticmethod
    def _games() -> List[Game]:
        return lutris_library.installed_games(Path(decky.DECKY_USER_HOME))

    def _entry(self, key: str) -> Entry:
        return self._state["games"].setdefault(key, {})

    # When to check

    async def _loop(self) -> None:
        await asyncio.sleep(60)  # let Steam start and the network connect
        while True:
            try:
                await self._check_what_is_due()
            except Exception:
                decky.logger.exception("The daily check failed")
            await asyncio.sleep(WAKE)

    async def _check_what_is_due(self) -> None:
        if not _within(INTERVAL, self._state["last_check"]):
            await self._start(self.check_all(skip_recent=True), ALL)
        elif self._retries:
            self._retries -= 1
            await self._start(self._check_failed(), FAILED)
        else:
            await self._start(self._check_failed(only_reconnected=True), FAILED)

    def _start(self, check: Coroutine, what: str) -> asyncio.Task:
        """Run a check in the background, or let it wait for the one that is running."""
        async def run() -> None:
            try:
                await check
            except Exception:
                decky.logger.exception("A check failed")
            finally:
                self._checks.pop(task, None)
            await decky.emit("check_finished")
        task = asyncio.create_task(run())
        self._checks[task] = what
        return task

    def _start_game(self, key: str) -> None:
        if key not in self._checks.values():
            self._start(self._check_game(key), key)

    # Checking

    async def check_all(self, skip_recent: bool = False) -> None:
        async with self._one_at_a_time:
            self._error = ""
            games = await asyncio.to_thread(self._games)
            if skip_recent:
                games = [g for g in games if not self._is_recent(g)]
            # So that a few games that always fail can't keep the others from being checked
            games.sort(key=lambda g: "problem" in self._entry(g["key"]))
            self._error = await self._check(games)
            if not self._error:
                self._state["last_check"] = time.time()
                self._retries = RETRIES
                self._save()

    async def _check_failed(self, only_reconnected: bool = False) -> None:
        async with self._one_at_a_time:
            failed = []
            for game in await asyncio.to_thread(self._games):
                problem = self._entry(game["key"]).get("problem")
                if problem == NO_FILES and os.path.exists(game["exe"]) or \
                        problem and problem != NO_FILES and not only_reconnected:
                    failed.append(game)
            await self._check(failed)

    async def _check_game(self, key: str) -> None:
        async with self._one_at_a_time:
            games = await asyncio.to_thread(self._games)
            # A check that was running already may have included it
            await self._check([g for g in games if g["key"] == key and not self._is_recent(g)])

    def _is_recent(self, game: Game) -> bool:
        entry = self._entry(game["key"])
        return self._is_same(game, entry) and _within(RECENT, (entry.get("result") or {}).get("checked", 0))

    @staticmethod
    def _is_same(game: Game, entry: Entry) -> bool:
        """Lutris gives the number of a removed game to a new one. A renamed game keeps its .exe."""
        return entry.get("name") in (None, game["name"]) or entry.get("exe") == game["exe"]

    async def _check(self, games: List[Game]) -> str:
        """Check games one after the other. Returns why, if the stores can't be asked at the moment."""
        problem = ""
        asked = failures = in_a_row = 0
        try:
            for i, game in enumerate(games):
                entry = self._entry(game["key"])
                if not self._is_same(game, entry):
                    entry.clear()
                entry.update(name=game["name"], exe=game["exe"])
                if entry.get("ignored"):
                    continue
                self._progress = {"done": i, "total": len(games), "name": game["name"]}
                await decky.emit("overview_changed")
                if asked:
                    await asyncio.sleep(PAUSE)
                asked += 1
                try:
                    await self._check_one(game)
                    in_a_row = 0
                    continue
                except Exception as e:
                    decky.logger.warning("Checking %s failed", game["name"], exc_info=True)
                    problem = str(e) or type(e).__name__
                    limited = isinstance(e, RateLimited)
                self._entry(game["key"])["problem"] = problem
                self._save()
                failures += 1
                in_a_row += 1
                if limited or in_a_row == GIVE_UP:
                    return problem
            return problem if failures == asked else ""
        finally:
            self._progress = {}
            self._save()

    async def _check_one(self, game: Game) -> None:
        while True:
            before = copy.deepcopy(self._entry(game["key"]))
            if before.get("ignored"):
                return
            entry = copy.deepcopy(before)
            entry.pop("problem", None)
            news: List[News] = []
            try:
                news = await asyncio.to_thread(checker.check, game, entry, Steam(), Gog())
            except OSError:
                # Keep the last answer
                entry = {**before, "problem": NO_FILES}
            if self._entry(game["key"]) == before:
                break
            # The user has decided something in the meantime, so the answer may be wrong now
        self._state["games"][game["key"]] = entry
        self._state["news"] += [{"id": uuid4().hex, **n} for n in news]
        self._save()

    # What the panel asks for

    async def start_check(self) -> None:
        """Check now, without making the panel wait for it."""
        if ALL not in self._checks.values():
            self._start(self.check_all(), ALL)

    async def get_overview(self) -> Dict[str, Any]:
        shown = ("steam_id", "candidates", "ignored", "problem", "exe", "result")
        games = await asyncio.to_thread(self._games)
        return {
            "checking": bool(self._checks), "error": self._error, "progress": self._progress,
            "last_check": self._state["last_check"],
            "games": [
                {**{k: v for k, v in self._state["games"].get(g["key"], {}).items() if k in shown},
                 "key": g["key"], "name": g["name"]}
                for g in games
            ],
        }

    async def get_news(self) -> List[News]:
        """What to notify the user about. Kept until news_shown, in case the answer gets lost."""
        return self._state["news"]

    async def news_shown(self, ids: List[str]) -> None:
        self._state["news"] = [n for n in self._state["news"] if n["id"] not in ids]
        self._save()

    def _drop_news(self, key: str) -> None:
        self._state["news"] = [n for n in self._state["news"] if n["key"] != key]

    async def confirm_current(self, key: str, build: str) -> None:
        """The user says that this build is the installed one."""
        entry = self._entry(key)
        entry["confirmed"] = build
        result = entry.get("result")
        if result and result.get("build") == build:
            result["status"] = "current"
        self._save()

    async def set_ignored(self, key: str, ignored: bool) -> None:
        entry = self._entry(key)
        entry["ignored"] = ignored
        if ignored:
            self._drop_news(key)
        elif not _within(RECENT, (entry.get("result") or {}).get("checked", 0)):
            self._start_game(key)
        self._save()

    async def search_steam(self, text: str) -> List[Dict[str, Any]]:
        """Games on Steam with this title, or with this number."""
        text = text.strip()
        found = await asyncio.to_thread(Steam().search, text) if text else []
        if text.isdecimal():
            details = await asyncio.to_thread(Steam().details, int(text))
            if details:
                found.insert(0, {"id": int(text), "name": details["name"]})
        return found

    async def set_steam_id(self, key: str, appid: int) -> None:
        """The user has chosen which game on Steam this is."""
        entry = self._entry(key)
        if entry.get("steam_id") == appid and ("result" in entry or key in self._checks.values()):
            return
        for old in ("confirmed", "seen", "known_dlcs", "told_build", "problem", "result"):
            entry.pop(old, None)
        entry["steam_id"] = int(appid)
        self._drop_news(key)
        self._save()
        self._start_game(key)
