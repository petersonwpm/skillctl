"""Allow running the CLI with ``python -m skillctl``."""

from skillctl.cli.main import run

if __name__ == "__main__":
    raise SystemExit(run())
