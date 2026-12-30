"""What the files of an installed game say about its version and where it is from."""
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple, TypedDict

import pe_version

# Folders that hold several games or the whole Windows drive, so a game's own folder is below them
_SHARED = {"drive_c", "program files", "program files (x86)", "games", "gog games", "common", "users", "windows"}
# Files that come with the game. Saves, logs and settings change while playing.
_GAME_FILES = (".exe", ".dll", ".pak", ".ucas", ".utoc", ".assets", ".bundle", ".pck", ".bdt", ".rpf", ".forge", ".arc")
_INNER = {"binaries", "win64", "win32", "bin", "x64", "x86", "bin64", "bin32", "system", "wingdk", "retail"}
_MAX_FILES = 20000


class Files(TypedDict):
    version: Optional[str]
    version_is_engine: bool
    built: Optional[int]
    files_date: int
    steam_id: Optional[int]
    gog_id: Optional[str]
    gog_build: Optional[str]
    gog_dlcs: List[str]


def game_folder(exe: str, prefix: str) -> Path:
    """The game's own folder: where the .exe is, or above it if that is a folder such as Binaries/Win64."""
    folder = Path(exe).parent
    while folder.name.lower() in _INNER or (folder / "Binaries").is_dir() and folder.parent.name:
        parent = folder.parent
        if parent.name.lower() in _SHARED or str(parent) in (prefix, str(Path.home()), "/"):
            break
        if folder.name.lower() not in _INNER and not (parent / "Engine").is_dir():
            break
        folder = parent
    return folder


def _walk(folder: Path, prefix: str) -> Iterator[Tuple[str, str]]:
    count = 0
    for root, dirs, files in os.walk(folder):
        # A prefix inside of the game's folder is Wine's, not the game's
        # Sorted, so that a very big game is cut off at the same place every time.
        dirs[:] = [d for d in sorted(dirs) if os.path.join(root, d) != prefix and d not in ("drive_c", "dosdevices")]
        for name in files:
            count += 1
            if count > _MAX_FILES:
                return
            yield root, name


def inspect(exe: str, prefix: str = "") -> Files:
    """Facts about an installed game. Raises OSError if its .exe can't be reached."""
    os.stat(exe)
    folder = game_folder(exe, prefix)
    # An .exe lying directly in a shared folder says nothing about its neighbours
    alone = folder.name.lower() in _SHARED or str(folder) == prefix
    newest = os.stat(exe).st_mtime
    steam_id = None
    gog: Dict[str, Dict[str, Any]] = {}
    unity = False
    for root, name in () if alone else _walk(folder, prefix):
        lower = name.lower()
        path = os.path.join(root, name)
        try:
            if lower == "steam_appid.txt":
                match = re.match(r"\s*(\d{2,8})\b", Path(path).read_text("utf-8", "replace"))
                # 480 is Valve's example game, used as a stand-in
                if match and match[1] != "480":
                    steam_id = int(match[1])
            elif re.fullmatch(r"goggame-\d+\.info", lower):
                info = json.loads(Path(path).read_text("utf-8-sig"))
                gog[str(info["gameId"])] = info
            elif lower == "unityplayer.dll":
                unity = True
            if lower.endswith(_GAME_FILES):
                newest = max(newest, os.stat(path).st_mtime)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    main = next((i for g, i in gog.items() if str(i.get("rootGameId", g)) == g), None)
    program = pe_version.read(exe)
    return {
        "version": program["version"],
        # Unity writes its own version into the .exe, not the game's
        "version_is_engine": unity and bool(re.match(r"(20\d\d|6000|[45])\.\d", program["version"] or "")),
        "built": program["built"],
        "files_date": int(newest),
        "steam_id": steam_id,
        "gog_id": str(main["gameId"]) if main else None,
        "gog_build": str(main["buildId"]) if main and main.get("buildId") else None,
        "gog_dlcs": [g for g, i in gog.items() if i is not main],
    }
