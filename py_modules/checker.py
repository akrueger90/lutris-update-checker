"""Decides whether a game has an update or a new DLC.

What is known about a game is kept in an entry:
  steam_id     the game on Steam, None as long as it isn't certain
  candidates   what the search found, for the user to choose from
  ignored      the user doesn't want this game checked
  confirmed    the build the user has said is the installed one
  known_dlcs   DLCs that were there already, or that the user was told about
  told_build   the build the user was told about
  result       the last answer, see check()
"""
import time
from typing import Any, Dict, List, Optional

import game_files
from stores import Gog, RateLimited, Steam, StoreError, normal

# Files are often packed some time before Steam publishes them
GRACE = 2 * 86400
# So much older than Steam's build that the version may be old although the files were written later
OLD_PROGRAM = 60 * 86400


def match_steam(name: str, found: List[Dict[str, Any]]) -> Optional[int]:
    """The search result with the same title, if there is exactly one."""
    same = [f["id"] for f in found if normal(f["name"]) == normal(name)]
    return same[0] if len(same) == 1 else None


def judge(files: Dict[str, Any], build: Dict[str, Any], confirmed: Optional[str], now: float) -> str:
    """"update", "maybe" or "current" for a game compared by date.

    If every file is older than Steam's build, a newer one is out for certain.
    The other way round proves less: files can get the date of the installation,
    so an old version installed recently looks new. The date inside of the .exe
    helps there, but an update doesn't have to change the .exe.
    """
    if build["id"] == confirmed:
        return "current"
    if build["date"] > files["files_date"] + GRACE:
        return "update"
    built = files["built"] or 0
    # Some compilers fill in a random number instead of a date
    if 946684800 < built < now and build["date"] > built + OLD_PROGRAM:
        return "maybe"
    return "current"


def check(game: Dict[str, str], entry: Dict[str, Any], steam: Steam, gog: Gog,
          now: Optional[float] = None) -> List[Dict[str, Any]]:
    """Look up one game, update its entry, and return what to tell the user."""
    now = now or time.time()
    try:
        files = game_files.inspect(game["exe"], game["prefix"])
    except OSError:
        # For example because its drive isn't connected. Keep the last answer.
        return []
    result: Dict[str, Any] = {
        "installed": None if files["version_is_engine"] else files["version"],
        "files_date": files["files_date"], "checked": int(now),
    }
    news = None
    if files["gog_id"] and files["gog_build"]:
        try:
            news = _check_gog(files, entry, result, gog)
        except RateLimited:
            raise
        except StoreError:
            pass  # Steam can still answer
    if news is None:
        news = _check_steam(game, files, entry, result, steam, now)
    entry["result"] = result
    return [{"key": game["key"], "name": game["name"], **n} for n in news]


def _new_dlcs(entry: Dict[str, Any], store: str, ids: List[str]) -> List[str]:
    """DLCs that weren't there before. The first look only remembers them."""
    known = entry.setdefault("known_dlcs", {})
    if store not in known:
        known[store] = list(ids)
        return []
    return [i for i in ids if i not in known[store]]


def _tell_update(entry: Dict[str, Any], result: Dict[str, Any]) -> List[Dict[str, Any]]:
    if result["status"] != "update" or entry.get("told_build") == result["build"]:
        return []
    entry["told_build"] = result["build"]
    notes = result.get("notes")
    if notes and notes["date"] < result["files_date"]:
        notes = None  # about a version that is installed already
    return [{"kind": "update", "text": result["latest"] or (notes["title"] if notes else "")}]


def _check_gog(files: Dict[str, Any], entry: Dict[str, Any], result: Dict[str, Any],
               gog: Gog) -> Optional[List[Dict[str, Any]]]:
    builds = gog.builds(files["gog_id"])
    installed = next((b for b in builds if b["id"] == files["gog_build"]), None)
    if not installed:
        return None
    newest = builds[0]
    result.update(source="gog", build=newest["id"], latest=newest["version"], latest_date=newest["date"],
                  installed=installed["version"] or result["installed"],
                  status="update" if newest["date"] > installed["date"] else "current")
    dlcs = gog.dlcs(files["gog_id"])
    result["dlcs"] = [d["name"] for d in dlcs if d["id"] not in files["gog_dlcs"]]
    news = _tell_update(entry, result)
    new = _new_dlcs(entry, "gog", [d["id"] for d in dlcs])
    entry["known_dlcs"]["gog"] += new
    return news + [{"kind": "dlc", "text": d["name"]} for d in dlcs
                   if d["id"] in new and d["id"] not in files["gog_dlcs"]]


def _check_steam(game: Dict[str, str], files: Dict[str, Any], entry: Dict[str, Any], result: Dict[str, Any],
                 steam: Steam, now: float) -> List[Dict[str, Any]]:
    if not entry.get("steam_id"):
        entry["steam_id"] = files["steam_id"]
    if not entry["steam_id"]:
        found = steam.search(game["name"])
        entry["steam_id"] = match_steam(game["name"], found)
        entry["candidates"] = found[:8]
    appid = entry["steam_id"]
    if not appid:
        result.update(source=None, status="unknown")
        return []
    build = steam.build(appid)
    details = steam.details(appid) or {}
    notes = steam.patch_notes(appid)
    if build:
        status = judge(files, build, entry.get("confirmed"), now)
        result.update(build=build["id"], latest_date=build["date"], status=status)
    else:
        result.update(build=None, latest_date=None, status="unknown")
    result.update(source="steam", steam_name=details.get("name"), latest=None, notes=notes,
                  dlc_count=len(details.get("dlc") or []))
    news = _tell_update(entry, result)
    if "dlc" in details or details:
        known_before = "steam" in entry.get("known_dlcs", {})
        for dlc in _new_dlcs(entry, "steam", [str(d) for d in details.get("dlc") or []]):
            info = steam.details(int(dlc)) or {}
            # An announced DLC is told about once it is out
            if not info or (info.get("release_date") or {}).get("coming_soon"):
                continue
            entry["known_dlcs"]["steam"].append(dlc)
            if known_before and info.get("type") == "dlc":
                news.append({"kind": "dlc", "text": info["name"]})
    return news
