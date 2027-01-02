"""Tests for the local hometable web UI (build_snapshot / generate / server)."""

import asyncio
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from eventrunner import web
from eventrunner.runtime import EventRunner


def _snapshot():
    async def main():
        er = EventRunner()
        er.backend.seed_demo_house()
        await er.refresh_registry()
        return web.build_snapshot(er)

    return asyncio.run(main())


def _start_server(snapshot, refresher=None):
    handler = type("_H", (web._Handler,), {"snapshot": snapshot, "refresher": refresher})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_port}"


def _post(base, path, payload):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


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
    assert [e["id"] for e in light["entities"]] == ["light.kitchen"]


def test_build_snapshot_color_light_capabilities():
    async def main():
        er = EventRunner()
        b = er.backend
        b.register_device("dev1", name="Star")
        b.register_entity("light.bedroom_windows", device_id="dev1")
        b.set_state(
            "light.bedroom_windows",
            "on",
            {"supported_color_modes": ["hs", "color_temp"], "effect_list": ["colorloop", "none"]},
        )
        await er.refresh_registry()
        return web.build_snapshot(er)

    snap = asyncio.run(main())
    dev = snap["rooms"][0]["devices"][0]
    assert dev["writable"] == ["color", "temperature", "effect", "brightness", "value"]
    assert dev["color_modes"] == ["hs", "color_temp"]
    ent = dev["entities"][0]
    assert ent["id"] == "light.bedroom_windows"
    assert ent["state"] == "on"
    assert ent["attributes"]["supported_color_modes"] == ["hs", "color_temp"]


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


def test_serve_devices_and_generate():
    httpd, base = _start_server(_snapshot())
    try:
        with urllib.request.urlopen(base + "/api/devices") as resp:
            data = json.loads(resp.read())
        assert data["rooms"]

        out = _post(
            base,
            "/api/generate",
            {
                "rooms": [
                    {
                        "identifier": "kitchen",
                        "devices": [
                            {"id": "device_id=dev1", "identifier": "light", "type": "light"}
                        ],
                    }
                ]
            },
        )
        assert "kitchen = {" in out["code"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_refresh_endpoint():
    calls = []

    def refresher():
        calls.append(1)
        return {"rooms": [{"name": "Kitchen", "identifier": "kitchen", "devices": []}]}

    httpd, base = _start_server(_snapshot(), refresher)
    try:
        with urllib.request.urlopen(base + "/api/refresh") as resp:
            data = json.loads(resp.read())
        assert data["rooms"][0]["name"] == "Kitchen"

        with urllib.request.urlopen(base + "/api/devices") as resp:
            data2 = json.loads(resp.read())
        assert data2["rooms"][0]["name"] == "Kitchen"
        assert calls == [1]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_save_endpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    httpd, base = _start_server(_snapshot())
    try:
        out = _post(base, "/api/save", {"code": "-- hi\n", "path": "out/hometable.es"})
        assert out["saved"] == "out/hometable.es"
        assert (tmp_path / "out" / "hometable.es").read_text() == "-- hi\n"

        with pytest.raises(urllib.error.HTTPError) as exc:
            _post(base, "/api/save", {"code": "x", "path": "../evil.es"})
        assert exc.value.code == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
