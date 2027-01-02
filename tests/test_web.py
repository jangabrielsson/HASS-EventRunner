"""Tests for the local hometable web UI (build_snapshot / generate / server)."""

import asyncio
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from eventrunner import web
from eventrunner.runtime import EventRunner


def _snapshot():
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        return web.build_snapshot(er)

    return asyncio.run(main())


def test_build_snapshot_groups_devices_with_commands():
    snap = _snapshot()
    rooms = {r["name"]: r for r in snap["rooms"]}
    assert "Kitchen" in rooms and "Living room" in rooms

    kitchen = rooms["Kitchen"]
    devices = {d["name"]: d for d in kitchen["devices"]}
    light = devices["Light"]
    assert light["identifier"] == "light"
    assert light["type"] == "light"
    assert "on" in light["actions"] and "toggle" in light["actions"]
    assert "light.kitchen" in light["entities"]


def test_generate_hometable():
    payload = {
        "rooms": [
            {
                "identifier": "kitchen",
                "devices": [
                    {"id": "device_id=dev1", "identifier": "köksö", "type": "light"},
                ],
            }
        ]
    }
    code = web.generate(payload)
    assert "kitchen = {" in code
    assert "  köksö = 'device_id=dev1',  -- light" in code


def test_serve_endpoints():
    snap = _snapshot()
    handler = type("_H", (web._Handler,), {"snapshot": snap})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_port
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/devices") as resp:
            data = json.loads(resp.read())
        assert data["rooms"]

        payload = json.dumps(
            {
                "rooms": [
                    {
                        "identifier": "kitchen",
                        "devices": [
                            {"id": "device_id=dev1", "identifier": "light", "type": "light"}
                        ],
                    }
                ]
            }
        ).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            out = json.loads(resp.read())
        assert "kitchen = {" in out["code"]
    finally:
        httpd.shutdown()
        httpd.server_close()
