"""DatumEnv CLI entrypoint."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from datumenv import __version__
from datumenv.contracts.overlay import load_config
from datumenv.contracts.pack import PackRegistry
from datumenv.contracts.world import WorldRegistry


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="datumenv",
        description="DatumEnv: Precision-manufacturing synthetic data & verifiable agent environment",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    sub.add_parser("version", help="Print DatumEnv version")
    sub.add_parser("info", help="Show registered worlds, packs, and loaded config summary")
    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "version":
        print(f"datumenv {__version__}")
        return 0

    if args.command == "info":
        cfg = load_config()
        worlds = WorldRegistry()
        packs = PackRegistry()
        payload = {
            "version": __version__,
            "defaults": cfg.get("defaults", {}),
            "worlds": worlds.list_names(),
            "packs": packs.list_names(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
