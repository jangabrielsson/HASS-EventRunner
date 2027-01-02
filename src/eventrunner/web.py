"""Local web UI for authoring a hometable against a HASS device registry.

Zero runtime dependencies: a small stdlib HTTP server serves one self-contained
page plus two JSON endpoints. Read-only — it never commands devices and never
prints access tokens.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .device import to_identifier
from .table import Table


def _plain(value: Any) -> Any:
    """Convert a Table/dict/list tree to plain JSON-friendly Python."""
    if isinstance(value, Table):
        if value.hash:
            return {k: _plain(v) for k, v in value.hash.items()}
        return [_plain(v) for v in value.array]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _unique_id(base: str, used: set[str]) -> str:
    """Return ``base``, or ``base_2`` / ``base_3`` … when already used."""
    if base not in used:
        used.add(base)
        return base
    i = 2
    while f"{base}_{i}" in used:
        i += 1
    candidate = f"{base}_{i}"
    used.add(candidate)
    return candidate


def build_snapshot(er: Any) -> dict[str, Any]:
    """Return ``{rooms: [{name, identifier, devices: [...]}]}`` as plain JSON.

    Each device carries ``id``, ``name``, ``type``, ``actions``, ``props`` and
    ``entities``; ``identifier`` is the auto camelCase hometable name.
    """
    by_room: dict[str, list[dict[str, Any]]] = {}
    for dev in er.get_devices().array:
        room = str(dev.hash.get("room") or "No room")
        by_room.setdefault(room, []).append(
            {
                "id": dev.hash.get("id"),
                "name": dev.hash.get("name"),
                "type": dev.hash.get("type"),
                "actions": _plain(dev.hash.get("actions")) or [],
                "props": _plain(dev.hash.get("props")) or [],
                "entities": _plain(dev.hash.get("entities")) or [],
            }
        )

    rooms: list[dict[str, Any]] = []
    used_rooms: set[str] = set()
    for room_name in sorted(by_room):
        identifier = _unique_id(to_identifier(room_name), used_rooms)
        devices: list[dict[str, Any]] = []
        used_devices: set[str] = set()
        for dev in sorted(by_room[room_name], key=lambda d: str(d["name"])):
            dev = dict(dev)
            dev["identifier"] = _unique_id(to_identifier(str(dev["name"])), used_devices)
            devices.append(dev)
        rooms.append({"name": room_name, "identifier": identifier, "devices": devices})
    return {"rooms": rooms}


def generate(payload: dict[str, Any]) -> str:
    """Render a hometable ``.es`` from the page's selection payload."""
    lines = ["-- hometable (selected devices)"]
    used_rooms: set[str] = set()
    for room in payload.get("rooms", []):
        room_id = _unique_id(
            to_identifier(str(room.get("identifier") or room.get("name") or "room")),
            used_rooms,
        )
        devices = room.get("devices", [])
        lines.append(f"{room_id} = {{")
        used_devices: set[str] = set()
        for dev in devices:
            dev_id = _unique_id(
                to_identifier(str(dev.get("identifier") or dev.get("name") or "device")),
                used_devices,
            )
            dtype = dev.get("type")
            comment = f"  -- {dtype}" if dtype else ""
            lines.append(f"  {dev_id} = {dev.get('id', '')!r},{comment}")
        lines.append("}")
    return "\n".join(lines) + "\n"


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EventRunner hometable</title>
<style>
body { font-family: -apple-system, system-ui, sans-serif; max-width: 60rem;
       margin: 2rem auto; padding: 0 1rem; color: #1c2b3a; line-height: 1.5; }
h1 { margin-bottom: .2rem; }
.muted { color: #5b6b7a; }
section { margin: 1.5rem 0; padding: .75rem 1rem; border: 1px solid #dce6ee; border-radius: 8px; }
section h2 { margin: .2rem 0 .6rem; font-size: 1.05rem; font-weight: 600; }
.device { display: flex; gap: .5rem; align-items: center; padding: .25rem 0; }
.device .meta { color: #5b6b7a; font-size: .85rem; }
.device .cmds { font-size: .75rem; color: #0a6cff; }
input[type=text] { font-family: ui-monospace, Menlo, monospace; padding: .2rem .4rem;
                   border: 1px solid #b7c4cf; border-radius: 4px; }
.room-name, .dev-name { width: 12rem; }
.actions { position: sticky; bottom: 0; background: #fff; padding: .75rem 0;
           border-top: 1px solid #dce6ee; }
button { margin-right: .5rem; padding: .4rem .8rem; }
textarea { width: 100%; min-height: 18rem; font-family: ui-monospace, Menlo, monospace;
           margin-top: 1rem; }
</style>
</head>
<body>
<h1>EventRunner hometable</h1>
<p class="muted">Select devices, edit the hometable names, then generate and copy the .es code.</p>
<div id="rooms">Loading…</div>
<div class="actions">
  <button id="generate">Generate</button>
  <button id="copy">Copy</button>
  <button id="download">Download .es</button>
</div>
<textarea id="code" placeholder="generated hometable…" spellcheck="false"></textarea>

<script>
const roomsEl = document.getElementById('rooms');
const codeEl = document.getElementById('code');

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}

async function load() {
  const res = await fetch('/api/devices');
  const data = await res.json();
  roomsEl.innerHTML = '';
  data.rooms.forEach(room => {
    const sec = document.createElement('section');
    sec.innerHTML = `
      <h2>
        <input class="room-name" type="text" value="${esc(room.identifier)}">
        <span class="muted">${esc(room.name)}</span>
      </h2>
      ${room.devices.map(dev => `
        <div class="device">
          <input class="sel" type="checkbox" checked data-id="${esc(dev.id)}">
          <input class="dev-name" type="text" value="${esc(dev.identifier)}" data-id="${esc(dev.id)}">
          <span>${esc(dev.name)}</span>
          <span class="meta">${esc(dev.type || '')}</span>
          <span class="cmds">${(dev.actions || []).map(esc).join(' ')}</span>
        </div>`).join('')}`;
    roomsEl.appendChild(sec);
  });
}

function collect() {
  const rooms = [];
  roomsEl.querySelectorAll('section').forEach(sec => {
    const room = { identifier: sec.querySelector('.room-name').value.trim(), devices: [] };
    sec.querySelectorAll('.device').forEach(row => {
      const cb = row.querySelector('.sel');
      if (!cb.checked) return;
      room.devices.push({
        id: cb.dataset.id,
        identifier: row.querySelector('.dev-name').value.trim(),
        type: row.querySelector('.meta').textContent.trim()
      });
    });
    if (room.devices.length) rooms.push(room);
  });
  return { rooms };
}

async function generate() {
  const res = await fetch('/api/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(collect())
  });
  const data = await res.json();
  codeEl.value = data.code || data.error || '';
}

document.getElementById('generate').onclick = generate;
document.getElementById('copy').onclick = async () => {
  await navigator.clipboard.writeText(codeEl.value);
};
document.getElementById('download').onclick = () => {
  const blob = new Blob([codeEl.value], { type: 'text/plain' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'hometable.es';
  a.click();
  URL.revokeObjectURL(a.href);
};

load();
</script>
</body>
</html>
"""


class _Handler(BaseHTTPRequestHandler):
    """Serve the page plus /api/devices and /api/generate."""

    snapshot: dict[str, Any] = {}

    def _send(self, status: int, content_type: str, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/":
            self._send(200, "text/html; charset=utf-8", _PAGE)
        elif self.path == "/api/devices":
            self._send(200, "application/json; charset=utf-8", json.dumps(self.snapshot))
        else:
            self._send(404, "text/plain; charset=utf-8", "not found")

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/generate":
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, "application/json; charset=utf-8", json.dumps({"error": "invalid json"}))
                return
            self._send(200, "application/json; charset=utf-8", json.dumps({"code": generate(payload)}))
        else:
            self._send(404, "text/plain; charset=utf-8", "not found")

    def log_message(self, *args: Any) -> None:  # noqa: D102
        pass


def serve(host: str, port: int, snapshot: dict[str, Any]) -> int:
    """Run the blocking stdlib server until Ctrl-C."""
    handler = type("_SnapshotHandler", (_Handler,), {"snapshot": snapshot})
    httpd = ThreadingHTTPServer((host, port), handler)
    print(f"eventrunner: hometable editor -> http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
