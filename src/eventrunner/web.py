"""Local web UI for authoring a hometable against a HASS device registry.

Zero runtime dependencies: a small stdlib HTTP server serves one self-contained
page plus a few JSON endpoints. Read-only on HASS — it never commands devices
and never prints access tokens. The only local write is the explicit
``/api/save`` endpoint, restricted to a relative path inside the current
directory.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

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


_WRITABLE_BY_DOMAIN: dict[str, list[str]] = {
    "climate": ["temp"],
    "cover": ["position"],
    "media_player": ["volume"],
}

_COLOR_MODES = frozenset({"hs", "xy", "rgb", "rgbw", "rgbww"})


def _entity_summary(info: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": info.get("id"),
        "domain": info.get("domain"),
        "type": info.get("type"),
        "state": info.get("state"),
        "attributes": info.get("attributes") or {},
    }


def _light_writable(color_modes: list[str], attributes: dict[str, Any]) -> list[str]:
    """Service-backed write props for a light, from its supported color modes."""
    modes = set(color_modes or [])
    writable: list[str] = []
    if modes & _COLOR_MODES:
        writable.append("color")
    if "color_temp" in modes:
        writable.append("temperature")
    if attributes.get("effect_list") is not None:
        writable.append("effect")
    if "brightness" in modes or modes & _COLOR_MODES or "color_temp" in modes:
        writable += ["brightness", "value"]
    return writable


def build_snapshot(er: Any) -> dict[str, Any]:
    """Return ``{rooms: [{name, identifier, devices: [...]}]}`` as plain JSON.

    Each device carries ``id``, ``name``, ``type``, ``actions``, ``props``,
    ``entities`` (with per-entity info), ``writable`` and ``color_modes``.
    """
    by_room: dict[str, list[dict[str, Any]]] = {}
    for dev in er.get_devices().array:
        dev_id = dev.hash.get("id")
        room = str(dev.hash.get("room") or "No room")
        device_obj = er.device(dev_id)
        primary = device_obj.primary_entity() if device_obj else None
        domain = primary.split(".", 1)[0] if primary else ""

        entities: list[dict[str, Any]] = []
        color_modes: list[str] = []
        attributes: dict[str, Any] = {}
        for entity_id in dev.hash.get("entities").array:
            info = _plain(er.entity_info(entity_id)) or {}
            entities.append(_entity_summary(info))
            if entity_id == primary:
                attributes = info.get("attributes") or {}
                color_modes = list(attributes.get("supported_color_modes") or [])

        writable = list(_WRITABLE_BY_DOMAIN.get(domain, []))
        if domain == "light":
            writable = _light_writable(color_modes, attributes)

        by_room.setdefault(room, []).append(
            {
                "id": dev_id,
                "name": dev.hash.get("name"),
                "type": dev.hash.get("type"),
                "actions": _plain(dev.hash.get("actions")) or [],
                "props": _plain(dev.hash.get("props")) or [],
                "entities": entities,
                "writable": writable,
                "color_modes": color_modes,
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


def build_seed(er: Any) -> str:
    """Return a sanitized fake-house ``seed.toml`` derived from the devices.

    Device names are kept (so the generated hometable matches the real one) but
    ids are synthetic and there are no credentials. Each device gets one
    primary entity with a placeholder ``off`` state.
    """
    lines = ["# seed.toml — sanitized fake house (no credentials)", ""]
    devices = er.get_devices()

    rooms: dict[str, str] = {}
    for dev in devices.array:
        room = str(dev.hash.get("room") or "No room")
        if room not in rooms:
            rooms[room] = f"area_{len(rooms) + 1}"
            lines.append("[[area]]")
            lines.append(f'id = "{rooms[room]}"')
            lines.append(f'name = "{room}"')
            lines.append("")

    used_entity_ids: set[str] = set()
    for i, dev in enumerate(devices.array, 1):
        dev_id = f"dev_{i}"
        name = str(dev.hash.get("name") or "device")
        room = str(dev.hash.get("room") or "No room")
        lines.append("[[device]]")
        lines.append(f'id = "{dev_id}"')
        lines.append(f'name = "{name}"')
        if room in rooms:
            lines.append(f'area = "{rooms[room]}"')
        lines.append("")

        device_obj = er.device(dev.hash.get("id"))
        primary = device_obj.primary_entity() if device_obj else None
        info = _plain(er.entity_info(primary)) if primary else {}
        domain = info.get("domain") or (primary.split(".", 1)[0] if primary else "sensor")
        etype = info.get("type") or domain
        device_class = etype[len(domain) + 1:] if etype.startswith(domain + "_") else ""

        base = to_identifier(name)
        eid = base
        k = 2
        while eid in used_entity_ids:
            eid = f"{base}_{k}"
            k += 1
        used_entity_ids.add(eid)

        lines.append("[[entity]]")
        lines.append(f'id = "{domain}.{eid}"')
        lines.append(f'device = "{dev_id}"')
        if device_class:
            lines.append(f'device_class = "{device_class}"')
        lines.append('state = "off"')
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EventRunner hometable</title>
<style>
body { font-family: -apple-system, system-ui, sans-serif; max-width: 64rem;
       margin: 2rem auto; padding: 0 1rem; color: #1c2b3a; line-height: 1.5; }
h1 { margin-bottom: .2rem; }
.muted { color: #5b6b7a; }
.toolbar { display: flex; gap: .5rem; margin: 1rem 0; }
.toolbar input { flex: 1; padding: .35rem .5rem; border: 1px solid #b7c4cf; border-radius: 4px; }
section { margin: 1.5rem 0; padding: .75rem 1rem; border: 1px solid #dce6ee; border-radius: 8px; }
section h2 { margin: .2rem 0 .6rem; font-size: 1.05rem; font-weight: 600; }
.device { display: flex; gap: .5rem; align-items: flex-start; padding: .35rem 0; }
.device-info { display: flex; flex-wrap: wrap; gap: .4rem; align-items: baseline; }
.device .title { font-weight: 500; }
.device .meta { color: #5b6b7a; font-size: .85rem; }
.device .cmds { font-size: .75rem; color: #0a6cff; }
.device .writes { font-size: .8rem; color: #1a7f37; }
.device .modes { font-size: .8rem; color: #7d3c98; }
.device .ent { cursor: help; border-bottom: 1px dotted #b7c4cf; }
.device .detail { flex-basis: 100%; font-size: .75rem; color: #7a8894; }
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
<p class="muted">Select devices, edit the hometable names, then generate and save the .es code.</p>
<div class="toolbar">
  <input id="filter" type="text" placeholder="filter by name / type / entity / command…">
  <button id="refresh">Refresh from HASS</button>
</div>
<div id="rooms">Loading…</div>
<div class="actions">
  <button id="generate">Generate</button>
  <button id="copy">Copy</button>
  <button id="download">Download .es</button>
  <button id="save">Save .es</button>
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

function entityTitle(e) {
  const lines = [e.id];
  if (e.type) lines.push('type: ' + e.type);
  if (e.state !== undefined && e.state !== null) lines.push('state: ' + e.state);
  const attrs = Object.entries(e.attributes || {});
  if (attrs.length) {
    lines.push('attributes: ' + attrs.map(([k, v]) => k + ': ' + JSON.stringify(v)).join(', '));
  }
  return lines.join(String.fromCharCode(10));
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
      ${room.devices.map(dev => {
        const search = [dev.id, dev.name, dev.type,
          ...(dev.entities || []).map(e => e.id),
          ...(dev.actions || []), ...(dev.props || []),
          ...(dev.writable || []), ...(dev.color_modes || [])
        ].join(' ').toLowerCase();
        return `
        <div class="device" data-id="${esc(dev.id)}" data-type="${esc(dev.type || '')}"
             data-search="${esc(search)}">
          <input class="sel" type="checkbox" checked>
          <input class="dev-name" type="text" value="${esc(dev.identifier)}">
          <div class="device-info">
            <span class="title">${esc(dev.name)}</span>
            <span class="meta">${esc(dev.type || '')}</span>
            <span class="cmds">${(dev.actions || []).map(esc).join(' ')}</span>
            ${(dev.writable || []).length ? `<span class="writes">writes: ${dev.writable.map(w => ':' + w).map(esc).join(' ')}</span>` : ''}
            ${(dev.color_modes || []).length ? `<span class="modes">color modes: ${dev.color_modes.map(esc).join(' ')}</span>` : ''}
            <span class="detail">props: ${(dev.props || []).map(esc).join(' ')}
              · entities: ${(dev.entities || []).map(e => `<span class="ent" title="${esc(entityTitle(e))}">${esc(e.id)}</span>`).join(' ')}</span>
          </div>
        </div>`;
      }).join('')}`;
    roomsEl.appendChild(sec);
  });
  applyFilter();
}

function applyFilter() {
  const q = document.getElementById('filter').value.toLowerCase();
  roomsEl.querySelectorAll('section').forEach(sec => {
    let any = false;
    sec.querySelectorAll('.device').forEach(row => {
      const show = !q || row.dataset.search.includes(q);
      row.style.display = show ? '' : 'none';
      if (show) any = true;
    });
    sec.style.display = any ? '' : 'none';
  });
}

function collect() {
  const rooms = [];
  roomsEl.querySelectorAll('section').forEach(sec => {
    const room = { identifier: sec.querySelector('.room-name').value.trim(), devices: [] };
    sec.querySelectorAll('.device').forEach(row => {
      if (!row.querySelector('.sel').checked) return;
      room.devices.push({
        id: row.dataset.id,
        identifier: row.querySelector('.dev-name').value.trim(),
        type: row.dataset.type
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

document.getElementById('filter').oninput = applyFilter;
document.getElementById('refresh').onclick = async () => {
  const res = await fetch('/api/refresh');
  if (res.ok) {
    await load();
  } else {
    roomsEl.textContent = 'refresh failed';
  }
};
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
document.getElementById('save').onclick = async () => {
  const path = prompt('Save as (relative path):', 'hometable.es');
  if (!path) return;
  const res = await fetch('/api/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code: codeEl.value, path })
  });
  const data = await res.json();
  alert(data.saved ? 'saved: ' + data.saved : 'error: ' + (data.error || res.status));
};

load();
</script>
</body>
</html>
"""


