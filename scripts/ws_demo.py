"""Live demo: drive real Home Assistant over WebSocket and watch events flow into rules.

Usage:
    HASS_TOKEN=<long-lived-access-token> python scripts/ws_demo.py
"""

import asyncio
import os
import sys

from eventrunner.hass.ws import WebsocketHass
from eventrunner.runtime import EventRunner

URL = "ws://localhost:8123/api/websocket"


async def main() -> None:
    token = os.environ.get("HASS_TOKEN")
    if not token:
        sys.exit(
            "Set HASS_TOKEN to a long-lived access token "
            "(HASS → your profile → Security → Long-lived access tokens → Create token)."
        )

    ws = WebsocketHass(URL, token)
    er = EventRunner(backend=ws)

    # 1. Fetch current state (populates the local cache).
    states = await ws.get_states()
    virtual = sorted(s for s in states if "virtual" in s)
    print("virtual entities:", virtual)

    # 2. Register a rule that fires when the virtual light turns on.
    rule = er.rule("light.virtual_device_2:isOn => return 'light turned on!'")

    # 3. Give the state_changed subscription a moment to be established.
    await asyncio.sleep(1)

    # 4. Force a real state change: off, then on.
    await ws.call_service("light", "turn_off", {"entity_id": "light.virtual_device_2"})
    await asyncio.sleep(0.5)
    await ws.call_service("light", "turn_on", {"entity_id": "light.virtual_device_2"})

    # 5. The state_changed event comes back over the socket, the rule fires.
    await asyncio.sleep(1)
    print("rule result:", rule.result)


if __name__ == "__main__":
    asyncio.run(main())
