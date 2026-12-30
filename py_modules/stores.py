"""Asks Steam and GOG what the newest version of a game is, and which DLCs there are."""
import http.client
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, TypedDict

Fetch = Callable[[str], Any]


class Dlc(TypedDict):
    id: str
    name: str
    released: bool


class StoreError(Exception):
    """A store doesn't answer, or not in a way that makes sense."""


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
        raise (RateLimited if e.code == 429 else StoreError)(f"HTTP {e.code}") from e
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise StoreError(str(e) or type(e).__name__) from e


_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}


def normal(title: str) -> str:
    """A title reduced to what has to match: "The Witcher® III" and "the witcher 3" are the same."""
    title = re.sub(r"[™®©'’]", "", title.lower().replace("&", " and "))
    return " ".join(_ROMAN.get(w, w) for w in re.findall(r"\w+", title))


_PATCH = re.compile(r"\b(patch|hotfix|update|version)\W{0,3}v?\d|\bpatch ?notes?\b", re.I)
_PREVIEW = re.compile(r"\bcoming\b", re.I)


_DLC = 4  # Steam's number for DLCs, as soundtracks and the like are in the same list


class Steam:
    def __init__(self, get: Fetch = fetch):
        self.get = get

    def search(self, name: str) -> List[Dict[str, Any]]:
        term = urllib.parse.quote(re.sub(r"[™®©]", "", name))
        found = self.get(f"https://store.steampowered.com/api/storesearch/?term={term}&l=english&cc=DE")
        items = (found or {}).get("items") or []
        return [{"id": int(i["id"]), "name": i["name"]} for i in items if i.get("type", "app") == "app"][:10]

    def build(self, appid: int) -> Optional[Dict[str, Any]]:
        """The build everybody gets, as { id, date }."""
        info = self.get(f"https://api.steamcmd.net/v1/info/{appid}")
        try:
            app = info["data"][str(appid)]
            public = app["depots"]["branches"]["public"]
            return {"id": str(public["buildid"]), "date": int(public["timeupdated"])}
        except (KeyError, TypeError, ValueError):
            return None

    def details(self, appid: int) -> Dict[str, Any]:
        """The game's page in the store. Empty if it has none (any more)."""
        found = self.get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=german&cc=DE")
        if not isinstance(found, dict):  # Steam says "null" if it is asked too often
            raise RateLimited("Steam: null")
        entry = found.get(str(appid)) or {}
        return entry.get("data") or {} if entry.get("success") else {}

    def dlcs(self, details: Dict[str, Any]) -> Optional[List[Dlc]]:
        """The DLCs named on a game's page. None if there is no page."""
        if not details:
            return None
        ids = details.get("dlc") or []
        found: List[Dlc] = []
        for i in range(0, len(ids), 100):
            query = urllib.parse.quote(json.dumps({
                "ids": [{"appid": int(appid)} for appid in ids[i:i + 100]],
                "context": {"language": "german", "country_code": "DE"},
                "data_request": {"include_release": True},
            }))
            answer = self.get(f"https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json={query}")
            for item in ((answer or {}).get("response") or {}).get("store_items") or []:
                if item.get("success") == 1 and item.get("type") == _DLC:
                    found.append({"id": str(item["id"]), "name": item["name"],
                                  "released": not (item.get("release") or {}).get("is_coming_soon")})
        return found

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

    def dlcs(self, product: str) -> List[Dlc]:
        found = self.get(f"https://api.gog.com/products/{product}?expand=expanded_dlcs")
        return [
            {"id": str(d["id"]), "name": d["title"],
             "released": not d.get("is_pre_order") and _date(d.get("release_date") or "1970-01-01") <= time.time()}
            for d in (found or {}).get("expanded_dlcs") or []
        ]


def _date(text: str) -> int:
    return int(datetime.fromisoformat(text[:19]).replace(tzinfo=timezone.utc).timestamp())
