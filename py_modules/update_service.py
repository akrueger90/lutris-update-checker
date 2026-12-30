import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List
from uuid import uuid4

import decky

import checker
import lutris_library
from stores import Gog, RateLimited, Steam, StoreError

INTERVAL = 24 * 3600
RECENT = 20 * 3600  # a check that was cut short goes on with the games it is still missing
PAUSE = 2.0  # seconds between games, to go easy on the stores


class Service:
    async def start(self) -> None:
        self._file = Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "games.json"
        self._state: Dict[str, Any] = self._load()
        self._checking = False
        self._error = ""
        self._progress: Dict[str, Any] = {}
        self._about_to = False
        self._tasks: set = set()
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        for task in (self._loop_task, *self._tasks):
            task.cancel()

    def _start(self, work: Any) -> None:
        """Run in the background. Asyncio itself forgets tasks nobody holds on to."""
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _load(self) -> Dict[str, Any]:
        try:
            state = json.loads(self._file.read_text("utf-8"))
            return {"games": dict(state["games"]), "last_check": state["last_check"], "news": list(state["news"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {"games": {}, "last_check": 0, "news": []}

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state), "utf-8")
        os.replace(tmp, self._file)

    async def _loop(self) -> None:
        await asyncio.sleep(60)  # let Steam start and the network connect
        while True:
            if time.time() - self._state["last_check"] >= INTERVAL:
                await self.check_all(skip_recent=True)
            # Short, because a sleeping Deck doesn't count the time
            await asyncio.sleep(1800)

    @staticmethod
    def _games() -> List[Dict[str, str]]:
        return lutris_library.installed_games(Path(decky.DECKY_USER_HOME))

    def _entry(self, key: str) -> Dict[str, Any]:
        return self._state["games"].setdefault(key, {})

    @staticmethod
    def _is_recent(entry: Dict[str, Any]) -> bool:
        return time.time() - (entry.get("result") or {}).get("checked", 0) < RECENT

    async def _check(self, games: List[Dict[str, str]], skip_recent: bool = False) -> bool:
        """Check games one after the other. False if it had to stop early."""
        if self._checking:
            return False
        self._checking = True
        self._error = ""
        done = True
        asked = False
        try:
            for i, game in enumerate(games):
                entry = self._entry(game["key"])
                # Lutris gives the number of a removed game to a new one
                if entry.get("name") not in (None, game["name"]):
                    entry.clear()
                entry["name"] = game["name"]
                self._progress = {"done": i, "total": len(games), "name": game["name"]}
                if entry.get("ignored") or skip_recent and self._is_recent(entry):
                    continue
                await decky.emit("game_checked")
                if asked:
                    await asyncio.sleep(PAUSE)
                asked = True
                try:
                    news = await asyncio.to_thread(checker.check, game, entry, Steam(), Gog())
                except RateLimited as e:
                    self._error, done = str(e), False
                    break
                except StoreError as e:
                    self._error, done = str(e), False
                    continue
                except Exception:
                    decky.logger.exception("Checking %s failed", game["name"])
                    continue
                self._state["news"] += news
                self._save()
        finally:
            self._checking = False
            self._progress = {}
        if self._error:
            decky.logger.warning("Not all games could be checked: %s", self._error)
        self._save()
        await decky.emit("check_finished")
        return done

    async def check_all(self, skip_recent: bool = False) -> None:
        try:
            games = await asyncio.to_thread(self._games)
        except Exception:
            decky.logger.exception("Can't read the Lutris library")
            await decky.emit("check_finished")
            return
        finally:
            self._about_to = False
        if await self._check(games, skip_recent):
            self._state["last_check"] = time.time()
            self._save()
            await decky.emit("game_checked")  # so that the panel shows the new date

    async def start_check(self) -> None:
        """Check now, without making the panel wait for it."""
        if not self._checking and not self._about_to:
            self._about_to = True  # until it has read the list of games
            self._start(self.check_all())

    async def get_overview(self) -> Dict[str, Any]:
        games = await asyncio.to_thread(self._games)
        return {
            "checking": self._checking or self._about_to, "error": self._error, "progress": self._progress,
            "last_check": self._state["last_check"],
            "games": [
                {**{k: v for k, v in self._state["games"].get(g["key"], {}).items()
                    if k in ("steam_id", "candidates", "ignored", "result")}, "key": g["key"], "name": g["name"]}
                for g in games
            ],
        }

    async def get_news(self) -> List[Dict[str, Any]]:
        """What to notify the user about. Kept until news_shown, in case the answer gets lost."""
        for item in self._state["news"]:
            item.setdefault("id", uuid4().hex)
        return self._state["news"]

    async def news_shown(self, ids: List[str]) -> None:
        self._state["news"] = [n for n in self._state["news"] if n.get("id") not in ids]
        self._save()

    async def confirm_current(self, key: str) -> None:
        """The user says that the newest build is the installed one."""
        entry = self._entry(key)
        result = entry.get("result")
        if result and result.get("build"):
            entry["confirmed"] = result["build"]
            result["status"] = "current"
            self._save()

    async def set_ignored(self, key: str, ignored: bool) -> None:
        self._entry(key)["ignored"] = ignored
        self._save()

    async def set_steam_id(self, key: str, appid: int) -> None:
        """The user has chosen which game on Steam this is."""
        entry = self._entry(key)
        for old in ("confirmed", "known_dlcs", "told_build", "result"):
            entry.pop(old, None)
        entry["steam_id"] = int(appid)
        self._save()
        game = next((g for g in await asyncio.to_thread(self._games) if g["key"] == key), None)
        if game:
            self._start(self._check_when_free(game))

    async def _check_when_free(self, game: Dict[str, str]) -> None:
        while self._checking:
            await asyncio.sleep(1)
        await self._check([game])
