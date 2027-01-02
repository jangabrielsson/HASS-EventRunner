# 8. Versioned, non-destructive project-guidance refresh

Status: Proposed
Date: 2027-01-02

## Context

`eventrunner-cli setup` scaffolds rule-authoring guidance into a project:
`AGENTS.md`, `docs/` (reference + tutorial + seed + recipes), `.github/skills/`
(agent skills), `.vscode/` launch/task files, and a `hass_server/` bootstrap.
Agents lean on these files as the source of truth, so they must stay current
with the installed CLI — but today they can't: `setup` only copies a file when
it is **absent**, so a project scaffolded with `0.1.x` keeps stale guidance
after the user upgrades the CLI.

Issue #3 (item 3) asks for a way to refresh this guidance **without clobbering
the user's edits**, and to make the state machine-readable for agents.

## Decision

Ship a **guidance manifest** with the package and add a new, non-destructive
`eventrunner-cli guidance` command family.

1. **Manifest.** `_setup/guidance.json` lists every *guidance* file with its
   SHA-256 and a `version` field (the CLI `__version__` — templates ship with
   the package, so any template change ships as a new release).

2. **Local record.** `setup` writes `.eventrunner-guidance.json` next to
   `eventrunner.toml`, recording `{version, files: {relpath: sha256}}` for what
   it actually scaffolded. This record is the baseline that lets later runs
   distinguish "pristine" from "user-edited".

3. **Commands.**
   - `guidance status [DIR]` — classify every tracked file as `up-to-date`,
     `stale` (template changed since scaffold), `modified` (user-edited),
     `missing`, or `unmanaged` (no local record). `--json` emits the same data
     as `eventrunner.guidance.v1`.
   - `guidance diff [DIR]` — unified diff of each stale/modified file against
     the current template (stdlib `difflib`, no new dependency).
   - `guidance update [DIR]` — copy the current template into `missing` and
     `stale` files **only**; `modified` files are reported and left untouched.
   - `guidance init [DIR]` — for pre-existing projects: write a local record
     adopting the current on-disk files as the user-owned baseline, after which
     `status`/`update` work normally.
   - `guidance check [DIR]` — CI form: exit nonzero if any guidance file is
     `stale`, `missing`, or `unmanaged`.

4. **Two file classes.**
   - *Guidance* — `AGENTS.md`, `docs/*`, `.github/skills/*`, `hass_server/*`
     (excluding `secrets.yaml`): auto-updatable when pristine.
   - *User-owned* — `eventrunner.toml`, `rules.es`, `.vscode/*`,
     `hass_server/config/secrets.yaml`: **never** auto-updated; `status` reports
     them but `update` skips them. A fresh `setup` still writes them; thereafter
     they belong to the user.

5. **Safety.** No file is ever overwritten when its hash differs from the
   recorded baseline. `update` and `init` are explicit and per-project; nothing
   runs automatically on `pip install`/`--upgrade`.

## Consequences

- (+) Agents and users get current guidance on upgrade without losing local
  edits; the distinction is verified by content hash, not guesswork.
- (+) `status --json` gives agents a machine-readable "is my guidance current?"
  check, consistent with `doctor`/`check`/`test`/`capabilities`.
- (+) Zero new runtime dependencies (stdlib hashing + `difflib`).
- (−) A hidden `.eventrunner-guidance.json` appears in scaffolded projects.
- (−) Projects created before this feature are `unmanaged` until `guidance init`
  opts them in; `check` flags them so it is discoverable rather than silent.
- (−) Two version notions (CLI vs guidance) exist; we collapse them to one by
  tying the manifest `version` to `__version__`.

## Alternatives considered

- **Overwrite everything on `setup`** — simplest, but destroys user edits;
  rejected.
- **Track only file existence** — cannot tell pristine from edited; rejected.
- **Shell out to `git diff`/`diff`** — not portable and not guaranteed present;
  `difflib.unified_diff` covers the use case.
- **Auto-refresh on upgrade** — surprising and potentially destructive in an
  unattended environment; rejected in favour of explicit `guidance update`.
