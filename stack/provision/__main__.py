"""Provisioner CLI: seed | verify."""

from __future__ import annotations

import argparse
import os
import sys

from .config import ConfigError, load_desired, load_env
from .je_plugin import SeedError
from .seed import seed
from .verify import verify


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="provision")
    parser.add_argument(
        "--desired",
        default=os.environ.get("DESIRED_TOML", "/app/desired.toml"),
        help="path to desired.toml",
    )
    parser.add_argument("command", choices=("seed", "verify"))
    args = parser.parse_args(argv)

    try:
        desired = load_desired(args.desired)
        env = load_env()
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.command == "seed":
        try:
            changes = seed(desired, env)
        except (SeedError, OSError) as exc:
            print(f"seed failed: {exc}", file=sys.stderr)
            return 1
        if changes:
            print("\n".join(f"changed: {c}" for c in changes))
        else:
            print("seed: no changes")
        return 0

    failures = verify(desired, env)
    if failures:
        print("\n".join(f"FAIL: {f}" for f in failures), file=sys.stderr)
        return 1
    print("verify: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
