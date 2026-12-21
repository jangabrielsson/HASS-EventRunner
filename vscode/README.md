# EventRunner for VS Code

Syntax highlighting for **EventScript** (`.es`) rule files — the rule language
of [EventRunner](https://github.com/jangabrielsson/HASS-EventRunner) for
Home Assistant.

## Features

- TextMate grammar coloring for EventScript: `--` comments, strings, `%%`
  header directives, `#event{...}` atoms, `HH:MM`/`HH:MM:SS`/durations,
  keywords, `$var`s, `obj:prop` access, and the full operator set.
- Language configuration: `--` line comments and bracket/quote pairing.

## Usage

Install [eventrunner-cli](https://pypi.org/project/eventrunner-cli/) and run
`eventrunner-cli setup` in a rules project to scaffold the starter
`AGENTS.md`, `eventrunner.toml`, `rules.es`, and `.vscode/` files. This
extension provides the coloring for `.es` files.

## Release

The extension version tracks the `eventrunner-cli` release; it is published
to the Marketplace by the repository's release workflow.
