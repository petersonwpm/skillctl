# skillctl

Manage [Agent Skills](https://agentskills.io) through symlinks in a skill home.

`skillctl` keeps skill sources wherever they live, links them into the directory
agents scan, and remembers disabled skills so they can be re-enabled without
typing the source path again.

```
skillctl install <path> [--name NAME] [--force]
skillctl enable <name>
skillctl disable <name>
skillctl list [--json] [--no-interactive] [--enabled|--disabled]
```

## Requirements

- Python 3.12 or newer
- A POSIX system with symlink support

## Install

From GitHub:

```shell
uv tool install git+https://github.com/petersonwpm/skillctl
# or
pipx install git+https://github.com/petersonwpm/skillctl
```

From a local checkout:

```shell
uv tool install --editable .
# or
pipx install --editable .
```

For development:

```shell
uv sync
uv run skillctl --help
```

The package is also runnable as `python -m skillctl`.

## Usage

Install a local skill by linking its directory into `$SKILL_HOME`:

```shell
skillctl install ~/src/skills/teach-me
```

`install` validates that the directory contains a `SKILL.md`, reads the skill
name from its frontmatter (falling back to the directory name), stores the
canonical source path in the registry, and creates the symlink:

```
teach-me -> /home/user/src/skills/teach-me
```

Use `--name` to override the name and `--force` to replace a link that already
points to a different source. An existing real directory with the same name is
never replaced.

List skills:

```shell
skillctl list
```

```
 #  STATUS    NAME        SOURCE
 1  enabled   teach-me    /home/user/src/skills/teach-me
 2  disabled  agentops    /home/user/src/skills/agentops
 3  external  caveman     /home/user/.agents/skills/caveman

Toggle [numbers, Enter to quit]:
```

On a terminal, type one or more row numbers to toggle them and press Enter to
refresh. Press Enter on an empty line (or Ctrl-C/Ctrl-D) to quit. Use
`--no-interactive` to only print the table, or `--json` for scripts:

```shell
skillctl list --json
skillctl list --enabled
skillctl list --disabled
```

Disable and re-enable without touching the source:

```shell
skillctl disable teach-me
skillctl enable teach-me
```

`disable` removes only the symlink; the source stays in the registry. Both
commands are idempotent and explain when a skill is already in the requested
state.

## Statuses

| Status | Meaning |
| --- | --- |
| `enabled` | Registered and linked from `$SKILL_HOME` to its source |
| `disabled` | Registered, but no link in `$SKILL_HOME` |
| `broken` | The link exists but its source is missing |
| `external` | A real directory that `skillctl` does not manage |
| `conflict` | The link, directory, and registry disagree |
| `other` | An unsupported entry (e.g. a regular file) |

Real directories are treated as external and read-only. This keeps `skillctl`
compatible with other installers, such as the `skills` CLI that writes
`~/.agents/.skill-lock.json`: their entries appear in the listing but are never
moved, replaced, or deleted.

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `SKILL_HOME` | `~/.agents/skills` | Directory scanned by agents for skills |
| `SKILLCTL_STATE_DIR` | `${XDG_STATE_HOME:-~/.local/state}/skillctl` | Registry location |
| `NO_COLOR` | unset | Disable ANSI colors when set |

Relative paths are resolved from the current directory.

The registry is a versioned JSON file at
`$SKILLCTL_STATE_DIR/registry.json`, written atomically:

```json
{
  "version": 1,
  "skills": {
    "teach-me": {
      "source": "/home/user/src/skills/teach-me",
      "installed_at": "2026-12-12T17:58:13+00:00",
      "updated_at": "2026-12-12T17:58:13+00:00"
    }
  }
}
```

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success, including idempotent no-ops |
| `1` | Domain, filesystem, or registry error |
| `2` | Invalid command line usage |

## Development

```shell
uv sync
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
uv run basedpyright src
```

The code follows a small Clean Architecture layering:

- `domain/` — names, entities, statuses, errors; no I/O
- `application/` — ports and use cases (`install`, `enable`, `disable`, `list`)
- `adapters/` — filesystem home, JSON registry, environment settings, `SKILL.md`
  inspection
- `cli/` — argument parsing, rendering, interactive toggle loop, and the
  composition root

Dependencies point inward: `cli -> application -> domain`. Infrastructure
implements the protocols defined in `application/ports.py`, and the CLI
composes them in `build_services()`.

## Limitations

- Symlinks and POSIX paths only.
- Managed skill names must be lowercase, filesystem-safe identifiers; entries
  with other names are shown but cannot be toggled.
- The tool never modifies real skill directories or third-party lock files.