class _Handler(BaseHTTPRequestHandler):
    """Serve the page plus /api/devices, /api/generate, /api/refresh, /api/save."""

    snapshot: dict[str, Any] = {}
    refresher: Callable[[], dict[str, Any]] | None = None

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
        elif self.path == "/api/refresh":
            if type(self).refresher is None:
                self._send(501, "application/json; charset=utf-8", json.dumps({"error": "refresh unavailable"}))
                return
            try:
                self.__class__.snapshot = type(self).refresher()
                self._send(200, "application/json; charset=utf-8", json.dumps(self.snapshot))
            except Exception as exc:  # noqa: BLE001
                self._send(500, "application/json; charset=utf-8", json.dumps({"error": str(exc)}))
        else:
            self._send(404, "text/plain; charset=utf-8", "not found")

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/generate":
            payload = self._read_json()
            if isinstance(payload, str):
                self._send(400, "application/json; charset=utf-8", json.dumps({"error": payload}))
                return
            self._send(200, "application/json; charset=utf-8", json.dumps({"code": generate(payload)}))
        elif self.path == "/api/save":
            payload = self._read_json()
            if isinstance(payload, str):
                self._send(400, "application/json; charset=utf-8", json.dumps({"error": payload}))
                return
            path = Path(payload.get("path") or "hometable.es")
            if path.is_absolute() or ".." in path.parts:
                self._send(400, "application/json; charset=utf-8",
                           json.dumps({"error": "path must be relative to the current directory"}))
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload.get("code", ""), encoding="utf-8")
            self._send(200, "application/json; charset=utf-8", json.dumps({"saved": str(path)}))
        else:
            self._send(404, "text/plain; charset=utf-8", "not found")

    def _read_json(self) -> dict[str, Any] | str:
        length = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return "invalid json"

    def log_message(self, *args: Any) -> None:  # noqa: D102
        pass


def serve(host: str, port: int, snapshot: dict[str, Any], refresher: Callable[[], dict[str, Any]] | None = None) -> int:
    """Run the blocking stdlib server until Ctrl-C."""
    handler = type("_SnapshotHandler", (_Handler,), {"snapshot": snapshot, "refresher": refresher})
    httpd = ThreadingHTTPServer((host, port), handler)
    print(f"eventrunner: hometable editor -> http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
