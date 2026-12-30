"""Decides whether a game has an update or a new DLC."""
import time
from typing import Any, Dict, List, Optional, Set, Tuple, TypedDict

import game_files
from game_files import Files
from lutris_library import Game
from stores import Dlc, Gog, RateLimited, Steam, StoreError, normal

# Files are often packed some time before Steam publishes them
GRACE = 2 * 86400
# So much older than Steam's build that the version may be old although the files were written later
OLD_PROGRAM = 60 * 86400


class Result(TypedDict, total=False):
    """The last answer about a game. The panel shows it."""
    status: str  # "update", "maybe", "current" or "unknown"
    source: Optional[str]  # "steam", "gog", or None if the game wasn't found
    checked: int
    installed: Optional[str]
    files_date: int
    build: Optional[str]
    latest: Optional[str]
    latest_date: Optional[int]
    notes: Optional[Dict[str, Any]]
    steam_name: Optional[str]
    dlcs: List[str]  # the ones that aren't installed, only known for GOG
    dlc_count: int
    dlc_problem: str


class Entry(TypedDict, total=False):
    """What is known about a game."""
    name: str  # in Lutris, to notice when its number belongs to another game
    exe: str
    steam_id: Optional[int]  # None as long as it isn't certain
    candidates: List[Dict[str, Any]]  # what the search found, for the user to choose from
    ignored: bool  # the user doesn't want this game checked
    confirmed: str  # the build the user has said is the installed one
    seen: Dict[str, int]  # the build that was the newest one when these files were first checked
    known_dlcs: Dict[str, List[str]]  # released DLCs that were there already, or that the user was told about
    told_build: str  # the build the user was told about
    problem: str  # why the last check failed
    result: Result


class News(TypedDict, total=False):
    id: str
    key: str
    name: str
    kind: str  # "update" or "dlc"
    text: str


def match_steam(name: str, found: List[Dict[str, Any]]) -> Optional[int]:
    """The search result with the same title, if there is exactly one."""
    title = normal(name)
    same = [f["id"] for f in found if title and normal(f["name"]) == title]
    return same[0] if len(same) == 1 else None


def judge(files: Files, build: Dict[str, Any], entry: Entry, now: float) -> str:
    """"update", "maybe" or "current" for a game compared by date.

    If every file is older than Steam's build, a newer one is out for certain.
    The other way round proves less: files can get the date of the installation,
    so an old version installed recently looks new. Two things help there. A build
    that came out while the files stayed the same is newer than them. And the
    date inside of the .exe may be old, but an update doesn't have to change the .exe.
    """
    if build["id"] == entry.get("confirmed"):
        return "current"
    seen = entry.get("seen")
    if seen and seen["files_date"] == files["files_date"] and build["date"] > seen["build_date"]:
        return "update"
    if build["date"] > files["files_date"] + GRACE:
        return "update"
    built = files["built"] or 0
    # Some compilers fill in a random number instead of a date
    if 946684800 < built < now and build["date"] > built + OLD_PROGRAM:
        return "maybe"
    return "current"


def check(game: Game, entry: Entry, steam: Steam, gog: Gog, now: Optional[float] = None) -> List[News]:
    """Look up one game, update its entry, and return what to tell the user.

    Raises OSError if the game's files can't be reached, and StoreError if a store doesn't answer.
    The entry may be half updated then, so give it a copy.
    """
    now = now or time.time()
    files = game_files.inspect(game["exe"], game["prefix"])
    before = entry.get("result") or {}
    result: Result = {
        "installed": None if files["version_is_engine"] else files["version"],
        "files_date": files["files_date"], "checked": int(now),
    }
    dlcs = _ask_gog(files, entry, result, gog) or _ask_steam(game, files, entry, result, steam, now)
    if before.get("status") == "update" and before.get("source") != result["source"]:
        entry["told_build"] = result.get("build") or ""  # the same update, seen by another store
    entry["result"] = result
    news = _update_news(entry, result) + _dlc_news(entry, result["source"], *dlcs)
    return [{"key": game["key"], "name": game["name"], **n} for n in news]


