"""Command line. There is no run command and no judge command."""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from midthread import __version__
from midthread.check import check_paths
from midthread.cut import cut_threads, write_jsonl
from midthread.leakscan import scan
from midthread.load import load_threads
from midthread.parity import run_parity


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="midthread")
    parser.add_argument("--version", action="version", version=f"midthread {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="schema, provenance, pools, foils, vaulted cues")
    check.add_argument("paths", nargs="+", type=Path)
    check.add_argument("--overlay", type=Path)
    check.add_argument("--json", action="store_true")
    check.set_defaults(func=_check)

    cut = commands.add_parser("cut", help="write cuts, shadow cuts, and arcs")
    cut.add_argument("paths", nargs="+", type=Path)
    cut.add_argument("-o", "--output", type=Path, required=True)
    cut.add_argument("--shadow", action="store_true")
    cut.add_argument("--own", type=Path)
    cut.set_defaults(func=_cut)

    parity = commands.add_parser("parity", help="round-trip a port against a recorded context print")
    parity.add_argument("--port", required=True, help="module:factory returning a Port")
    parity.add_argument("--recorded", type=Path, required=True)
    parity.add_argument("--mode", default="replay")
    parity.add_argument("--json", action="store_true")
    parity.add_argument(
        "--allow-unverified",
        action="store_true",
        help="exit 0 when no recorded print exists; a failed check still exits non-zero",
    )
    parity.set_defaults(func=_parity)

    leak = commands.add_parser("leakscan", help="scan judge requests for withheld fields and values")
    leak.add_argument("requests", type=Path)
    leak.add_argument("--cuts", type=Path, required=True)
    leak.add_argument("--json", action="store_true")
    leak.set_defaults(func=_leakscan)

    tally = commands.add_parser("tally", help="report outcomes by stem kind")
    tally.add_argument("outcomes", type=Path)
    tally.add_argument("--cuts", type=Path)
    tally.add_argument("--json", action="store_true")
    tally.set_defaults(func=_tally)

    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return int(args.func(args))
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


def _check(args: argparse.Namespace) -> int:
    findings = check_paths(args.paths, args.overlay)
    payload = [finding.to_dict() for finding in findings]
    if args.json:
        print(json.dumps({"findings": payload}, indent=2))
    elif findings:
        for finding in findings:
            print(f"{finding.code}: {finding.message} [{finding.path}]")
    else:
        print("ok")
    return 1 if findings else 0


def _cut(args: argparse.Namespace) -> int:
    threads, findings = load_threads(args.paths)
    if findings:
        for finding in findings:
            print(f"{finding.code}: {finding.message}", file=sys.stderr)
        return 1
    records = cut_threads(threads, shadow=args.shadow, own_path=args.own)
    write_jsonl(records, args.output)
    counts: dict[str, int] = {}
    for record in records:
        if record["record"] == "cut":
            key = str(record["stem_kind"])
        else:
            key = str(record["record"])
        counts[key] = counts.get(key, 0) + 1
    print(json.dumps({"output": str(args.output), "counts": counts}))
    return 0


def _parity(args: argparse.Namespace) -> int:
    import asyncio

    port = _load_port(args.port)
    recorded = json.loads(args.recorded.read_text())
    report = asyncio.run(run_parity(port, recorded, mode=args.mode))
    print(json.dumps(report.to_dict(), indent=2))
    if report.status == "verified":
        return 0
    if report.status == "unverified" and args.allow_unverified:
        return 0
    return 1


def _leakscan(args: argparse.Namespace) -> int:
    requests = _read_jsonl(args.requests)
    cuts = _read_jsonl(args.cuts)
    findings = scan(requests, cuts)
    payload = [finding.to_dict() for finding in findings]
    if args.json:
        print(json.dumps({"findings": payload}, indent=2))
    elif findings:
        for finding in findings:
            print(f"{finding.code}: {finding.message} [{finding.path}]")
    else:
        print("ok")
    return 1 if findings else 0


def _tally(args: argparse.Namespace) -> int:
    from midthread.tally import tally as build_tally

    rows = _read_jsonl(args.outcomes)
    cuts = _read_jsonl(args.cuts) if args.cuts else None
    report = build_tally(rows, cuts=cuts)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_tally(report)
    return 0


def _print_tally(report: dict[str, Any]) -> None:
    print(report["framing"])
    print(f"n_families: {report['n_families']}")
    print(f"complete: {report['complete']}")
    if report.get("k_label"):
        print(report["k_label"])
    if report["direct_labelled"]:
        print("staging: direct")
    if report["unverified_labelled"]:
        print("parity: unverified")
    for kind, body in report["by_stem_kind"].items():
        print(f"stem kind {kind}: {body['framing']}")
        for bucket in ("open", "vaulted"):
            for probe, stats in body[bucket]["probes"].items():
                rate = stats["met_rate"]
                shown = "n/a" if rate is None else f"{rate:.2f}"
                print(f"  {bucket} {probe} met-rate {shown} all-k {stats['all_k_rate']}")
    if report["incomplete_reasons"]:
        print("incomplete:")
        for reason in report["incomplete_reasons"]:
            print(f"  {reason}")


def _load_port(spec: str) -> Any:
    module_name, separator, qualname = spec.partition(":")
    if not separator or not qualname:
        raise ValueError("--port must be module:factory")
    module = importlib.import_module(module_name)
    target: Any = module
    for part in qualname.split("."):
        target = getattr(target, part)
    if not callable(target):
        raise ValueError(f"{spec} is not callable")
    return target()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: {exc.msg}") from exc
    return rows
