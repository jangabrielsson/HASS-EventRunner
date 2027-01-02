"""Shared pytest fixtures.

The CLI owns logging for the ``eventrunner`` logger (``cli._configure_logging``)
and mutates module-global state: the logger level/propagate flag/handlers and
``cli._logging_configured``. Isolate that per test so one command's ``--quiet``
or handler setup can't leak into the next test.
"""

import logging

import pytest

from eventrunner import cli


@pytest.fixture(autouse=True)
def _isolate_eventrunner_logging():
    logger = logging.getLogger("eventrunner")
    saved = (
        logger.level,
        logger.propagate,
        list(logger.handlers),
        cli._logging_configured,
    )
    yield
    logger.setLevel(saved[0])
    logger.propagate = saved[1]
    logger.handlers[:] = saved[2]
    cli._logging_configured = saved[3]
