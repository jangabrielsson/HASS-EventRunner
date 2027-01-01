"""Iterator-loop tests, ported from EventRunner7's ``test/expr/control.lua``."""

import asyncio

import pytest

from eventrunner.engine import Evaluator


@pytest.fixture
def er():
    return Evaluator()


def test_ipairs_sum_values(er):
    assert er.eval("local s=0; for _,v in ipairs({10,20,30}) do s=s+v end; return s") == 60


def test_ipairs_sum_indices(er):
    assert er.eval("local s=0; for i,v in ipairs({10,20,30}) do s=s+i end; return s") == 6  # 1+2+3


def test_pairs_count_entries(er):
    assert er.eval("local n=0; for k,v in pairs({a=1,b=2,c=3}) do n=n+1 end; return n") == 3


def test_pairs_over_table_visits_both_parts(er):
    # Table with both an array and a hash part: pairs visits all entries.
    assert er.eval("local n=0; for k,v in pairs({10, 20, x=30}) do n=n+1 end; return n") == 3


def test_async_ipairs_loop_does_not_await_generator():
    # Regression: the async codegen wraps ``ipairs(...)`` in ``maybe_await``;
    # it must iterate the generator, not await it.
    async def main():
        er = Evaluator()
        return await er.eval_async(
            "local s=0; for _,v in ipairs({10,20,30}) do s=s+v end; return s"
        )

    assert asyncio.run(main()) == 60
