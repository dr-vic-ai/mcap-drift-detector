"""Command line interface: ``mcap-drift scan|report|export``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mcap_drift import __version__
from mcap_drift.detector import detect_drift, report_to_dict
from mcap_drift.exporter import export_bundle
from mcap_drift.parser import McapParseError, parse_log


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--log", required=True, help="path to the .mcap log")
    parser.add_argument("--pattern", required=True, help="regex matched against channel topics")
    parser.add_argument("--window", type=int, default=50, help="rolling window size in samples")
    parser.add_argument(
        "--threshold",
        type=float,
        default=2.0,
        help="drift threshold in baseline standard deviations",
    )
    parser.add_argument(
        "--baseline",
        type=int,
        default=None,
        help="baseline window size in samples (default: first --window samples)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcap-drift",
        description="Statistical drift detection and MuJoCo export for .mcap robot logs.",
    )
    parser.add_argument("--version", action="version", version=f"mcap-drift {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="print a drift report as JSON on stdout")
    _add_common(scan)

    report = sub.add_parser("report", help="write a drift report to a JSON file")
    _add_common(report)
    report.add_argument("--output", required=True, help="destination JSON path")

    export = sub.add_parser("export", help="write a ZIP bundle (report + slice + model.xml)")
    _add_common(export)
    export.add_argument("--out", required=True, help="destination ZIP path")

    return parser


def _run(args: argparse.Namespace) -> int:
    parsed = parse_log(args.log, args.pattern)
    report = detect_drift(parsed, window=args.window, threshold=args.threshold, baseline=args.baseline)

    if args.command == "scan":
        print(json.dumps(report_to_dict(report), indent=2))
        return 0

    if args.command == "report":
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report_to_dict(report), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {output}")
        return 0

    if args.command == "export":
        series = [parsed.channels[topic] for topic in sorted(parsed.channels)]
        out = export_bundle(args.out, report, series)
        print(f"wrote {out}")
        return 0

    return 2


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    try:
        return _run(args)
    except (McapParseError, ValueError) as exc:
        print(f"mcap-drift: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

