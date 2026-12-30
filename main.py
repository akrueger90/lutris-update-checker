"""What Decky starts. Does as little as possible itself, so that it can always say what went wrong."""
import os
import sys

try:
    # The panel reads this through Decky if the service gives no answer at all
    LOG = open(os.path.join(os.environ["DECKY_PLUGIN_RUNTIME_DIR"], "start.log"), "w", encoding="utf-8", buffering=1)
except (KeyError, OSError):
    LOG = open(os.devnull, "w", encoding="utf-8")


def note(text: str) -> None:
    if LOG.tell() < 200_000:  # the start matters most, and something may fail again and again
        LOG.write(text.rstrip() + "\n")


note(f"Python {sys.version.split()[0]}, Decky {os.environ.get('DECKY_VERSION')}, started")

import asyncio  # noqa: E402
import faulthandler  # noqa: E402
import importlib  # noqa: E402
import traceback  # noqa: E402
from typing import Any, Dict  # noqa: E402

import decky  # noqa: E402

# Decky puts this folder last. Programs installed on the device come before it then,
# and on Bazzite Decky's Python finds them, such as Lutris itself or another PyYAML.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "py_modules"))

faulthandler.enable(LOG)  # writes down where it was if the whole process crashes
note("Imports done")

ANSWER_TIME = 10  # the panel gives up after 16 seconds
# All of them can be asked for twice, as the panel repeats a question that got no answer
METHODS = ("get_overview", "start_check", "get_news", "news_shown", "confirm_current", "set_ignored", "search_steam",
           "set_steam_id")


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
        self._problem = ""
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
        if self._problem and self._starting.done():
            self._starting = asyncio.create_task(self._start())  # perhaps it works this time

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

    async def ask(self, token: str, method: str, *args: Any) -> Dict[str, Any]:
        """The one way the panel talks to the service.

        The token goes back with the answer, so that the panel notices an answer
        that belongs to another call. Problems are values, because Decky 4.0.0
        loses the text of errors on their way to the panel.
        """
        if method not in METHODS:
            return {"token": token, "problem": f"Unknown method {method}"}
        try:
            return {"token": token, "value": await self._call(method, *args)}
        except Exception as e:
            return {"token": token, "problem": f"{type(e).__name__}: {e}"}


def _end_of(text: str) -> str:
    """The part of a traceback that says the most, short enough for the panel."""
    return " | ".join(line.strip() for line in text.strip().splitlines()[-6:])[-500:]


def _where_threads_are() -> str:
    """The code each thread but this one is stuck in."""
    here = sys._getframe()
    found = ""
    for frame in sys._current_frames().values():
        if frame is here:
            continue
        stack = traceback.format_stack(frame)
        end = "".join(stack[-3:])
        if "update_service" in "".join(stack) or "importlib" in end:
            found += end
    return found or "No thread is working on it."
