"""Validate and migrate Neuralife hand-joint integer layouts.

A bare integer can have lost enum-name information. The official XR Hands enum
aliases BeginMarker/Wrist at 1, while Neuralife's old Palm-first enum aliased
LittleTip/EndMarker at 26. Conversion therefore returns an explicit EXACT,
LOSSY, AMBIGUOUS, or REJECTED result instead of silently guessing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = ROOT / "contracts" / "virtual_hand" / "joint_ids.json"
SCHEMA_VERSION = "neuralife.virtual-hand.joint-id-registry/1.0.0"
TARGET_LAYOUT = "neuralife.public26/1.0.0"
CONTEXTS = ("standalone", "joint_sample", "slot_table")
MARKER_NAMES = frozenset(("Invalid", "BeginMarker", "EndMarker"))
CANONICAL_NAMES = (
    "Wrist",
    "Palm",
    "ThumbMetacarpal",
    "ThumbProximal",
    "ThumbDistal",
    "ThumbTip",
    "IndexMetacarpal",
    "IndexProximal",
    "IndexIntermediate",
    "IndexDistal",
    "IndexTip",
    "MiddleMetacarpal",
    "MiddleProximal",
    "MiddleIntermediate",
    "MiddleDistal",
    "MiddleTip",
    "RingMetacarpal",
    "RingProximal",
    "RingIntermediate",
    "RingDistal",
    "RingTip",
    "LittleMetacarpal",
    "LittleProximal",
    "LittleIntermediate",
    "LittleDistal",
    "LittleTip",
)
OFFICIAL_ENUM_MEMBERS = (
    ("Invalid", 0),
    ("BeginMarker", 1),
    ("Wrist", 1),
    *tuple((name, index) for index, name in enumerate(CANONICAL_NAMES[1:], 2)),
    ("EndMarker", 27),
)


class RegistryError(ValueError):
    """Raised when the registry itself is inconsistent."""


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class MigrationResult:
    status: str
    source_layout: str
    source_id: Any
    context: str
    target_layout: str = TARGET_LAYOUT
    target_id: Optional[int] = None
    joint_name: Optional[str] = None
    reason: str = ""
    candidates: Tuple[str, ...] = ()
    assumptions: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        value = asdict(self)
        value["candidates"] = list(self.candidates)
        value["assumptions"] = list(self.assumptions)
        return value


@dataclass(frozen=True)
class JointIdLayout:
    name: str
    description: str
    mapping_to_canonical: Tuple[Optional[int], ...]
    marker_aliases: Mapping[int, Tuple[str, ...]]
    ambiguities: Mapping[int, Mapping[str, Any]]


class JointIdRegistry:
    def __init__(self, raw: Mapping[str, Any]):
        errors = validate_registry(raw)
        if errors:
            raise RegistryError("; ".join(errors))
        self.raw = raw
        self.joint_name_by_id = {
            item["id"]: item["name"] for item in raw["canonical_joints"]
        }
        self.joint_id_by_name = {
            name: joint_id for joint_id, name in self.joint_name_by_id.items()
        }
        self.layouts: Dict[str, JointIdLayout] = {}
        for name, item in raw["layouts"].items():
            self.layouts[name] = JointIdLayout(
                name=name,
                description=item["description"],
                mapping_to_canonical=tuple(item["mapping_to_canonical"]),
                marker_aliases={
                    int(key): tuple(value)
                    for key, value in item["marker_aliases"].items()
                },
                ambiguities={
                    int(key): value for key, value in item["ambiguities"].items()
                },
            )

    @classmethod
    def load(cls, path: Path = DEFAULT_REGISTRY) -> "JointIdRegistry":
        with path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        return cls(raw)

    def convert(
        self,
        source_layout: str,
        source_id: Any,
        context: str = "standalone",
        source_name: Optional[str] = None,
    ) -> MigrationResult:
        if not isinstance(source_layout, str):
            return self._rejected(
                repr(source_layout),
                source_id,
                str(context),
                "source layout must be a string",
            )
        if not isinstance(context, str) or context not in CONTEXTS:
            return self._rejected(source_layout, source_id, context, "unknown context")
        if source_name is not None and not isinstance(source_name, str):
            return self._rejected(
                source_layout,
                source_id,
                context,
                "source name must be a string when supplied",
            )
        layout = self.layouts.get(source_layout)
        if layout is None:
            return self._rejected(
                source_layout, source_id, context, "unknown layout version"
            )
        if isinstance(source_id, bool) or not isinstance(source_id, int):
            return self._rejected(
                source_layout,
                source_id,
                context,
                "joint ID must be an integer, not bool or another JSON type",
            )
        if source_id <= 0 or source_id >= len(layout.mapping_to_canonical):
            aliases = layout.marker_aliases.get(source_id, ())
            marker = aliases[0] if aliases else "sentinel or out-of-range value"
            return self._rejected(
                source_layout, source_id, context, f"{marker} is not a real joint"
            )

        target_id = layout.mapping_to_canonical[source_id]
        if target_id is None:
            return self._rejected(
                source_layout,
                source_id,
                context,
                "layout has no real-joint mapping for this value",
            )
        target_name = self.joint_name_by_id[target_id]
        aliases = layout.marker_aliases.get(source_id, ())
        ambiguity = layout.ambiguities.get(source_id)

        if source_name is not None:
            allowed = set(aliases) if aliases else {target_name}
            if source_name not in allowed:
                return self._rejected(
                    source_layout,
                    source_id,
                    context,
                    f"source name {source_name!r} does not match numeric value {source_id}",
                )
            if source_name in MARKER_NAMES:
                return self._rejected(
                    source_layout,
                    source_id,
                    context,
                    f"{source_name} is a marker, not a payload joint",
                )
            if source_name != target_name:
                return self._rejected(
                    source_layout,
                    source_id,
                    context,
                    f"source name {source_name!r} conflicts with canonical joint {target_name!r}",
                )
            return MigrationResult(
                status="EXACT",
                source_layout=source_layout,
                source_id=source_id,
                context=context,
                target_id=target_id,
                joint_name=target_name,
                reason="explicit source name resolves the numeric layout",
            )

        if ambiguity:
            candidates = tuple(ambiguity["candidates"])
            if context == "standalone":
                return MigrationResult(
                    status="AMBIGUOUS",
                    source_layout=source_layout,
                    source_id=source_id,
                    context=context,
                    reason=ambiguity["reason"],
                    candidates=candidates,
                )
            resolved_name = ambiguity["joint_context_name"]
            status = ambiguity["joint_context_status"]
            resolved_id = self.joint_id_by_name[resolved_name]
            assumptions: Tuple[str, ...] = ()
            if status == "LOSSY":
                assumptions = (
                    f"{context} excludes enum boundary markers; "
                    f"treat {source_id} as {resolved_name}",
                )
            return MigrationResult(
                status=status,
                source_layout=source_layout,
                source_id=source_id,
                context=context,
                target_id=resolved_id,
                joint_name=resolved_name,
                reason=ambiguity["reason"],
                candidates=candidates,
                assumptions=assumptions,
            )

        return MigrationResult(
            status="EXACT",
            source_layout=source_layout,
            source_id=source_id,
            context=context,
            target_id=target_id,
            joint_name=target_name,
            reason="numeric value has one real-joint meaning in the declared layout",
        )

    @staticmethod
    def _rejected(
        layout: str, source_id: Any, context: str, reason: str
    ) -> MigrationResult:
        return MigrationResult(
            status="REJECTED",
            source_layout=layout,
            source_id=source_id,
            context=context,
            reason=reason,
        )


def validate_registry(raw: Mapping[str, Any]) -> List[str]:
    errors: List[str] = []
    if not isinstance(raw, dict):
        return ["registry root must be an object"]
    if raw.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version mismatch")
    if raw.get("target_layout") != TARGET_LAYOUT:
        errors.append("target_layout mismatch")

    joints = raw.get("canonical_joints")
    if not isinstance(joints, list) or len(joints) != 26:
        errors.append("canonical_joints must contain exactly 26 entries")
        joints = []
    ids = [item.get("id") for item in joints if isinstance(item, dict)]
    names = [item.get("name") for item in joints if isinstance(item, dict)]
    if (
        ids != list(range(1, 27))
        or any(not _is_strict_int(joint_id) for joint_id in ids)
    ):
        errors.append("canonical joint IDs must be ordered 1..26")
    names_are_strings = (
        len(names) == 26
        and all(isinstance(name, str) and name for name in names)
    )
    if not names_are_strings or len(set(names)) != 26:
        errors.append("canonical joint names must be 26 unique non-empty strings")
    elif tuple(names) != CANONICAL_NAMES:
        errors.append("canonical joint names and order must match the frozen 26-joint contract")

    layouts = raw.get("layouts")
    if not isinstance(layouts, dict) or TARGET_LAYOUT not in layouts:
        errors.append("layouts must include the target public layout")
        return errors
    required_layouts = {
        TARGET_LAYOUT,
        "unity.xr.hands/1.4-enum",
        "neuralife.tracked-joint.palm-first/1",
    }
    if set(layouts) != required_layouts:
        errors.append("registry v1 must contain exactly the three verified layouts")
    expected = set(range(1, 27))
    for layout_name, layout in layouts.items():
        if not isinstance(layout, dict):
            errors.append(f"layout {layout_name} must be an object")
            continue
        if (
            not isinstance(layout.get("description"), str)
            or not layout["description"]
        ):
            errors.append(f"layout {layout_name} needs a non-empty description")
        mapping = layout.get("mapping_to_canonical")
        if (
            not isinstance(mapping, list)
            or len(mapping) != 27
            or mapping[0] is not None
        ):
            errors.append(
                f"layout {layout_name} mapping must be [null] plus 26 IDs"
            )
        elif (
            any(not _is_strict_int(value) for value in mapping[1:])
            or set(mapping[1:]) != expected
        ):
            errors.append(
                f"layout {layout_name} must map bijectively to canonical IDs 1..26"
            )
        aliases = layout.get("marker_aliases")
        ambiguities = layout.get("ambiguities")
        if not isinstance(aliases, dict) or not isinstance(ambiguities, dict):
            errors.append(
                f"layout {layout_name} aliases and ambiguities must be objects"
            )
            continue
        for key in aliases:
            try:
                alias_id = int(key)
            except (TypeError, ValueError):
                errors.append(
                    f"layout {layout_name} alias key must be an integer string"
                )
                continue
            alias_names = aliases[key]
            if (
                str(alias_id) != key
                or not isinstance(alias_names, list)
                or not alias_names
                or any(not isinstance(name, str) or not name for name in alias_names)
                or len(set(alias_names)) != len(alias_names)
            ):
                errors.append(
                    f"layout {layout_name} alias {key} must contain unique names"
                )
        for key, ambiguity in ambiguities.items():
            try:
                value = int(key)
            except (TypeError, ValueError):
                errors.append(
                    f"layout {layout_name} ambiguity key must be an integer string"
                )
                continue
            if key not in aliases:
                errors.append(
                    f"layout {layout_name} ambiguity {key} lacks declared aliases"
                )
            if not isinstance(ambiguity, dict):
                errors.append(
                    f"layout {layout_name} ambiguity {key} must be an object"
                )
                continue
            candidates = ambiguity.get("candidates")
            candidate_list = candidates if isinstance(candidates, list) else []
            status = ambiguity.get("joint_context_status")
            resolved = ambiguity.get("joint_context_name")
            reason = ambiguity.get("reason")
            if not isinstance(candidates, list) or len(candidates) < 2:
                errors.append(
                    f"layout {layout_name} ambiguity {key} needs at least two candidates"
                )
            elif candidates != aliases.get(key):
                errors.append(
                    f"layout {layout_name} ambiguity {key} candidates must equal declared aliases"
                )
            if status not in ("EXACT", "LOSSY"):
                errors.append(
                    f"layout {layout_name} ambiguity {key} has invalid joint-context status"
                )
            if resolved not in names:
                errors.append(
                    f"layout {layout_name} ambiguity {key} resolves to unknown joint"
                )
            elif resolved not in candidate_list:
                errors.append(
                    f"layout {layout_name} ambiguity {key} resolution is not a candidate"
                )
            if not isinstance(reason, str) or not reason:
                errors.append(
                    f"layout {layout_name} ambiguity {key} needs a non-empty reason"
                )
            if value <= 0 or value >= 27:
                errors.append(
                    f"layout {layout_name} ambiguity {key} must refer to a mapped joint value"
                )

    legacy = layouts.get("neuralife.tracked-joint.palm-first/1", {})
    if not isinstance(legacy, dict):
        legacy = {}
    legacy_aliases = legacy.get("marker_aliases", {})
    if not isinstance(legacy_aliases, dict):
        legacy_aliases = {}
    legacy_ambiguities = legacy.get("ambiguities", {})
    if not isinstance(legacy_ambiguities, dict):
        legacy_ambiguities = {}
    legacy_26 = legacy_ambiguities.get("26")
    if (
        not isinstance(legacy_26, dict)
        or legacy_26.get("joint_context_status") != "LOSSY"
    ):
        errors.append("legacy numeric ID 26 must be declared LOSSY in joint context")
    public = layouts.get(TARGET_LAYOUT, {})
    if not isinstance(public, dict):
        public = {}
    if (
        public.get("mapping_to_canonical") != [None] + list(range(1, 27))
        or public.get("marker_aliases") != {}
        or public.get("ambiguities") != {}
    ):
        errors.append("public26 layout must be an unambiguous identity mapping")
    official = layouts.get("unity.xr.hands/1.4-enum", {})
    if not isinstance(official, dict):
        official = {}
    official_aliases = official.get("marker_aliases", {})
    if not isinstance(official_aliases, dict):
        official_aliases = {}
    official_ambiguities = official.get("ambiguities", {})
    if not isinstance(official_ambiguities, dict):
        official_ambiguities = {}
    official_ambiguity = official_ambiguities.get("1")
    if (
        official.get("mapping_to_canonical") != [None] + list(range(1, 27))
        or official_aliases
        != {"1": ["BeginMarker", "Wrist"], "27": ["EndMarker"]}
        or set(official_ambiguities) != {"1"}
        or not isinstance(official_ambiguity, dict)
        or official_ambiguity.get("candidates")
        != ["BeginMarker", "Wrist"]
        or official_ambiguity.get("joint_context_name") != "Wrist"
        or official_ambiguity.get("joint_context_status") != "EXACT"
        or not official_ambiguity.get("reason")
    ):
        errors.append("official XR Hands 1.4 layout facts do not match evidence")
    if (
        legacy.get("mapping_to_canonical")
        != [None, 2, 1] + list(range(3, 27))
        or legacy_aliases != {"26": ["LittleTip", "EndMarker"]}
        or set(legacy_ambiguities) != {"26"}
    ):
        errors.append("legacy Palm-first layout must swap only 1/2 and expose alias 26")
    evidence = raw.get("evidence")
    required_evidence_kinds = {
        "local_official_package_source",
        "official_api_documentation",
        "official_manual",
    }
    if not isinstance(evidence, list) or len(evidence) != 3:
        errors.append("registry v1 requires exactly three primary evidence records")
    else:
        evidence_kinds = set()
        for item in evidence:
            if not isinstance(item, dict):
                errors.append("every evidence record must be an object")
                continue
            kind = item.get("kind")
            claim = item.get("verified_claim")
            if not isinstance(kind, str) or not kind:
                errors.append("every evidence kind must be a non-empty string")
                continue
            evidence_kinds.add(kind)
            if not isinstance(claim, str) or not claim:
                errors.append(
                    f"evidence {kind} needs a non-empty string verified_claim"
                )
            if kind == "local_official_package_source":
                if (
                    not isinstance(item.get("package"), str)
                    or not item["package"]
                    or not isinstance(item.get("path"), str)
                    or not item["path"]
                    or not isinstance(item.get("sha256"), str)
                    or re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) is None
                ):
                    errors.append(
                        "local official evidence needs package, path, and lowercase sha256"
                    )
            elif kind in ("official_api_documentation", "official_manual"):
                if (
                    not isinstance(item.get("package_family"), str)
                    or not item["package_family"]
                    or not isinstance(item.get("url"), str)
                    or not item["url"].startswith("https://docs.unity.cn/")
                ):
                    errors.append(
                        f"evidence {kind} needs a docs.unity.cn HTTPS URL and package family"
                    )
            else:
                errors.append(f"unsupported evidence kind {kind!r}")
        if evidence_kinds != required_evidence_kinds:
            errors.append("evidence kinds must exactly match the frozen v1 source set")
    if not isinstance(raw.get("version_note"), str) or not raw["version_note"]:
        errors.append("version_note must disclose the exact-version evidence boundary")
    return errors


def _strip_csharp_comments(source: str) -> str:
    """Mask comments plus string/char literals while preserving line structure."""
    output: List[str] = []
    index = 0
    length = len(source)
    while index < length:
        pair = source[index:index + 2]
        if pair == "//":
            output.extend((" ", " "))
            index += 2
            while index < length and source[index] != "\n":
                output.append(" ")
                index += 1
            continue
        if pair == "/*":
            output.extend((" ", " "))
            index += 2
            while index < length:
                if source[index:index + 2] == "*/":
                    output.extend((" ", " "))
                    index += 2
                    break
                output.append("\n" if source[index] == "\n" else " ")
                index += 1
            continue
        if pair == '@"':
            output.extend((" ", " "))
            index += 2
            while index < length:
                if source[index:index + 2] == '""':
                    output.extend((" ", " "))
                    index += 2
                    continue
                char = source[index]
                output.append("\n" if char == "\n" else " ")
                index += 1
                if char == '"':
                    break
            continue
        if source[index] in ('"', "'"):
            quote = source[index]
            output.append(" ")
            index += 1
            escaped = False
            while index < length:
                char = source[index]
                output.append("\n" if char == "\n" else " ")
                index += 1
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    break
            continue
        output.append(source[index])
        index += 1
    return "".join(output)


def _enum_body(source: str, enum_name: str) -> str:
    match = re.search(
        r"\benum\s+"
        + re.escape(enum_name)
        + r"(?:\s*:\s*[A-Za-z_]\w*)?\s*\{",
        source,
    )
    if not match:
        raise RegistryError(f"enum {enum_name} not found")
    start = match.end()
    depth = 1
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start:index]
    raise RegistryError(f"enum {enum_name} is not closed")


def parse_simple_csharp_enum(
    source: str, enum_name: str
) -> List[Tuple[str, int]]:
    body = _enum_body(_strip_csharp_comments(source), enum_name)
    members: List[Tuple[str, int]] = []
    values: Dict[str, int] = {}
    next_value = 0
    for raw in body.split(","):
        token = raw.strip()
        if not token:
            continue
        match = re.fullmatch(
            r"([A-Za-z_]\w*)\s*(?:=\s*([A-Za-z_]\w*|-?(?:0[xX][0-9A-Fa-f]+|\d+)))?",
            token,
        )
        if not match:
            raise RegistryError(f"unsupported enum expression: {token!r}")
        name, expression = match.groups()
        if expression is None:
            value = next_value
        elif re.fullmatch(r"-?(?:0[xX][0-9A-Fa-f]+|\d+)", expression):
            sign = -1 if expression.startswith("-") else 1
            literal = expression[1:] if sign < 0 else expression
            value = sign * int(literal, 0)
        elif expression in values:
            value = values[expression]
        else:
            raise RegistryError(f"unknown enum reference {expression!r}")
        members.append((name, value))
        values[name] = value
        next_value = value + 1
    return members


def audit_csharp_mirror(path: Path) -> Dict[str, Any]:
    source = path.read_text(encoding="utf-8-sig")
    members = parse_simple_csharp_enum(source, "TrackedJoint")
    values = dict(members)
    issues: List[Dict[str, str]] = []
    required = dict(OFFICIAL_ENUM_MEMBERS)
    for name, expected in required.items():
        if values.get(name) != expected:
            issues.append(
                {"code": "ID_VALUE", "message": f"{name} must equal {expected}"}
            )
    if tuple(members) != OFFICIAL_ENUM_MEMBERS:
        issues.append(
            {
                "code": "ENUM_SEQUENCE",
                "message": "TrackedJoint members must exactly mirror the official names, values, and declaration order",
            }
        )
    by_value: Dict[int, List[str]] = {}
    for name, value in members:
        by_value.setdefault(value, []).append(name)
    for value, owners in sorted(by_value.items()):
        if len(owners) > 1 and not (
            value == 1 and set(owners) == {"BeginMarker", "Wrist"}
        ):
            issues.append(
                {
                    "code": "ENUM_ALIAS",
                    "message": f"value {value} has aliases {owners}",
                }
            )
    if "JointCount" in values:
        issues.append(
            {
                "code": "COUNT_IN_ENUM",
                "message": "JointCount must be an external storage constant, not an enum member",
            }
        )
    if not re.search(
        r"\bpublic\s+const\s+int\s+JointCount\s*=\s*27\b",
        _strip_csharp_comments(source),
    ):
        issues.append(
            {
                "code": "COUNT_CONST_MISSING",
                "message": "external const int JointCount = 27 was not found",
            }
        )
    return {
        "decision": "ACCEPT" if not issues else "REWORK",
        "source": str(path),
        "members": [
            {"name": name, "value": value} for name, value in members
        ],
        "issues": issues,
    }


def _print(value: Mapping[str, Any]) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate", help="validate the immutable joint-layout registry")
    convert = sub.add_parser(
        "convert", help="migrate one declared numeric ID to public26"
    )
    convert.add_argument("--source-layout", required=True)
    convert.add_argument("--source-id", required=True, type=int)
    convert.add_argument("--context", choices=CONTEXTS, default="standalone")
    convert.add_argument("--source-name")
    sweep = sub.add_parser(
        "sweep", help="sweep an integer range and expose every non-exact result"
    )
    sweep.add_argument("--source-layout", required=True)
    sweep.add_argument("--minimum", type=int, default=-2)
    sweep.add_argument("--maximum", type=int, default=30)
    sweep.add_argument("--context", choices=CONTEXTS, default="standalone")
    audit = sub.add_parser(
        "audit-csharp", help="audit a TrackedJoint C# mirror"
    )
    audit.add_argument("--source", type=Path, required=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        registry = JointIdRegistry.load(args.registry)
    except (OSError, json.JSONDecodeError, RegistryError, KeyError, TypeError) as exc:
        _print({"status": "INVALID_REGISTRY", "error": str(exc)})
        return 5
    if args.command == "validate":
        _print(
            {
                "status": "VALID",
                "schema_version": SCHEMA_VERSION,
                "layouts": sorted(registry.layouts),
            }
        )
        return 0
    if args.command == "convert":
        result = registry.convert(
            args.source_layout,
            args.source_id,
            args.context,
            args.source_name,
        )
        _print(result.to_dict())
        return {
            "EXACT": 0,
            "LOSSY": 4,
            "AMBIGUOUS": 3,
            "REJECTED": 2,
        }[result.status]
    if args.command == "sweep":
        results = [
            registry.convert(
                args.source_layout, value, args.context
            ).to_dict()
            for value in range(args.minimum, args.maximum + 1)
        ]
        _print(
            {
                "source_layout": args.source_layout,
                "context": args.context,
                "results": results,
            }
        )
        return 0
    if args.command == "audit-csharp":
        try:
            result = audit_csharp_mirror(args.source)
        except (OSError, RegistryError) as exc:
            _print({"decision": "ERROR", "error": str(exc)})
            return 2
        _print(result)
        return 0 if result["decision"] == "ACCEPT" else 1
    raise AssertionError(args.command)


if __name__ == "__main__":
    sys.exit(main())
