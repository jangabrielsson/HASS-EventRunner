# Keeping project guidance current

`eventrunner-cli setup` scaffolds agent guidance into a project: `AGENTS.md`,
the reference/tutorial docs under `docs/`, skills under `.github/skills/`, and
a `hass_server/` bootstrap. Agents read these as the source of truth, so they
must stay current with the installed CLI.

The `guidance` command refreshes that guidance **after a CLI upgrade** without
overwriting your edits (see
[ADR 0008](decisions/0008-versioned-guidance-refresh.md)).

## How it works

`setup` writes a hidden **`.eventrunner-guidance.json`** record listing each
guidance file and its content hash. Later runs compare three things:

1. the file **on disk**,
2. the hash in the **record** (what was scaffolded),
3. the hash of the **shipped template** (computed at runtime from the installed
   package, so it can never drift).

From that, each file is one of:

| State | Meaning |
|---|---|
| `up-to-date` | on disk matches the shipped template |
| `stale` | on disk equals what was scaffolded, but the template is newer |
| `modified` | you edited the file since it was scaffolded |
| `missing` | the file was never written |
| `unmanaged` | no record entry (pre-`guidance` project, or a fresh checkout) |

## Commands

```sh
eventrunner-cli guidance status [DIR] [--json]   # classify each file
eventrunner-cli guidance diff [DIR]              # unified diff for stale/modified
eventrunner-cli guidance update [DIR]            # refresh missing + stale only
eventrunner-cli guidance init [DIR]              # adopt a pre-guidance project
eventrunner-cli guidance check [DIR]             # exit nonzero if stale/missing/unmanaged
```

`DIR` defaults to the current directory.

### status

```sh
$ eventrunner-cli guidance status .
  up-to-date  AGENTS.md
  stale       docs/es-reference.md
  modified    docs/seed.md
  missing     docs/recipes.md
```

`--json` emits the same data as `eventrunner.guidance.v1`:

```json
{
  "schema": "eventrunner.guidance.v1",
  "version": "0.1.43",
  "managed": true,
  "files": [
    {"path": "AGENTS.md", "state": "up-to-date"},
    {"path": "docs/es-reference.md", "state": "stale"}
  ]
}
```

### diff

Shows a unified diff of each `stale`/`modified` file against the shipped
template — review **before** you update.

### update

Copies the current template into `missing` and `stale` files only. `modified`
files are reported and left untouched, so your local edits survive.

### init (pre-existing projects)

A project scaffolded before this feature has no record, so every existing file
is `unmanaged`. Run `guidance init` once to adopt the current files as the
baseline. From then on, `status`/`update` work normally: files still equal to
their baseline and behind the template are `stale` (refreshed by `update`);
files you edit later become `modified` (protected).

```sh
$ eventrunner-cli guidance init .
  adopted 4 file(s) as the guidance baseline
  run `guidance diff` to review, then `guidance update` to refresh
```

### check

CI form: exits `0` only when no file is `stale`, `missing`, or `unmanaged`.
`modified` and `up-to-date` files are fine.

## What is never touched

`eventrunner.toml`, `rules.es`, `.vscode/*`, and `hass_server/config/secrets.yaml`
are **user-owned**: `setup` writes them once and `guidance` never updates them
(even though `status` is silent about them — they are simply out of scope).

## Safety

- Nothing runs automatically on `pip install --upgrade`; every change is an
  explicit `update` (or `init`).
- A file is only overwritten when it still matches its scaffolded baseline
  (`stale`/`missing`); a `modified` file is always skipped.
- `diff` shows exactly what `update` would change.