# The DLCs of a game, and the ids of the ones that are installed. None for the DLCs if nobody knows them.
Dlcs = Tuple[Optional[List[Dlc]], Set[str]]


def _update_news(entry: Entry, result: Result) -> List[News]:
    if result["status"] != "update" or entry.get("told_build") == result["build"]:
        return []
    entry["told_build"] = result["build"]
    notes = result.get("notes")
    if notes and notes["date"] < result["files_date"]:
        notes = None  # about a version that is installed already
    return [{"kind": "update", "text": result["latest"] or (notes["title"] if notes else "")}]


def _dlc_news(entry: Entry, store: Optional[str], dlcs: Optional[List[Dlc]], installed: Set[str]) -> List[News]:
    """DLCs that came out since the last look. The first look only remembers them."""
    if store is None or dlcs is None:
        return []
    known_dlcs = entry.setdefault("known_dlcs", {})
    first = store not in known_dlcs
    # An announced DLC is told about once it is out
    known = set(known_dlcs.get(store, [])) - {d["id"] for d in dlcs if not d["released"]}
    out = [d for d in dlcs if d["released"]]
    known_dlcs[store] = sorted(known | {d["id"] for d in out})
    if first:
        return []
    return [{"kind": "dlc", "text": d["name"]} for d in out if d["id"] not in known | installed]


def _ask_gog(files: Files, entry: Entry, result: Result, gog: Gog) -> Optional[Dlcs]:
    """Fill in the result. None if GOG can't say anything about this game."""
    product = files["gog_id"]
    if not product or not files["gog_build"]:
        return None
    try:
        builds = gog.builds(product)
    except StoreError as e:
        # Steam can still answer, but not in turns with GOG
        if isinstance(e, RateLimited) or (entry.get("result") or {}).get("source") == "gog":
            raise
        return None
    installed = next((b for b in builds if b["id"] == files["gog_build"]), None)
    if not installed:
        return None
    newest = builds[0]
    result.update(source="gog", build=newest["id"], latest=newest["version"], latest_date=newest["date"],
                  installed=installed["version"] or result["installed"],
                  status="update" if newest["date"] > installed["date"] else "current")
    owned = set(files["gog_dlcs"])
    try:
        dlcs = gog.dlcs(product)
    except RateLimited:
        raise
    except StoreError as e:
        result["dlc_problem"] = str(e)
        return None, owned
    result["dlcs"] = [d["name"] for d in dlcs if d["released"] and d["id"] not in owned]
    return dlcs, owned


def _ask_steam(game: Game, files: Files, entry: Entry, result: Result, steam: Steam, now: float) -> Dlcs:
    """Fill in the result."""
    if not entry.get("steam_id"):
        entry["steam_id"] = files["steam_id"]
    if not entry["steam_id"]:
        found = steam.search(game["name"])
        entry["steam_id"] = match_steam(game["name"], found)
        entry["candidates"] = found
    appid = entry["steam_id"]
    if not appid:
        result.update(source=None, status="unknown")
        return None, set()
    result.update(source="steam", status="unknown", build=None, latest=None, latest_date=None)
    build = steam.build(appid)
    if build:
        result.update(build=build["id"], latest_date=build["date"], status=judge(files, build, entry, now))
        if (entry.get("seen") or {}).get("files_date") != files["files_date"]:
            entry["seen"] = {"files_date": files["files_date"], "build_date": build["date"]}
    try:
        result["notes"] = steam.patch_notes(appid)
    except StoreError:
        pass  # only an extra
    try:
        details = steam.details(appid)
        result["steam_name"] = details.get("name")
        dlcs = steam.dlcs(details)
    except RateLimited:
        raise
    except StoreError as e:
        result["dlc_problem"] = str(e)
        return None, set()
    if dlcs is not None:
        result["dlc_count"] = sum(d["released"] for d in dlcs)
    return dlcs, set()
