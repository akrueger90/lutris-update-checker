"""What Decky starts. Does as little as possible itself, so that it can always say what went wrong."""
import os
import sys

try:
    # The panel reads this through Decky if the service gives no answer at all
    LOG = open(os.path.join(os.environ["DECKY_PLUGIN_RUNTIME_DIR"], "start.log"), "w", encoding="utf-8", buffering=1)
except (KeyError, OSError):
    LOG = open(os.devnull, "w", encoding="utf-8")


def note(text: str) -> None:
    LOG.write(text.rstrip() + "\n")


note(f"Python {sys.version.split()[0]}, Decky {os.environ.get('DECKY_VERSION')}, started")

import asyncio  # noqa: E402
import faulthandler  # noqa: E402
import importlib  # noqa: E402
import traceback  # noqa: E402
from typing import Any, Dict, List  # noqa: E402

import decky  # noqa: E402

faulthandler.enable(LOG)  # writes down where it was if the whole process crashes
note("Imports done")

ANSWER_TIME = 10  # the panel gives up after 15 seconds


class Plugin:
    async def _main(self) -> None:
        self._service: Any = None
        self._problem = ""
        self._starting = asyncio.create_task(self._start())
        self._watching = asyncio.create_task(self._watch())

    async def _watch(self) -> None:
        """For the first minutes, write down what blocks the service if it stops reacting."""
        for _ in range(60):
            faulthandler.dump_traceback_later(8, file=LOG)
            await asyncio.sleep(3)
        faulthandler.cancel_dump_traceback_later()

    async def _start(self) -> None:
        try:
            # In a thread, so that Decky gets an answer even if this never finishes
            module = await asyncio.to_thread(importlib.import_module, "update_service")
            service = module.Service()
            await service.start()
            self._service = service
            note("Service is running")
        except Exception:
            self._problem = traceback.format_exc()
            note(self._problem)
            decky.logger.error("The service can't start:\n%s", self._problem)

    async def _unload(self) -> None:
        self._starting.cancel()
        self._watching.cancel()
        faulthandler.cancel_dump_traceback_later()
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
            note(f"{method} takes too long: {where}")
            decky.logger.error("%s takes too long:\n%s", method, where)
            raise RuntimeError(f"{method}: > {ANSWER_TIME} s. {_end_of(where)}") from None
        except Exception:
            note(f"{method} failed: {traceback.format_exc()}")
            decky.logger.exception("%s failed", method)
            raise

    async def get_overview(self) -> Dict[str, Any]:
        # As a value, because Decky 4.0.0 loses the text of errors on their way to the panel
        try:
            return await self._call("get_overview")
        except Exception as e:
            return {"problem": f"{type(e).__name__}: {e}"}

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
