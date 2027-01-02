# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.44] - 2027-01-02

### Changed
- guidance command reference

## [0.1.43] - 2027-01-02

### Changed
- sync scaffold docs/skills from canonical sources and document scenario command
- test: isolate eventrunner logger between tests

## [0.1.42] - 2027-01-02

### Changed
- document guidance command in scaffolded AGENTS.md/skill and repo AGENTS.md

## [0.1.41] - 2027-01-02

### Changed
- changelog for guidance init baseline fix

### Fixed
- guidance init adopts baseline so update refreshes legacy files

## [0.1.40] - 2027-01-02

### Added
- guidance command for versioned, non-destructive project-guidance refresh (ADR 0008)
- run --plan dry-run mode (report intended writes, send nothing)
- machine-readable capability description (capabilities command)
- test --json output and scenario timezone/DST coverage
- declarative offline test scenarios (ADR 0007)
- JSON diagnostics for doctor/check and discover seed generation
- validate rules in check, target-aware check, serviceCalls tables, safer agent guidance

### Changed
- accept ADR 0008
- ADR 0008 versioned, non-destructive project-guidance refresh (proposed)
- accept ADR 0007
- ADR 0007 declarative offline test scenarios (proposed)
- scheduling/override recipes and weekend-after-midnight semantics

### Fixed
- report parser error at the offending token, not the rule head

## [Unreleased]

### Added
- `eventrunner-cli scenario FILE.toml` — declarative offline test scenarios (ADR 0007)
- `eventrunner-cli test --json` — machine-readable `eventrunner.test.v1` output
- `eventrunner-cli capabilities` — machine-readable `eventrunner.capabilities.v1` description
- `eventrunner-cli run --plan` — dry-run: report intended service calls and state writes without sending
- `eventrunner-cli guidance` — versioned, non-destructive refresh of scaffolded agent guidance (ADR 0008)

### Fixed
- compile/check error location for malformed rules (report the offending token, not the leading `@`)
- `guidance init` adopts files as a refreshable baseline (so `guidance update` refreshes legacy guidance instead of marking it owned)

## [0.1.39] - 2027-01-02

### Changed
- Housekeeping

## [0.1.38] - 2027-01-02

### Fixed
- drain event loop between offline clock deadlines so posted events settle in time

## [0.1.37] - 2027-01-02

### Fixed
- advance virtual clock one timer at a time so multi-deadline advances fire each rule

## [0.1.36] - 2027-01-02

### Added
- scaffold minimal HASS container bootstrap and document test environments
- thread --seed through run/discover/eval/serve

### Changed
- add seed reference and automation recipes

## [0.1.35] - 2027-01-02

### Added
- named HASS targets via [targets] and --target

### Changed
- use named HASS targets in dev launch config
- advise setup agents about named HASS targets and VS Code launch configs

## [0.1.34] - 2027-01-02

### Added
- allow dotted names in function sugar

## [0.1.33] - 2027-01-02

### Added
- custom prop actions via ER.propAction
- add type() and assert() builtins

## [0.1.32] - 2027-01-02

### Added
- serve shows light write capabilities and entity hover info
- serve phase 2 — refresh, filter, save, richer device detail
- add serve command with local hometable editor

### Fixed
- serve page JS — avoid newline escape that broke rendering

## [0.1.31] - 2027-01-01

### Added
- add refresh() to re-fetch registries after device renames

### Fixed
- use HASS name_by_user for device names

## [0.1.30] - 2027-01-01

### Added
- allow national letters in EventScript identifiers

### Changed
- add logging and control-flow chapters to tutorial
- add linked table of contents to reference and tutorial

## [0.1.29] - 2027-01-01

### Added
- add mireds/kelvin color-temperature helpers
- service-back light :effect writes
- add RGB color namespace

### Changed
- move colors.txt into docs
- point VS Code launches at the dev source

## [0.1.28] - 2027-01-01

### Changed
- sync version files back to 0.1.27 (release baseline)
- fix
- release 0.1.28

### Fixed
- release.sh checks version files before writing
- await generators correctly on Python 3.11 (ipairs loops)

## [0.1.27] - 2027-01-01

### Added
- seed fake areas/devices/entities for offline rule tests
- add offline rule test command, quiet mode, and service-call recording
- add read-only project check command and scaffold guidance
- add solar diagnostics command
- add read-only discover and one-shot eval commands
- fail runs on rule errors; add doctor and --version

### Fixed
- compile rules with the same multiline parsing as run

## [0.1.26] - 2027-01-01

### Changed
- Housekeeping

## [0.1.25] - 2027-01-01

### Changed
- setup: scaffold skills, launch.json, docs, and agent guidance
- uncomment. example rules

## [0.1.24] - 2027-01-01

### Changed
- examples: trim trigger.es to a single daily-trigger demo

## [0.1.23] - 2026-12-30

### Changed
- Fix log of defined multiline rules
- fix --rules resolving relative to config dir instead of CWD

## [0.1.22] - 2026-12-30

### Changed
- rename %%logcolor -> %%syscolor, add %%color, comma-separated directives
- Updated examples
- add publish.md — container/app distribution plan

## [0.1.21] - 2026-12-29

### Changed
- add facets()/props()/actions() introspection + fix action list for sensors

## [0.1.20] - 2026-12-29

### Changed
- add %%logcolor / %%%logcolor directive for rule log color

## [0.1.19] - 2026-12-29

### Changed
- log rule firings with name, event, and timestamp
- add ER introspection namespace; rename devices()/entities(); add hasFacet()

## [0.1.18] - 2026-12-29

