"""Reads which Windows games Lutris has installed. Never writes anything."""
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

import yaml


def _locations(home: Path) -> List[Dict[str, Any]]:
    app = home / ".var" / "app" / "net.lutris.Lutris"
    found = []
    for kind, config, data in (
        ("flatpak", app / "config" / "lutris", app / "data" / "lutris"),
        ("native", home / ".config" / "lutris", home / ".local" / "share" / "lutris"),
    ):
        # Newer versions keep the configs in the data folder, unless the older folder exists
        root = config if config.exists() else data
        found.append({"kind": kind, "games": root / "games", "db": data / "pga.db"})
    return found


def _config_file(games_dir: Path, row: Dict[str, Any]) -> Path | None:
    if row.get("configpath"):
        path = games_dir / f"{row['configpath']}.yml"
        return path if path.is_file() else None
    slug = row.get("slug")
    if not slug or not games_dir.is_dir():
        return None
    pattern = re.compile(re.escape(slug) + r"-\d+\.yml")
    matches = [p for p in games_dir.iterdir() if pattern.fullmatch(p.name)]
    return matches[0] if len(matches) == 1 else None


def installed_games(home: Path) -> List[Dict[str, str]]:
    """Installed wine games as { key, name, exe, prefix }."""
    games = []
    for loc in _locations(home):
        if not loc["db"].is_file():
            continue
        con = sqlite3.connect(f"{loc['db'].absolute().as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            con.row_factory = sqlite3.Row
            rows = [dict(r) for r in con.execute("SELECT * FROM games WHERE installed = 1 AND runner = 'wine'")]
        finally:
            con.close()
        for row in rows:
            path = _config_file(loc["games"], row)
            if not path:
                continue
            try:
                config = yaml.safe_load(path.read_text(encoding="utf-8"))
                game = config["game"]
                exe = os.path.expanduser(str(game["exe"]))
            except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
                continue
            prefix = os.path.expanduser(str(game.get("prefix") or ""))
            if not os.path.isabs(exe):
                base = str(game.get("working_dir") or prefix or row.get("directory") or "")
                exe = os.path.join(os.path.expanduser(base), exe)
            games.append({
                "key": f"{loc['kind']}:{row['id']}",
                "name": row.get("name") or row.get("slug") or "?",
                "exe": os.path.normpath(exe),
                "prefix": os.path.normpath(prefix) if prefix else "",
            })
    return games
