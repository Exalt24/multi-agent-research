"""A page that opens its socket after the run started must still see every step (no model, key or network needed).

Run from backend/:  python -m pytest test_late_join.py -q

The run starts when the request comes in and the page connects a moment later, so a fast first agent had finished before anyone
was listening and its card stayed "Queued" for the whole run.
"""
import asyncio
import json
import random

from app.api import websocket as ws_module


class StandInSocket:
    def __init__(self):
        self.got = []

    async def accept(self):
        pass

    async def send_text(self, text):
        self.got.append(json.loads(text))


def seen(socket):
    return [m["n"] for m in socket.got]


def test_a_late_page_gets_the_earlier_steps_first_and_each_message_once():
    async def scenario():
        manager = ws_module.WebSocketManager()
        await manager.send_update("run", {"n": 1})
        await manager.send_update("run", {"n": 2})
        page = StandInSocket()
        await manager.connect(page, "run")
        await manager.send_update("run", {"n": 3})
        return page

    assert seen(asyncio.run(scenario())) == [1, 2, 3]


def test_a_page_sees_only_its_own_run():
    async def scenario():
        manager = ws_module.WebSocketManager()
        await manager.send_update("other", {"n": 9})
        page = StandInSocket()
        await manager.connect(page, "run")
        return page

    assert seen(asyncio.run(scenario())) == []


class FlakySocket(StandInSocket):
    """Fails on its Nth send, the way a tab closed mid-replay or mid-run does."""

    def __init__(self, fail_at):
        super().__init__()
        self.fail_at = fail_at

    async def send_text(self, text):
        if len(self.got) == self.fail_at:
            raise ConnectionError("tab closed")
        await super().send_text(text)


async def random_world(seed, manager):
    """Runs, pages joining at any moment, pages leaving and pages breaking. Returns what a healthy page missed or saw twice."""
    rng = random.Random(seed)
    sent, pages = {}, []
    for n in range(120):
        run = f"run{rng.randrange(4)}"
        step = rng.random()
        if step < 0.6:
            sent.setdefault(run, []).append(n)
            await manager.send_update(run, {"n": n})
        elif step < 0.9:
            page = FlakySocket(rng.randrange(6)) if rng.random() < 0.3 else StandInSocket()
            try:
                await manager.connect(page, run)
            except ConnectionError:
                continue
            pages.append((run, page, False))
        elif pages:
            i = rng.randrange(len(pages))
            run, page, _ = pages[i]
            await manager.disconnect(page, run)
            pages[i] = (run, page, len(seen(page)))
    wrong = []
    for run, page, left_after in pages:
        want = sent.get(run, [])
        got = seen(page)
        if isinstance(page, FlakySocket):
            want = want[: len(got)]  # a broken tab may stop early, but what it did get has no gap and no repeat
        elif left_after is not False:
            want = want[:left_after]
        if got != want:
            wrong.append((seed, run, got, want))
    return wrong


def test_random_worlds_every_page_sees_its_run_whole_in_order_and_once():
    async def scenario():
        return [w for seed in range(200) for w in await random_world(seed, ws_module.WebSocketManager())]

    assert asyncio.run(scenario()) == []


def test_the_random_worlds_fail_when_nothing_is_replayed():
    class Forgets(dict):
        def get(self, key, default=None):
            return default

    async def scenario():
        manager = ws_module.WebSocketManager()
        manager.history = Forgets()
        return await random_world(1, manager)

    assert asyncio.run(scenario())


def test_only_the_newest_runs_are_kept():
    async def scenario():
        manager = ws_module.WebSocketManager()
        for i in range(ws_module.MAX_SESSIONS_KEPT + 3):
            await manager.send_update(str(i), {"n": i})
        return manager

    manager = asyncio.run(scenario())
    assert len(manager.history) == ws_module.MAX_SESSIONS_KEPT
    assert "0" not in manager.history and str(ws_module.MAX_SESSIONS_KEPT + 2) in manager.history
