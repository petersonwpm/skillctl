# skillctl

Manage [Agent Skills](https://agentskills.io) through symlinks in a skill home.

`skillctl` keeps skill sources wherever they live, links them into the directory
agents scan, and remembers disabled skills so they can be re-enabled without
typing the source path again. It can also download skills from GitHub and
skills.sh, preview them before installing, search the skills.sh catalog, and
show a combined local and remote security assessment.

<p align="center">
  <a href="docs/skillctl-capabilities.svg">
    <img src="docs/skillctl-capabilities.svg" alt="skillctl capability map: sources, dual-layer security, install gate, managed state and command deck" width="100%">
  </a>
</p>

```
skillctl install <source> [--preview] [--name NAME] [--force]
                [--skill SKILL | --all] [--allow-risky] [--no-audit] [--json]
skillctl show <name|path|source> [--skill SKILL] [--full] [--json]
skillctl search <query> [--owner OWNER] [--limit N] [--json]
skillctl audit [name|path|source] [--skill SKILL] [--refresh] [--json]
skillctl list [--json] [--no-interactive] [--enabled|--disabled] [--no-color]
skillctl enable <name>
skillctl disable <name>
```

## Requirements

- Python 3.12 or newer
- A POSIX system with symlink support
- Network access for remote installs, catalog search, and remote audits

`skillctl` has no runtime dependencies beyond the Python standard library.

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

### Install from a local path

```shell
skillctl install ~/src/skills/teach-me
```

`install` validates that the directory contains a `SKILL.md`, reads the skill
name from its frontmatter (falling back to the directory name), stores the
canonical source path and origin in the registry, and creates the symlink:

```
installed: teach-me -> /home/user/src/skills/teach-me
  security: safe (remote: unknown, local: safe)
```

Use `--name` to override the name and `--force` to replace a link that already
points to a different source. An existing real directory with the same name is
never replaced.

### Install from a remote source

GitHub sources can be written as an explicit prefix, a full URL, or a
shorthand:

```shell
skillctl install github:owner/repo
skillctl install github:owner/repo/skills/teach-me@main
skillctl install https://github.com/owner/repo
skillctl install https://github.com/owner/repo/tree/main/skills/teach-me
skillctl install owner/repo
skillctl install owner/repo/skills/teach-me@v1.2.0
```

The shorthand form `owner/repo[/path][@ref]` is treated as GitHub only when no
local path with that name exists. `github:` and URL forms are always parsed as
remote sources.

skills.sh identifiers resolve to their GitHub repository:

```shell
skillctl install skills.sh:owner/repo/teach-me
skillctl install https://skills.sh/owner/repo/teach-me
```

Only GitHub-backed skills.sh entries are supported in this version. Well-known
sources such as `open.feishu.cn/lark-doc` fail with a clear error and are not
downloaded.

Repositories that contain several skills can be filtered with a path in the
source or selected explicitly:

```shell
skillctl install github:owner/repo/skills/teach-me
skillctl install github:owner/repo --skill teach-me
skillctl install github:owner/repo --all
```

On an interactive terminal with multiple candidates and no selection,
`skillctl` asks which skills to install. Without a terminal, `--skill` (or
`--all`) is required and the error lists the available candidates.

Remote skills are downloaded into a staging directory, validated, and moved
atomically to `$SKILLCTL_STATE_DIR/sources/<name>/`. The skill home contains a
symlink to that managed copy. Downloads are limited to 1000 files and 25 MiB per
skill, reject path traversal and symbolic links, and remove staging data when
validation or installation fails.

Set `GITHUB_TOKEN` (or `GH_TOKEN`) to access private repositories or raise GitHub
API rate limits. Use `--no-audit` to skip the remote security audit while still
running the local scanner.

### Preview and show

Preview a source without installing anything:

```shell
skillctl install github:owner/repo --preview
skillctl install ~/src/skills/teach-me --preview --json
```

Inspect an installed skill, a local path, or a remote source:

```shell
skillctl show teach-me
skillctl show github:owner/repo --skill teach-me
skillctl show skills.sh:owner/repo/teach-me --full --json
```

`show` and `install --preview` display metadata from the `SKILL.md`
frontmatter (description, license, compatibility, allowed tools, arbitrary
metadata), origin/provenance, security report and findings, the file inventory,
and the Markdown body. `--full` prints the complete body and all findings
instead of truncating long output. `--json` emits the complete structured
payload.

### Search skills.sh

```shell
skillctl search find-skills
skillctl search git --owner vercel-labs --limit 10
skillctl search find-skills --json
```

Search results include install counts, the skills.sh id, and the page URL.
`--owner` restricts results to that GitHub owner or organization.

### Security levels and audit

Every skill is assessed with two layers:

- A local heuristic static scanner that looks for risky patterns in skill files
  (for example remote code execution, destructive commands, privilege
  escalation, credential access, hidden Unicode, symlink escapes, executable or
  binary files, and oversized files).
- A remote audit from the skills.sh audit API for GitHub-backed origins, plus
  audit details for providers that already reviewed the skill.

Levels are `safe`, `low`, `medium`, `high`, `critical`, `pending`, and
`unknown`. The overall level is the worst rated level across both layers.
Provider `fail` statuses map to `critical`. Network or API failures during the
remote audit become `unknown`; missing audits become `pending`. An `unknown`
remote level does not block an otherwise safe or low local scan.

Remote audits are cached for 24 hours in
`$SKILLCTL_STATE_DIR/audits.json`. `list` never makes network requests: it
combines a fresh local scan with cached remote audits. `show`, `audit`, and
`install` populate or refresh the cache.

```shell
skillctl audit teach-me
skillctl audit github:owner/repo --skill teach-me --refresh
skillctl audit --json
```

With no target, `audit` checks every installed skill and prints a compact
summary table. `--refresh` ignores the cached remote result.

Install gating uses the combined security level:

- `safe`, `low`, `unknown`, and `pending` install normally.
- `medium` and `high` ask for confirmation on an interactive terminal; without
  a terminal they require `--allow-risky`.
- `critical` is always refused unless `--allow-risky` is supplied.
- `--allow-risky` bypasses the interactive check and allows a risky install.

A declining answer at the confirmation prompt cancels the installation without
leaving managed files behind.

### List, enable, and disable

```shell
skillctl list
```

```
STATUS    NAME       SECURITY  SOURCE
enabled   teach-me   safe      /home/user/src/skills/teach-me
disabled  agentops   safe      /home/user/src/skills/agentops
external  caveman    unknown   /home/user/.agents/skills/caveman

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

`list --json` includes `name`, `status`, `source`, `description`, and a compact
`security` object (`overall`, `remote`, `local`).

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
moved, replaced, or deleted. `skillctl` passively reads that lock file (next to
the skill home, when present) to infer GitHub origins for external skills, which
improves remote audit lookup without modifying the file.

## Environment

| Variable | Default | Purpose |
| --- | --- | --- |
| `SKILL_HOME` | `~/.agents/skills` | Directory scanned by agents for skills |
| `SKILLCTL_STATE_DIR` | `${XDG_STATE_HOME:-~/.local/state}/skillctl` | Registry, audit cache, and managed remote sources |
| `GITHUB_TOKEN` / `GH_TOKEN` | unset | GitHub API authentication for remote installs |
| `NO_COLOR` | unset | Disable ANSI colors when set |

Relative paths are resolved from the current directory.

State layout:

```
$SKILLCTL_STATE_DIR/
├── registry.json   # installed skills, origins, timestamps (version 2)
├── audits.json     # cached skills.sh remote audits (24h TTL)
└── sources/
    └── <name>/     # managed copies of remotely installed skills
```

The registry is a versioned JSON file written atomically. Version 1 files are
loaded transparently and upgraded on the next write. Version 2 adds an `origin`
object and preserves it when the same source is re-upserted:

```json
{
  "version": 2,
  "skills": {
    "teach-me": {
      "source": "/home/user/.local/state/skillctl/sources/teach-me",
      "installed_at": "2026-12-12T17:58:13+00:00",
      "updated_at": "2026-12-12T17:58:13+00:00",
      "origin": {
        "kind": "github",
        "repo": "owner/repo",
        "path": "skills/teach-me",
        "ref": "main",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "url": "https://github.com/owner/repo"
      }
    }
  }
}
```

Local skills use `{"kind": "local"}`. skills.sh installs use
`{"kind": "skills.sh", "skills_sh_id": "owner/repo/teach-me", ...}` with the
GitHub repository details retained.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success, including idempotent no-ops |
| `1` | Domain, filesystem, network, or registry error |
| `2` | Invalid command line usage |

## Development

```shell
uv sync
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
uv run basedpyright src
```

Tests never access the network; remote adapters are exercised with in-memory
HTTP fakes.

The code follows a small Clean Architecture layering:

- `domain/` — names, entities, statuses, security levels, source references,
  errors; no I/O
- `application/` — ports and use cases (`install_source`, `install_skill`,
  `enable`, `disable`, `list_skills`, `show_skill`, `audit_skill`,
  `search_catalog`, target resolution, security aggregation)
- `adapters/` — filesystem home, JSON registry/source store/audit cache,
  environment settings, `SKILL.md` metadata and preview inspection, GitHub and
  skills.sh HTTP clients, local security scanner, skill lock reader
- `cli/` — argument parsing, rendering, interactive prompts/toggle loop, and
  the composition root

Dependencies point inward: `cli -> application -> domain`. Infrastructure
implements the protocols defined in `application/ports.py`, and the CLI
composes them in `build_services()`.

## Limitations

- Symlinks and POSIX paths only.
- Managed skill names must be lowercase, filesystem-safe identifiers; entries
  with other names are shown but cannot be toggled.
- The tool never modifies real skill directories or third-party lock files.
- skills.sh well-known sources (non-GitHub hosts) are not supported.
- Security reports are best-effort heuristics and third-party audit summaries;
  they are not a sandbox or a guarantee of safety.
- Remote installs are point-in-time copies. Reinstall with `--force` to fetch a
  new commit.
