"""Asks Steam and GOG what the newest version of a game is, and which DLCs there are."""
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

Fetch = Callable[[str], Any]


class StoreError(Exception):
    """A store can't be asked right now."""


class RateLimited(StoreError):
    """A store wants fewer requests."""


def fetch(url: str) -> Any:
    # Decky brings its own Python, which doesn't find SteamOS' certificates by itself
    cafile = next((p for p in ("/etc/ssl/certs/ca-certificates.crt", "/etc/ssl/cert.pem") if os.path.exists(p)), None)
    request = urllib.request.Request(url, headers={"User-Agent": "lutris-update-checker"})
    try:
        context = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or cafile)
        with urllib.request.urlopen(request, timeout=20, context=context) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        raise (RateLimited if e.code in (403, 429) else StoreError)(f"HTTP {e.code}") from e
    except (OSError, ValueError) as e:
        raise StoreError(str(e)) from e


_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}


def normal(title: str) -> str:
    """A title reduced to what has to match: "The Witcher® III" and "the witcher 3" are the same."""
    title = re.sub(r"[™®©'’]", "", title.lower().replace("&", " and "))
    return " ".join(_ROMAN.get(w, w) for w in re.findall(r"\w+", title))


_PATCH = re.compile(r"\b(patch|hotfix|update|version)\W{0,3}v?\d|\bpatch ?notes?\b", re.I)
_PREVIEW = re.compile(r"\bcoming\b", re.I)


class Steam:
    def __init__(self, get: Fetch = fetch):
        self.get = get

    def search(self, name: str) -> List[Dict[str, Any]]:
        term = urllib.parse.quote(re.sub(r"[™®©]", "", name))
        found = self.get(f"https://store.steampowered.com/api/storesearch/?term={term}&l=english&cc=DE")
        items = (found or {}).get("items") or []
        return [{"id": int(i["id"]), "name": i["name"]} for i in items if i.get("type", "app") == "app"]

    def build(self, appid: int) -> Optional[Dict[str, Any]]:
        """The build everybody gets, as { id, date }."""
        info = self.get(f"https://api.steamcmd.net/v1/info/{appid}")
        try:
            app = info["data"][str(appid)]
            public = app["depots"]["branches"]["public"]
            return {"id": str(public["buildid"]), "date": int(public["timeupdated"])}
        except (KeyError, TypeError, ValueError):
            return None

    def details(self, appid: int) -> Optional[Dict[str, Any]]:
        found = self.get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=german&cc=DE")
        entry = (found or {}).get(str(appid)) or {}
        return entry.get("data") if entry.get("success") else None

    def patch_notes(self, appid: int) -> Optional[Dict[str, Any]]:
        """The newest announcement that looks like patch notes, as { title, date }."""
        found = self.get("https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
                         f"?appid={appid}&count=20&maxlength=1&feeds=steam_community_announcements")
        for item in ((found or {}).get("appnews") or {}).get("newsitems") or []:
            # Many patch notes lack Steam's tag for them, and some previews have it
            if _PREVIEW.search(item["title"]):
                continue
            if _PATCH.search(item["title"]) or "patchnotes" in (item.get("tags") or []):
                return {"title": item["title"], "date": int(item["date"])}
        return None


class Gog:
    def __init__(self, get: Fetch = fetch):
        self.get = get

    def builds(self, product: str) -> List[Dict[str, Any]]:
        """Published builds as { id, version, date }, newest first."""
        found = self.get(f"https://content-system.gog.com/products/{product}/os/windows/builds?generation=2")
        builds = [
            {"id": str(b["build_id"]), "version": b.get("version_name") or "", "date": _date(b["date_published"])}
            for b in (found or {}).get("items") or [] if b.get("public", True) and not b.get("branch")
        ]
        return sorted(builds, key=lambda b: b["date"], reverse=True)

    def dlcs(self, product: str) -> List[Dict[str, str]]:
        found = self.get(f"https://api.gog.com/products/{product}?expand=expanded_dlcs")
        return [{"id": str(d["id"]), "name": d["title"]} for d in (found or {}).get("expanded_dlcs") or []]


def _date(text: str) -> int:
    return int(datetime.fromisoformat(text[:19]).replace(tzinfo=timezone.utc).timestamp())
