"""Command line interface: python -m tools.shared_test_runner <command>."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import __version__, reports, safety
from .config import RunnerConfig, load_config
from .executor import run_cases
from .models import STATUSES, RunnerError, SuiteError
from .storage import RunStore
from .suite_loader import (
    MODULES,
    Suite,
    load_module_suite,
    load_suite_file,
    resolve_module,
    select_cases,
)
from .transport import Transport

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BLOCKED = 2
EXIT_ERROR = 3


def choose_module(input_fn: Callable[[str], str] = input, output: Callable[[str], None] = print) -> str:
    """Interactive module menu (used when --module is omitted in a terminal)."""
    ids = list(MODULES)
    output("Select a test suite:")
    for n, mid in enumerate(ids, start=1):
        output(f"  {n}. {MODULES[mid].label}")
    answer = input_fn("Enter a number or module name: ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(ids):
        return ids[int(answer) - 1]
    return resolve_module(answer)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m tools.shared_test_runner",
        description="Vidyro shared test runner: run module test suites against localhost "
        "(or an approved staging server) and keep PASS / FAIL / BLOCKED history.",
    )
    p.add_argument("--version", action="version", version=f"shared_test_runner {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("list-modules", help="show the available module suites")

    lt = sub.add_parser("list-tests", help="list the test cases of a module")
    lt.add_argument("--module", "-m", required=True)

    v = sub.add_parser("validate", help="check suite files without sending any request")
    v.add_argument("--module", "-m", help="one module (default: all)")
    v.add_argument("--suite-file", type=Path, help="validate a specific JSON file")

    r = sub.add_parser("run", help="execute a suite")
    r.add_argument("--module", "-m", help="module to run (menu shown if omitted in a terminal)")
    r.add_argument("--suite-file", type=Path, help="run a suite file from another location")
    r.add_argument("--test-id", "-t", action="append", default=[], help="run only this test id (repeatable)")
    r.add_argument("--tag", action="append", default=[], help="run only tests with this tag (repeatable)")
    r.add_argument("--owner", help="run only this owner's tests")
    r.add_argument("--run-by", help="name recorded for this run (default: VIDYRO_TEST_RUN_BY or OS user)")
    r.add_argument("--no-save", action="store_true", help="do not store the run in local history")
    r.add_argument("--export-json", type=Path, metavar="FILE", help="also write the run as JSON")
    r.add_argument("--export-csv", type=Path, metavar="FILE", help="also write the run as CSV")

    h = sub.add_parser("history", help="list previous runs")
    h.add_argument("--module", "-m")
    h.add_argument("--limit", type=int, default=20)

    s = sub.add_parser("show", help="show one previous run in detail")
    s.add_argument("run_id")
    s.add_argument("--status", choices=STATUSES, help="only show results with this status")
    s.add_argument("--details", action="store_true", help="show expected/actual/reason per test")

    e = sub.add_parser("export", help="export a previous run")
    e.add_argument("run_id")
    e.add_argument("--format", "-f", choices=("json", "csv"), required=True)
    e.add_argument("--output", "-o", type=Path, required=True)

    sub.add_parser("check-config", help="show the effective configuration (never prints secrets)")
    return p


def _config(env: Mapping[str, str], args: argparse.Namespace) -> RunnerConfig:
    return load_config(env, run_by=getattr(args, "run_by", None))


def _load(args: argparse.Namespace, config: RunnerConfig, module: str | None) -> Suite:
    if getattr(args, "suite_file", None):
        return load_suite_file(args.suite_file, expected_module=module)
    assert module
    return load_module_suite(module, config.suites_dir)


def _cmd_list_modules(config: RunnerConfig, out) -> int:
    out(f"{'Module id':<12} {'Name':<14} Tests")
    for mid, info in MODULES.items():
        try:
            count = f"{len(load_module_suite(mid, config.suites_dir).cases)}"
        except SuiteError as exc:
            count = "INVALID - " + str(exc).splitlines()[0]
        out(f"{mid:<12} {info.label:<14} {count}")
    return EXIT_OK


def _cmd_list_tests(args, config, out) -> int:
    suite = load_module_suite(args.module, config.suites_dir)
    out(f"{'ID':<22} {'Method':<7} {'Endpoint':<32} {'Owner':<14} Tags")
    for c in suite.cases:
        flag = "  [BLOCKED: " + c.blocked_reason[:40] + "]" if c.blocked_reason else ""
        out(f"{c.id:<22} {c.method:<7} {c.endpoint:<32} {c.owner:<14} {','.join(c.tags)}{flag}")
    return EXIT_OK


def _cmd_validate(args, config, out) -> int:
    targets: list[tuple[str, Callable[[], Suite]]] = []
    if args.suite_file:
        targets.append((str(args.suite_file), lambda: load_suite_file(args.suite_file)))
    else:
        modules = [resolve_module(args.module)] if args.module else list(MODULES)
        targets += [(m, lambda m=m: load_module_suite(m, config.suites_dir)) for m in modules]
    bad = 0
    for label, loader in targets:
        try:
            suite = loader()
            out(f"OK       {label}: {len(suite.cases)} test case(s)")
        except SuiteError as exc:
            bad += 1
            out(f"INVALID  {label}\n{exc}")
    return EXIT_ERROR if bad else EXIT_OK


def _cmd_run(args, config, out, transport, env, input_fn) -> int:
    module = None
    if args.module:
        module = resolve_module(args.module)
    elif not args.suite_file:
        if not sys.stdin.isatty() and input_fn is input:
            raise SuiteError("--module is required when not running in an interactive terminal")
        module = choose_module(input_fn, out)
    suite = _load(args, config, module)
    cases = select_cases(suite.cases, args.test_id, args.tag, args.owner)
    if not cases:
        raise SuiteError("No test cases matched the selection; nothing to run.")

    out(f"Running {len(cases)} test(s) from {reports.module_label(suite.module)} against {config.base_url} "
        f"[{config.environment}]\n")
    record = run_cases(cases, config, suite.module, transport=transport, env=env, run_by=config.run_by)
    out(reports.format_summary(record))

    if not args.no_save:
        path = RunStore(config.results_dir).save(record)
        out(f"\nSaved run to {path}")
    for fmt, target in (("json", args.export_json), ("csv", args.export_csv)):
        if target:
            out(f"Exported {fmt.upper()} to {reports.write_export(record, fmt, target)}")

    s = record.summary
    if s["failed"]:
        return EXIT_FAILED
    return EXIT_BLOCKED if s["blocked"] else EXIT_OK


def _cmd_history(args, config, out) -> int:
    module = resolve_module(args.module) if args.module else None
    store = RunStore(config.results_dir)
    out(reports.format_history(store.list_runs(module, args.limit)))
    for name in store.skipped:
        out(f"warning: skipped unreadable run file {name}")
    return EXIT_OK


def _cmd_show(args, config, out) -> int:
    record = RunStore(config.results_dir).get(args.run_id)
    if args.status or args.details:
        out(reports.format_summary(record))
        out("\nDetails\n-------")
        out(reports.format_result_details(record, args.status))
    else:
        out(reports.format_summary(record))
    return EXIT_OK


def _cmd_export(args, config, out) -> int:
    record = RunStore(config.results_dir).get(args.run_id)
    out(f"Exported {args.format.upper()} to {reports.write_export(record, args.format, args.output)}")
    return EXIT_OK


def _cmd_check_config(config, env, out) -> int:
    out(f"Environment : {config.environment}")
    out(f"Base URL    : {config.base_url}  (validated)")
    out(f"Run by      : {config.run_by}")
    out(f"Suites dir  : {config.suites_dir}")
    out(f"Results dir : {config.results_dir}")
    if config.staging_approval:
        out(f"Staging approval reference: {config.staging_approval}")
    names = sorted(n for n in env if n.startswith(safety.ENV_PREFIX) and n not in safety.RESERVED_ENV_NAMES)
    out("Test variables set (values are never shown): " + (", ".join(names) if names else "none"))
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    out: Callable[[str], None] = print,
    input_fn: Callable[[str], str] = input,
) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles may not encode every character
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    env = os.environ if env is None else env
    args = build_parser().parse_args(argv)
    try:
        config = _config(env, args)
        if args.command == "list-modules":
            return _cmd_list_modules(config, out)
        if args.command == "list-tests":
            return _cmd_list_tests(args, config, out)
        if args.command == "validate":
            return _cmd_validate(args, config, out)
        if args.command == "run":
            return _cmd_run(args, config, out, transport, env, input_fn)
        if args.command == "history":
            return _cmd_history(args, config, out)
        if args.command == "show":
            return _cmd_show(args, config, out)
        if args.command == "export":
            return _cmd_export(args, config, out)
        if args.command == "check-config":
            return _cmd_check_config(config, env, out)
    except RunnerError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_ERROR  # pragma: no cover
