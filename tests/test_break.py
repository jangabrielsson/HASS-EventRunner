"""Ordered dispatch + BREAK tests (ER7 semantics)."""

import asyncio

from eventrunner.builtins import BREAK
from eventrunner.runtime import EventRunner


async def drain(n: int = 5):
    for _ in range(n):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


def test_all_matching_rules_fire_in_order():
    async def main():
        er = EventRunner()
        order = []
        er.triggerVars.a = 0
        r1 = er.rule("a == 1 => return 'one'")
        r2 = er.rule("a == 1 => return 'two'")
        r1.on_done = order.append
        r2.on_done = order.append

        er.triggerVars.a = 1
        await drain()

        assert order == ["one", "two"]

    run(main())


def test_break_stops_subsequent_rules():
    async def main():
        er = EventRunner()
        er.triggerVars.a = 0
        r1 = er.rule("a == 1 => return BREAK")
        r2 = er.rule("a == 1 => return 'two'")

        er.triggerVars.a = 1
        await drain()

        assert r1.result is BREAK
        assert r2.result is None  # never fired

    run(main())


def test_break_only_stops_same_trigger():
    async def main():
        er = EventRunner()
        er.triggerVars.a = 0
        er.triggerVars.b = 0
        er.rule("a == 1 => return BREAK")       # first for 'a'
        r2 = er.rule("a == 1 => return 'two'")   # stopped by the rule above
        rb = er.rule("b == 1 => return 'bee'")   # a different trigger

        er.triggerVars.a = 1
        er.triggerVars.b = 1
        await drain()

        assert r2.result is None       # BREAK on 'a' stopped it
        assert rb.result == "bee"      # 'b' is unaffected

    run(main())