### Changed
- device: prefer a controllable entity as primary over sensors/scenes
- New logos
- New logos

## [0.1.17] - 2026-12-26

### Changed
- add .github/skills + link from AGENTS.md

## [0.1.16] - 2026-12-26

### Changed
- updated trigger example with trueFor/again

## [0.1.15] - 2026-12-26

### Changed
- improved examples
- add once() and again() head/action guards
- add Python FFI: %%python directive + er.register_function
- examples: bind HT names via defvar in trigger.es
- add defvar(name, value) and eval(str) builtins

## [0.1.14] - 2026-12-25

### Changed
- examples: case/strftime demo in es.es; add vscode debug console colors
- app: offline clock starts at current time by default

## [0.1.13] - 2026-12-25

### Changed
- compiler: add case statement (compiles to Python match)
- compiler: support break statements in loops
- improved examples
- compiler: block-scoped locals, add do..end block, column-0 function end
- cli: split logging — user logs to stdout, warnings/errors to stderr
- rainy_days — sourcemap + source-mapped debugger idea
- rainy_days — VS Code language-server note

## [0.1.12] - 2026-12-25

### Changed
- move review documents under docs/reviews/
- explain why solar is computed locally, not read from HASS sun
- architecture review response + expand ARCHITECTURE.md, fix spec layout
- Address architecture review: async errors, lifecycle, $var durability
- add ARCHITECTURE.md (pipeline, dispatch, resolution, concurrency)
- rainy_days — note device/entity string lookup indexing
- add rainy_days.md — event dispatch sub-indexing idea

## [0.1.11] - 2026-12-24

### Changed
- Address review follow-up: single docs, timezone partial, reconnect retry
- Add response to the 2026-12-24 review
- Add WS reconnection + subscription restoration (Finding 9 gap)
- Align solar calculations with HASS timezone (Finding 2)
- Align the real clock with HASS timezone (Finding 2, partial)
- Clarify write semantics and head-purity boundary
- Add single rule modifier (one run at a time)
- Phase A: compile exit status + trigger/overlap docs + spec sync
- add independent review (2026-12-24)
- Make :state polymorphic (coerced HASS state)

## [0.1.10] - 2026-12-24

### Changed
- Add functions: statement bodies, named sugar, async bodies
- Add sync expression-body arrow lambdas
- spec lambdas and named-function desugaring
- fix documentation
- ci: bump setup-node to v7 (Node 20 deprecation)

## [0.1.9] - 2026-12-23

### Changed
- Reference devices/entities by string, not bare auto-name
- Accept column-0 end/until closing block statements

## [0.1.8] - 2026-12-22

### Changed
- introspection example
- Add device/entity introspection functions

## [0.1.7] - 2026-12-22

### Changed
- Accept a column-0 closing brace in multi-line tables

## [0.1.6] - 2026-12-22

### Changed
- Bind names in .es files; drop [bindings] from eventrunner.toml
- Add service('domain.service', data) raw HASS service call
- Classify media_player as primary (value facet) over Sonos sub-switches
- Fix device-name resolution shadowed by hometable room Tables
- Add docker-compose.yml for HASS (Linux/Docker Desktop)

## [0.1.5] - 2026-12-22

### Changed
- more examples
- Add hassInfo()/hassVersion() (HASS get_config)
- Cron guards: clear error when spec is not a string
- Add %%catchup directive for missed daily fires
- Fix @now+N daily trigger (freeze now at registration)

## [0.1.4] - 2026-12-22

### Changed
- improved examples
- Report parse errors cleanly (no traceback), prefer the rule-parse error
- Add line:col + caret source rendering for parse/tokenize errors

## [0.1.3] - 2026-12-22

### Changed
- trigger examples
- offline: default to 1x real time when no speed is set
- Fix multiline tables with trailing comments + dotted property actions
- updated example rules. more scheduling rules.
- cron: support lastw-last day range
- Demo house: short room-scoped names + list-prop device refs
- Seed a demo house in offline FakeHass
- Add %%% file-scoped default directives

## [0.1.2] - 2026-12-21

### Changed
- hometable(): annotate each device with its type
- hometable() test
- hometable(): camelCase room keys as top-level assignments for dotted paths
- Add hometable() — generate a per-room device table literal
- hass_server: document Mac-host Matter Server for LAN discovery
- hass_server: add Matter Server container (./hass.sh matter)
- hue test rules improvments
- Gate rule declaration log on %%silent verbosity
- Add listdevices([withEntities]) + area registry for room names
- Add %%include FILE directive (include-once, relative paths)
- Include LICENSE in the VS Code extension package
- Add extension icon
- new logo
- Publish VS Code extension via release workflow (marketplace)
- Add 'setup' command: scaffold AGENTS.md/.vscode + EventScript syntax highlighting
- Add %%disabled directive and enable/disable group functions (disable cancels runs+posts)
- Add triggerVar declaration; unify trigger vars with ES globals
- note trueFor needs a stateful condition (on/off event pattern)
- Add trueFor(duration, expr) continuously-true head guard
- render markdown to committed HTML (release prestep)
- Add time functions: HHMM/HHMMSS time arg, timeparts/strftime/mktime; full-second now
- backfill 0.1.1 changelog section

### Fixed
- release script handles the first release without a base tag

## [0.1.1] - 2026-12-21

### Changed
- First release published via trusted publishing (no code changes from 0.1.0).

## [0.1.0] - 2026-12-21

### Added
- Initial release: the EventScript rule engine (compiler + runtime) with
  device/property triggers, time and solar triggers, cron guards, custom
  events, `post`/`cancel`, the `+/` `t/` `n/` time operators, and the offline
  virtual clock.
