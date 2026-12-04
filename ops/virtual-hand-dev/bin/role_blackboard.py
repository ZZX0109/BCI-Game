#!/usr/bin/env python3
"""Role-bound, DPAPI-backed gateway to the shared Blackboard controller.

Codex, ZCode and DeepSeek sessions call the fixed-role PowerShell launchers
next to this file.  The gateway rejects caller-supplied actor/root overrides,
decrypts only that role's token into the child environment, and never prints
the plaintext token.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import worker


ALLOWED = {
    "status",
    "add-task",
    "register-batch",
    "transition-task",
    "delegate-task",
    "enroll-luna",
    "version-task-spec",
    "append-message",
    "transition-message",
    "supersede-terminal-messages",
    "update-region",
}


class GatewayError(RuntimeError):
    pass


def controller_argv(root: Path, role: str, forwarded: list[str]) -> list[str]:
    if role not in {"codex", "glm", "deepseek", "luna"}:
        raise GatewayError("manual Blackboard gateway only permits codex, glm, deepseek or luna")
    if not forwarded or forwarded[0] not in ALLOWED:
        raise GatewayError(f"command must be one of: {', '.join(sorted(ALLOWED))}")
    if forwarded[0] in {"add-task", "register-batch", "delegate-task", "enroll-luna"} and role != "codex":
        raise GatewayError(f"{forwarded[0]} is restricted to the codex role")
    if any(value == "--actor" or value.startswith("--actor=") or value == "--root" or value.startswith("--root=")
           for value in forwarded):
        raise GatewayError("actor/root overrides are forbidden")
    controller = root / "bin" / "blackboardctl.py"
    if not controller.is_file():
        raise GatewayError(f"Blackboard controller is missing: {controller}")
    argv = [sys.executable, str(controller), "--root", str(root), forwarded[0]]
    if forwarded[0] != "status":
        argv.extend(["--actor", role])
    argv.extend(forwarded[1:])
    return argv


def run(root: Path, role: str, forwarded: list[str]) -> int:
    worker.set_root(root)
    argv = controller_argv(root, role, forwarded)
    env = dict(os.environ)
    token_name = worker.TOKEN_ENV[role]
    token = worker.role_token(role)
    try:
        env[token_name] = token
        proc = subprocess.run(argv, env=env, check=False)
        return proc.returncode
    finally:
        env.pop(token_name, None)
        token = ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--role", required=True, choices=("codex", "glm", "deepseek", "luna"))
    args, forwarded = parser.parse_known_args(argv)
    try:
        return run(Path(args.root).resolve(), args.role, forwarded)
    except (GatewayError, worker.WorkerError, OSError, ValueError) as exc:
        print(f"Blackboard gateway error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
