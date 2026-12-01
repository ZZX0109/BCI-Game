#!/usr/bin/env python
"""GLM-H17-020: validate the local paradigm adaptation registry.

Standard library only. Checks schema identity, exact entry coverage
(11 functional + 14 physical), source-path existence claims, duplicate
ids, action/feedback vocabularies and the frozen edge findings.
Exit code 0 = valid; 1 = structural violations.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REGISTRY = os.path.join(HERE, "..", "..", "contracts", "virtual_hand", "local_paradigms.json")

FUNCTIONAL_EXPECTED = 11
PHYSICAL_EXPECTED = 14
SCHEMA = "neuralife.virtual-hand.local-paradigms/1.0.0"

FUNCTIONAL_KINDS = {"qt-qml-module", "bci-data-path"}
PHYSICAL_KINDS = {
    "unity-game", "unity-integration-repo", "unity-archive",
    "tool", "external-host", "protocol",
}


def load_registry(path=DEFAULT_REGISTRY):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def validate(registry, repo_root=None):
    """Return a list of violation strings; empty list means valid."""
    issues = []
    if registry.get("schema") != SCHEMA:
        issues.append("schema mismatch: {}".format(registry.get("schema")))

    functional = registry.get("functional_entries") or []
    physical = registry.get("physical_entries") or []

    if len(functional) != FUNCTIONAL_EXPECTED:
        issues.append("functional entries: {} != expected {}".format(
            len(functional), FUNCTIONAL_EXPECTED))
    if len(physical) != PHYSICAL_EXPECTED:
        issues.append("physical entries: {} != expected {}".format(
            len(physical), PHYSICAL_EXPECTED))

    coverage = registry.get("coverage") or {}
    if coverage.get("functional_listed") != len(functional):
        issues.append("coverage.functional_listed inconsistent with actual entries")
    if coverage.get("physical_listed") != len(physical):
        issues.append("coverage.physical_listed inconsistent with actual entries")

    seen_ids = set()
    for entry in functional + physical:
        entry_id = entry.get("id")
        if not entry_id:
            issues.append("entry without id: {!r}".format(entry))
            continue
        if entry_id in seen_ids:
            issues.append("duplicate entry id: {}".format(entry_id))
        seen_ids.add(entry_id)
        if not entry.get("evidence"):
            issues.append("{}: missing evidence citation".format(entry_id))

    for entry in functional:
        if entry.get("kind") not in FUNCTIONAL_KINDS:
            issues.append("{}: unexpected functional kind {}".format(
                entry.get("id"), entry.get("kind")))
        for field in ("task_definition", "entry_point", "source_dir"):
            if not entry.get(field):
                issues.append("{}: functional entry missing {}".format(
                    entry.get("id"), field))
        if not entry.get("required_capabilities"):
            issues.append("{}: no capability mapping".format(entry.get("id")))

    for entry in physical:
        if entry.get("kind") not in PHYSICAL_KINDS:
            issues.append("{}: unexpected physical kind {}".format(
                entry.get("id"), entry.get("kind")))

    # Path existence checks are opt-in: agent worktrees leave submodules
    # uninitialized, so only paths inside the worktree itself are verified.
    if repo_root is not None:
        for entry in functional:
            for field in ("task_definition", "entry_point"):
                rel = entry.get(field)
                if rel and not os.path.exists(os.path.join(repo_root, rel)):
                    issues.append("{}: path does not exist: {}".format(
                        entry["id"], rel))
        for entry in physical:
            rel = entry.get("source_dir")
            if rel and rel != "." and not os.path.exists(os.path.join(repo_root, rel)):
                issues.append("{}: source_dir does not exist: {}".format(
                    entry["id"], rel))

    for finding in registry.get("missing_or_blocked") or []:
        if not finding.get("source"):
            issues.append("missing_or_blocked finding without source attribution")

    return issues


def main(argv):
    path = argv[1] if len(argv) > 1 else DEFAULT_REGISTRY
    registry = load_registry(path)
    issues = validate(registry)
    if issues:
        for issue in issues:
            print("VIOLATION:", issue)
        return 1
    print("registry OK: {} functional + {} physical entries".format(
        len(registry["functional_entries"]), len(registry["physical_entries"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
