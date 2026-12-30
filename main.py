"""What Decky starts. Does as little as possible itself, so that it can always say what went wrong."""
import asyncio
import importlib
import sys
import traceback
from typing import Any, Dict, List

import decky

ANSWER_TIME = 10  # the panel gives up after 15 seconds


class Plugin:
    async def _main(self) -> None:
        self._service: Any = None
        self._problem = ""
        self._starting = asyncio.create_task(self._start())

    async def _start(self) -> None:
        try:
            # In a thread, so that Decky gets an answer even if this never finishes
            module = await asyncio.to_thread(importlib.import_module, "update_service")
            service = module.Service()
            await service.start()
            self._service = service
        except Exception:
            self._problem = traceback.format_exc()
            decky.logger.error("The service can't start:\n%s", self._problem)

    async def _unload(self) -> None:
        self._starting.cancel()
        if self._service:
            await self._service.stop()

    async def _call(self, method: str, *args: Any) -> Any:
        async def answer() -> Any:
            await asyncio.shield(self._starting)
            if self._problem:
                raise RuntimeError(_end_of(self._problem))
            return await getattr(self._service, method)(*args)
        try:
            return await asyncio.wait_for(answer(), ANSWER_TIME)
        except asyncio.TimeoutError:
            where = _where_threads_are()
            decky.logger.error("%s takes too long:\n%s", method, where)
            raise RuntimeError(f"{method}: > {ANSWER_TIME} s. {_end_of(where)}") from None
        except Exception:
            decky.logger.exception("%s failed", method)
            raise

    async def get_overview(self) -> Dict[str, Any]:
        return await self._call("get_overview")

    async def start_check(self) -> None:
        await self._call("start_check")

    async def take_news(self) -> List[Dict[str, Any]]:
        return await self._call("take_news")

    async def confirm_current(self, key: str) -> None:
        await self._call("confirm_current", key)

    async def set_ignored(self, key: str, ignored: bool) -> None:
        await self._call("set_ignored", key, ignored)

    async def set_steam_id(self, key: str, appid: int) -> None:
        await self._call("set_steam_id", key, appid)


def _end_of(text: str) -> str:
    """The part of a traceback that says the most, short enough for the panel."""
    return " | ".join(line.strip() for line in text.strip().splitlines()[-6:])[-500:]


def _where_threads_are() -> str:
    """The code each thread but this one is stuck in."""
    here = sys._getframe()
    return "".join(
        "".join(traceback.format_stack(frame)[-3:]) for frame in sys._current_frames().values()
        if frame is not here and "update_service" in "".join(traceback.format_stack(frame))
        or frame is not here and "importlib" in "".join(traceback.format_stack(frame)[-3:])
    ) or "No thread is working on it."
