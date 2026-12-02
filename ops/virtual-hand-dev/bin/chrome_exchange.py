#!/usr/bin/env python3
"""Local evidence envelope for human-mediated Chrome GPT exchanges.

This tool does not send content to a browser.  It prepares a redacted packet,
records an observed response with evidence, and lets Codex record a decision.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "logs" / "chrome"
LOCK = ROOT / "state" / "chrome_exchange.lock"
ROLE_AUTH = ROOT / "state" / "role_auth.json"
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{10,}"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)\S+"),
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)\S+"),
]


def set_root(root: str | Path) -> None:
    global ROOT, STORE, LOCK, ROLE_AUTH
    ROOT = Path(root).resolve()
    STORE = ROOT / "logs" / "chrome"
    LOCK = ROOT / "state" / "chrome_exchange.lock"
    ROLE_AUTH = ROOT / "state" / "role_auth.json"


class ExchangeError(RuntimeError):
    pass


@contextmanager
def exclusive_lock(timeout: float = 10.0):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise ExchangeError("Chrome exchange lock timeout")
            time.sleep(0.03)
    try:
        yield
    finally:
        LOCK.unlink(missing_ok=True)


def authenticate_codex() -> None:
    if not ROLE_AUTH.exists():
        raise ExchangeError("Codex role authentication is not provisioned")
    auth = json.loads(ROLE_AUTH.read_text(encoding="utf-8"))
    entry = auth.get("roles", {}).get("codex")
    token = os.environ.get("NEURALIFE_CODEX_TOKEN", "")
    if not entry or not token:
        raise ExchangeError("Codex role token is unavailable")
    digest = hashlib.pbkdf2_hmac("sha256", token.encode(), bytes.fromhex(entry["salt"]), entry["iterations"]).hex()
    if not hmac.compare_digest(digest, entry["digest"]):
        raise ExchangeError("Codex role authentication failed")


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def redact(text: str) -> tuple[str, int]:
    count = 0
    for pattern in SECRET_PATTERNS:
        text, hits = pattern.subn(lambda m: (m.group(1) if m.lastindex else "") + "[REDACTED_SECRET]", text)
        count += hits
    return text, count


def path_for(exchange_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", exchange_id):
        raise ExchangeError("invalid exchange id")
    return STORE / f"{exchange_id}.json"


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def load(exchange_id: str) -> dict[str, Any]:
    path = path_for(exchange_id)
    if not path.exists():
        raise ExchangeError(f"unknown exchange: {exchange_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def file_evidence(path_value: str) -> dict[str, str]:
    path = Path(path_value).resolve()
    if not path.is_file():
        raise ExchangeError(f"evidence file does not exist: {path}")
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def evidence_current(reference: Any) -> bool:
    if not isinstance(reference, dict) or not reference.get("path") or not reference.get("sha256"):
        return False
    path = Path(reference["path"])
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == reference["sha256"]


def cmd_prepare(args: argparse.Namespace) -> dict[str, Any]:
    if not args.privacy_attested:
        raise ExchangeError("privacy attestation required: confirm the packet contains no patient data or private source")
    body = Path(args.input_file).read_text(encoding="utf-8")
    clean, redactions = redact(body)
    exchange_id = args.exchange_id or f"chrome-{datetime.now():%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    path = path_for(exchange_id)
    record = {
        "schema": 1,
        "id": exchange_id,
        "status": "PREPARED_NOT_SENT",
        "created_at": now(),
        "source_sha256": hashlib.sha256(body.encode()).hexdigest(),
        "packet_sha256": hashlib.sha256(clean.encode()).hexdigest(),
        "redaction_count": redactions,
        "packet": clean,
        "task_id": args.task_id,
        "interval_minutes": args.interval_minutes,
        "transmission": None,
        "reply": None,
        "decision": None,
    }
    with exclusive_lock():
        if path.exists():
            raise ExchangeError(f"duplicate exchange id: {exchange_id}")
        atomic_json(path, record)
    return {"status": record["status"], "exchange_id": exchange_id, "path": str(path), "redaction_count": redactions}


def cmd_mark_sent(args: argparse.Namespace) -> dict[str, Any]:
    with exclusive_lock():
        record = load(args.exchange_id)
        if record["status"] != "PREPARED_NOT_SENT":
            raise ExchangeError(f"mark-sent requires PREPARED_NOT_SENT, got {record['status']}")
        evidence = file_evidence(args.evidence_file)
        record["status"] = "SENT_AWAITING_REPLY"
        record["transmission"] = {"sent_at": args.sent_at or now(), "evidence": evidence, "actual_model_display": args.actual_model_display,
                                  "transport": "human-verified", "transmitted": True, "test_only": False}
        atomic_json(path_for(args.exchange_id), record)
    return {"status": record["status"], "exchange_id": args.exchange_id}


def cmd_record_reply(args: argparse.Namespace) -> dict[str, Any]:
    with exclusive_lock():
        record = load(args.exchange_id)
        if record["status"] != "SENT_AWAITING_REPLY":
            raise ExchangeError("reply may only be recorded after a real sent marker")
        reply = Path(args.reply_file).read_text(encoding="utf-8")
        evidence = file_evidence(args.evidence_file)
        record["reply"] = {"received_at": args.received_at or now(), "text": reply, "sha256": hashlib.sha256(reply.encode()).hexdigest(), "evidence": evidence}
        record["status"] = "REPLY_RECORDED_UNVERIFIED"
        atomic_json(path_for(args.exchange_id), record)
    return {"status": record["status"], "exchange_id": args.exchange_id}


def cmd_decide(args: argparse.Namespace) -> dict[str, Any]:
    if args.actor != "codex":
        raise ExchangeError("only Codex may decide how to use Chrome advice")
    authenticate_codex()
    with exclusive_lock():
        record = load(args.exchange_id)
        if record["status"] != "REPLY_RECORDED_UNVERIFIED":
            raise ExchangeError("cannot decide without a recorded reply")
        record["decision"] = {"actor": args.actor, "outcome": args.outcome, "rationale": args.rationale, "decided_at": now()}
        record["status"] = "DECIDED_TEST_ONLY" if record["transmission"].get("test_only") else "DECIDED"
        atomic_json(path_for(args.exchange_id), record)
    return {"status": record["status"], "outcome": args.outcome, "exchange_id": args.exchange_id}


def cmd_status(args: argparse.Namespace) -> dict[str, Any]:
    with exclusive_lock():
        record = load(args.exchange_id)
    real_chain = (record["status"] == "DECIDED" and record.get("transmission", {}).get("transmitted") is True
                  and not record.get("transmission", {}).get("test_only")
                  and evidence_current(record.get("transmission", {}).get("evidence"))
                  and evidence_current(record.get("reply", {}).get("evidence")) and bool(record.get("decision")))
    return {
        "exchange_id": record["id"],
        "status": record["status"],
        "chain_complete": real_chain,
        "test_chain_complete": record["status"] == "DECIDED_TEST_ONLY",
        "blocker": None if real_chain else "real browser transmission/reply/decision chain is incomplete or its evidence changed",
    }


def cmd_mock_transmit(args: argparse.Namespace) -> dict[str, Any]:
    """Exercise the transport state machine without claiming a real browser send."""
    with exclusive_lock():
        record = load(args.exchange_id)
        if record["status"] != "PREPARED_NOT_SENT":
            raise ExchangeError("mock-transmit requires PREPARED_NOT_SENT")
        receipt_path = Path(args.receipt_file).resolve()
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("packet_sha256") != record["packet_sha256"] or receipt.get("transmitted") is not True:
            raise ExchangeError("mock transport receipt does not prove the prepared packet was accepted")
        record["transmission"] = {"sent_at": receipt.get("sent_at") or now(), "evidence": file_evidence(str(receipt_path)),
                                  "actual_model_display": receipt.get("actual_model_display", "MOCK"), "transport": "mock",
                                  "transmitted": True, "test_only": True}
        record["status"] = "SENT_AWAITING_REPLY"
        atomic_json(path_for(args.exchange_id), record)
    return {"status": record["status"], "exchange_id": args.exchange_id, "test_only": True}


def cmd_validate_120(args: argparse.Namespace) -> dict[str, Any]:
    record = load(args.exchange_id)
    transmission = record.get("transmission") or {}
    reply = record.get("reply") or {}
    checks = {
        "task_id": bool(record.get("task_id")),
        "interval_120": record.get("interval_minutes") == 120,
        "transmission": bool(transmission.get("transmitted")) and not transmission.get("test_only") and evidence_current(transmission.get("evidence")),
        "reply": bool(reply.get("sha256")) and evidence_current(reply.get("evidence")),
        "decision": bool(record.get("decision")),
        "persisted": path_for(args.exchange_id).is_file(),
    }
    return {"status": "PASS" if all(checks.values()) else "BLOCKED", "exchange_id": args.exchange_id, "checks": checks}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT), help="agent_ops deployment root (global option, before subcommand)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--input-file", required=True)
    p.add_argument("--exchange-id")
    p.add_argument("--task-id", required=True)
    p.add_argument("--interval-minutes", required=True, type=int)
    p.add_argument("--privacy-attested", action="store_true", help="confirm no patient data or private source is present")
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser("mark-sent")
    p.add_argument("--exchange-id", required=True)
    p.add_argument("--sent-at")
    p.add_argument("--evidence-file", required=True)
    p.add_argument("--actual-model-display", required=True)
    p.set_defaults(func=cmd_mark_sent)
    p = sub.add_parser("record-reply")
    p.add_argument("--exchange-id", required=True)
    p.add_argument("--reply-file", required=True)
    p.add_argument("--received-at")
    p.add_argument("--evidence-file", required=True)
    p.set_defaults(func=cmd_record_reply)
    p = sub.add_parser("decide")
    p.add_argument("--exchange-id", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--outcome", required=True, choices=("ADOPT", "MODIFY", "REJECT"))
    p.add_argument("--rationale", required=True)
    p.set_defaults(func=cmd_decide)
    p = sub.add_parser("status")
    p.add_argument("--exchange-id", required=True)
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("mock-transmit")
    p.add_argument("--exchange-id", required=True)
    p.add_argument("--receipt-file", required=True)
    p.set_defaults(func=cmd_mock_transmit)
    p = sub.add_parser("validate-120")
    p.add_argument("--exchange-id", required=True)
    p.set_defaults(func=cmd_validate_120)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        set_root(args.root)
        result = args.func(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ExchangeError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
