"""The `soop` command line."""

from __future__ import annotations

import argparse

from . import config, scenarios


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="soop",
        description="An outbound patient simulator that calls a clinic's AI phone agent.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    commands.add_parser("check", help="verify keys, scenarios and the dial allowlist")

    args = parser.parse_args(argv)
    if args.command == "check":
        return check()
    parser.error(f"unknown command {args.command!r}")
    return 2  # parser.error exits; this keeps the return type honest


def check() -> int:
    """Report on the environment, the dial allowlist and the scenarios. Exit 0 means ready."""
    config.load_env()
    failures = 0

    def report(status: str, subject: str, detail: str) -> None:
        nonlocal failures
        if status == "FAIL":
            failures += 1
        print(f"{status:<5} {subject:<10} {detail}")

    missing = config.missing_env(config.REQUIRED_ENV)
    if missing:
        report("FAIL", "env", f"missing {', '.join(missing)} (see .env.example)")
    else:
        report("ok", "env", ", ".join(config.REQUIRED_ENV))
        try:
            settings = config.load_settings()
        except config.ConfigError as e:
            report("FAIL", "env", str(e))
        else:
            needed = config.call_env(settings.stt_provider, settings.tts_provider)
            if later := config.missing_env(needed):
                report("warn", "env", f"{', '.join(later)} not set; needed to place calls")
            report(
                "ok",
                "models",
                f"llm {settings.llm_model} · stt {settings.stt_provider} · "
                f"tts {settings.tts_provider}",
            )

    try:
        config.check_allowlist()
    except config.NotAllowedNumber as e:
        report("FAIL", "allowlist", str(e))
    else:
        report("ok", "allowlist", f"dials only {config.TEST_LINE}")

    try:
        found = scenarios.load_all()
    except scenarios.ScenarioError as e:
        report("FAIL", "scenarios", str(e))
    else:
        report("ok", "scenarios", f"{len(found)} valid: {', '.join(s.id for s in found)}")

    return 1 if failures else 0
