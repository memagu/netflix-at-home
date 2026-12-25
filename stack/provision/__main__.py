"""Provisioner CLI: seed | verify."""

from __future__ import annotations

import argparse
import os
import sys

from .apply import apply
from .config import ConfigError, load_desired, load_env
from .je_plugin import SeedError
from .seed import seed
from .verify import verify


def main() -> int:
    parser = argparse.ArgumentParser(prog="provision")
    parser.add_argument("command", choices=("seed", "apply", "verify"))
    parser.add_argument(
        "--desired", default=os.environ.get("NAH_DESIRED_TOML", "/app/desired.toml")
    )
    args = parser.parse_args()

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
        print("\n".join(f"changed: {c}" for c in changes) if changes else "seed: no changes")
        return 0

    if args.command == "apply":
        try:
            apply(desired, env)
        except Exception as exc:  # noqa: BLE001 - top-level CLI error boundary
            print(f"apply failed: {exc}", file=sys.stderr)
            return 1
        failures = verify(desired, env)
        if failures:
            print("\n".join(f"FAIL: {f}" for f in failures), file=sys.stderr)
            return 1
        print("apply: ok")
        return 0

    failures = verify(desired, env)
    if failures:
        print("\n".join(f"FAIL: {f}" for f in failures), file=sys.stderr)
        return 1
    print("verify: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
