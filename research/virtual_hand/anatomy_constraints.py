#!/usr/bin/env python3
"""Versioned anatomical constraint manifest and validator (DS-H01-020).

Every anatomical bound in this project has to answer four questions before it
may influence anything: **what unit is it in, where did it come from, how
uncertain is it, and which population does it describe?** A bare number cannot
answer any of them, so a bare number is not admissible evidence.

This module makes those four facts part of the type, and refuses any constraint
that cannot supply them. It is deliberately strict in one direction only: the
failure mode being prevented is an unsourced number quietly becoming an
engineering admission.

Evidence grades and what each may justify
----------------------------------------
``MEASURED``   taken on the target subject or population. May justify an
               admission decision.
``PUBLISHED``  taken from a cited source with a stated population scope. May
               justify an admission *for that population*.
``SYNTHETIC``  invented for testing. May regression-test code; may **never**
               justify an admission or be reported as a population bound.
``INFERRED``   derived rather than observed. May justify neither.

That table is the whole point. A synthetic fixture is a perfectly good reason
for a test to pass and a completely unacceptable basis for claiming a device
fits a human hand, so the grade is checked against the *intended use*, not just
recorded.

Refusal, not clamping
---------------------
The validator refuses and names a reason. It never silently widens a bound,
drops an unsourced entry or substitutes a population mean, because each of those
turns a missing fact into a confident-looking number.

Coverage is measured against the frozen H18 layout: 26 real joints with ids
``1..26``. The legacy 27-slot table that includes a sentinel at slot 0 is a
different object and is never used to compute coverage.

Synthetic values only. No device, patient or clinical claim is made.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA_ID = "neuralife.virtual-hand.anatomy-constraints/1.0.0"

#: Frozen H18 layout identity. Coverage and joint identity are defined by these,
#: not by whatever a caller happens to pass.
LAYOUT_ID = "unity.xr.hands"
LAYOUT_VERSION = "1.4.3"
REAL_JOINT_COUNT = 26
LEGACY_SLOT_COUNT = 27
INVALID_JOINT_ID = 0
FIRST_JOINT_ID = 1
LAST_JOINT_ID = 26

#: Authoritative H18 names, indexed by joint id. Index 0 is the Invalid
#: sentinel and is not a joint.
JOINT_NAMES: Tuple[str, ...] = (
    "Invalid", "Wrist", "Palm",
    "ThumbMetacarpal", "ThumbProximal", "ThumbDistal", "ThumbTip",
    "IndexMetacarpal", "IndexProximal", "IndexIntermediate", "IndexDistal",
    "IndexTip",
    "MiddleMetacarpal", "MiddleProximal", "MiddleIntermediate", "MiddleDistal",
    "MiddleTip",
    "RingMetacarpal", "RingProximal", "RingIntermediate", "RingDistal",
    "RingTip",
    "LittleMetacarpal", "LittleProximal", "LittleIntermediate", "LittleDistal",
    "LittleTip",
)
JOINT_IDS: Tuple[int, ...] = tuple(range(FIRST_JOINT_ID, LAST_JOINT_ID + 1))

# ------------------------------------------------------------------ grades ---

EVIDENCE_MEASURED = "MEASURED"
EVIDENCE_PUBLISHED = "PUBLISHED"
EVIDENCE_SYNTHETIC = "SYNTHETIC"
EVIDENCE_INFERRED = "INFERRED"
ALL_EVIDENCE_GRADES = (EVIDENCE_MEASURED, EVIDENCE_PUBLISHED,
                       EVIDENCE_SYNTHETIC, EVIDENCE_INFERRED)

USE_ADMISSION = "admission"
USE_REGRESSION = "regression"
ALL_USES = (USE_ADMISSION, USE_REGRESSION)

#: Which grades may justify which use. SYNTHETIC and INFERRED are confined to
#: regression testing on purpose: see the module docstring.
ALLOWED_USE: Dict[str, frozenset] = {
    EVIDENCE_MEASURED: frozenset({USE_ADMISSION, USE_REGRESSION}),
    EVIDENCE_PUBLISHED: frozenset({USE_ADMISSION, USE_REGRESSION}),
    EVIDENCE_SYNTHETIC: frozenset({USE_REGRESSION}),
    EVIDENCE_INFERRED: frozenset(),
}

# ----------------------------------------------------------------- mutable ---
# These two exist so the fault matrix can mutate a manifest in a controlled
# way. A mutable default shared between instances would be a far worse bug than
# the one being tested for.

MUTATION_POPULATION = "population_scope"
MUTATION_UNSOURCE = "unsourced_value"
MUTATION_MIRROR = "mirror_axis"
MUTATION_SCALE = "scale_outlier"
MUTATION_MISSING_JOINT = "missing_joint"
MUTATION_UNIT = "unit_mismatch"
ALL_MUTATIONS = (MUTATION_POPULATION, MUTATION_UNSOURCE, MUTATION_MIRROR,
                 MUTATION_SCALE, MUTATION_MISSING_JOINT, MUTATION_UNIT)

# -------------------------------------------------------------------- kinds ---

KIND_BONE_LENGTH = "bone_length"
KIND_AXIS = "axis"
KIND_ROM = "rom"
ALL_KINDS = (KIND_BONE_LENGTH, KIND_AXIS, KIND_ROM)

#: The one admissible unit per kind. A constraint in any other unit is refused
#: rather than converted, because silent unit conversion is how a centimetre
#: becomes a metre.
REQUIRED_UNIT: Dict[str, str] = {
    KIND_BONE_LENGTH: "m",
    KIND_AXIS: "1",
    KIND_ROM: "rad",
}
UNIT_METRE = "m"
UNIT_RADIAN = "rad"
UNIT_DIMENSIONLESS = "1"

# ---------------------------------------------------------------- refusals ---

REFUSAL_MALFORMED = "MALFORMED_CONSTRAINT"
REFUSAL_UNKNOWN_JOINT = "UNKNOWN_JOINT"
REFUSAL_MISSING_JOINT = "MISSING_JOINT"
REFUSAL_UNSOURCED = "UNSOURCED_VALUE"
REFUSAL_UNKNOWN_SOURCE = "UNKNOWN_SOURCE"
#: The constraint's SourceRef shares an ID with a declared source but is not
#: field-equal to it. Checking the ID alone let a PUBLISHED grade be smuggled in
#: under a SYNTHETIC source's ID, which is an admission bypass.
REFUSAL_SOURCE_MISMATCH = "SOURCE_MISMATCH"
REFUSAL_UNKNOWN_GRADE = "UNKNOWN_EVIDENCE_GRADE"
REFUSAL_UNKNOWN_UNIT = "UNKNOWN_UNIT"
REFUSAL_UNIT_MISMATCH = "UNIT_MISMATCH"
REFUSAL_MISSING_UNCERTAINTY = "MISSING_UNCERTAINTY"
REFUSAL_POPULATION_MISMATCH = "POPULATION_MISMATCH"
REFUSAL_GRADE_USE_MISMATCH = "GRADE_USE_MISMATCH"
REFUSAL_MIRROR_MISMATCH = "MIRROR_MISMATCH"
REFUSAL_SCALE_OUTLIER = "SCALE_OUTLIER"
REFUSAL_HANDEDNESS_MISMATCH = "HANDEDNESS_MISMATCH"
REFUSAL_UNIVERSAL_POPULATION = "UNIVERSAL_POPULATION_CLAIM"
ALL_REFUSALS = (
    REFUSAL_MALFORMED, REFUSAL_UNKNOWN_JOINT, REFUSAL_MISSING_JOINT,
    REFUSAL_UNSOURCED, REFUSAL_UNKNOWN_SOURCE, REFUSAL_SOURCE_MISMATCH,
    REFUSAL_UNKNOWN_GRADE,
    REFUSAL_UNKNOWN_UNIT, REFUSAL_UNIT_MISMATCH, REFUSAL_MISSING_UNCERTAINTY,
    REFUSAL_POPULATION_MISMATCH, REFUSAL_GRADE_USE_MISMATCH,
    REFUSAL_MIRROR_MISMATCH, REFUSAL_SCALE_OUTLIER,
    REFUSAL_HANDEDNESS_MISMATCH, REFUSAL_UNIVERSAL_POPULATION,
)

#: The population scope that means "everyone". A constraint claiming it is
#: refused: no anatomical dataset describes every human.
UNIVERSAL_SCOPE = "universal"

HANDEDNESS_RIGHT = "right"
HANDEDNESS_LEFT = "left"
ALL_HANDEDNESS = (HANDEDNESS_RIGHT, HANDEDNESS_LEFT)


class ConstraintRefusal(ValueError):
    """A constraint or manifest was refused, with a machine-readable code."""

    def __init__(self, code: str, message: str, detail=None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


def _require_finite(value, what):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ConstraintRefusal(REFUSAL_MALFORMED,
                                "{} is not a number: {!r}".format(what, value))
    if not math.isfinite(number):
        raise ConstraintRefusal(REFUSAL_MALFORMED,
                                "{} is not finite: {!r}".format(what, value))
    return number


@dataclass(frozen=True)
class SourceRef:
    """Where a value came from, and what that entitles it to justify."""

    source_id: str
    grade: str
    population: str
    citation: Optional[str] = None

    def __post_init__(self):
        if not isinstance(self.source_id, str) or not self.source_id:
            raise ConstraintRefusal(REFUSAL_UNSOURCED,
                                    "a source needs a non-empty source_id")
        if self.grade not in ALL_EVIDENCE_GRADES:
            raise ConstraintRefusal(
                REFUSAL_UNKNOWN_GRADE,
                "unknown evidence grade {!r}".format(self.grade),
                detail={"source_id": self.source_id, "grade": self.grade})
        if not isinstance(self.population, str) or not self.population:
            raise ConstraintRefusal(
                REFUSAL_MALFORMED,
                "source {!r} declares no population scope".format(self.source_id))
        if self.population == UNIVERSAL_SCOPE:
            raise ConstraintRefusal(
                REFUSAL_UNIVERSAL_POPULATION,
                "source {!r} claims the universal population scope".format(
                    self.source_id),
                detail={"source_id": self.source_id})
        if self.grade == EVIDENCE_PUBLISHED and not self.citation:
            raise ConstraintRefusal(
                REFUSAL_UNSOURCED,
                "a PUBLISHED source must cite where it was published",
                detail={"source_id": self.source_id})

    @property
    def allowed_uses(self) -> frozenset:
        return ALLOWED_USE[self.grade]

    def permits(self, use: str) -> bool:
        return use in self.allowed_uses

    def as_dict(self) -> Dict[str, object]:
        return {"source_id": self.source_id, "grade": self.grade,
                "population": self.population, "citation": self.citation}


@dataclass(frozen=True)
class Constraint:
    """One typed anatomical bound.

    ``interval`` is the uncertainty interval and is REQUIRED: a nominal value
    with no interval is a point estimate pretending to be knowledge, so it is
    refused rather than stored with an implicit zero width.
    """

    joint_id: int
    kind: str
    unit: str
    nominal: float
    interval: Tuple[float, float]
    source: SourceRef

    def __post_init__(self):
        if self.kind not in ALL_KINDS:
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "unknown constraint kind {!r}".format(self.kind))
        if self.unit not in REQUIRED_UNIT.values():
            raise ConstraintRefusal(REFUSAL_UNKNOWN_UNIT,
                                    "unknown unit {!r}".format(self.unit))
        if self.unit != REQUIRED_UNIT[self.kind]:
            raise ConstraintRefusal(
                REFUSAL_UNIT_MISMATCH,
                "a {} constraint must be in {} but is in {}".format(
                    self.kind, REQUIRED_UNIT[self.kind], self.unit),
                detail={"joint_id": self.joint_id, "kind": self.kind,
                        "unit": self.unit, "required": REQUIRED_UNIT[self.kind]})
        nominal = _require_finite(self.nominal, "nominal")
        try:
            low, high = self.interval
        except (TypeError, ValueError):
            raise ConstraintRefusal(
                REFUSAL_MISSING_UNCERTAINTY,
                "constraint has no (low, high) uncertainty interval",
                detail={"joint_id": self.joint_id, "kind": self.kind})
        low = _require_finite(low, "interval low")
        high = _require_finite(high, "interval high")
        if low > high:
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "interval low {} exceeds high {}".format(low, high))
        if not low <= nominal <= high:
            raise ConstraintRefusal(
                REFUSAL_MALFORMED,
                "nominal {} lies outside its own interval [{}, {}]".format(
                    nominal, low, high))
        if not isinstance(self.source, SourceRef):
            raise ConstraintRefusal(REFUSAL_UNSOURCED,
                                    "constraint carries no SourceRef")

    @property
    def width(self) -> float:
        return self.interval[1] - self.interval[0]

    def contains(self, value: float) -> bool:
        return self.interval[0] <= value <= self.interval[1]

    def as_dict(self) -> Dict[str, object]:
        """Document form.

        ``source`` is the source ID, matching what :func:`load_manifest`
        expects, so ``load_manifest(manifest.as_dict())`` reconstructs the same
        manifest. Emitting the whole SourceRef here instead made the document
        form unloadable, which is how the round-trip test failed.
        """
        return {"joint_id": self.joint_id, "kind": self.kind, "unit": self.unit,
                "nominal": self.nominal, "interval": list(self.interval),
                "source": self.source.source_id}


@dataclass
class AnatomyConstraintManifest:
    """A versioned set of typed constraints plus the sources they cite."""

    manifest_id: str
    version: str
    sources: Dict[str, SourceRef] = field(default_factory=dict)
    constraints: List[Constraint] = field(default_factory=list)
    handedness: str = HANDEDNESS_RIGHT
    scale_interval: Tuple[float, float] = (0.5, 2.0)
    scale_source: Optional[SourceRef] = None
    layout_id: str = LAYOUT_ID
    layout_version: str = LAYOUT_VERSION

    def __post_init__(self):
        if self.handedness not in ALL_HANDEDNESS:
            raise ConstraintRefusal(
                REFUSAL_HANDEDNESS_MISMATCH,
                "handedness must be one of {}; got {!r}".format(
                    ALL_HANDEDNESS, self.handedness))
        if self.layout_id != LAYOUT_ID or self.layout_version != LAYOUT_VERSION:
            raise ConstraintRefusal(
                REFUSAL_MALFORMED,
                "manifest declares layout {} {} but coverage is defined by "
                "{} {}".format(self.layout_id, self.layout_version,
                               LAYOUT_ID, LAYOUT_VERSION))
        low, high = self.scale_interval
        low = _require_finite(low, "scale interval low")
        high = _require_finite(high, "scale interval high")
        if low <= 0.0 or low > high:
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "scale interval must satisfy 0 < low <= high")
        self.scale_interval = (low, high)

        # The scale source gets the same linkage rule as a joint source: it must
        # be declared, and it must be FIELD-EQUAL to what was declared. Without
        # this a manifest could carry a PUBLISHED scale source under a SYNTHETIC
        # declared ID and pass an admission scale check.
        if self.scale_source is not None:
            declared_scale = self.sources.get(self.scale_source.source_id)
            if declared_scale is None:
                raise ConstraintRefusal(
                    REFUSAL_UNKNOWN_SOURCE,
                    "scale_source {!r} is not a declared source".format(
                        self.scale_source.source_id),
                    detail={"source_id": self.scale_source.source_id,
                            "declared": sorted(self.sources)})
            if declared_scale != self.scale_source:
                raise ConstraintRefusal(
                    REFUSAL_SOURCE_MISMATCH,
                    "scale_source {!r} is not field-equal to the declared "
                    "source (declared grade {}, carried grade {})".format(
                        self.scale_source.source_id, declared_scale.grade,
                        self.scale_source.grade),
                    detail={"source_id": self.scale_source.source_id,
                            "declared_grade": declared_scale.grade,
                            "carried_grade": self.scale_source.grade})

    # -- queries -----------------------------------------------------------

    def for_joint(self, joint_id: int, kind: Optional[str] = None) -> List[Constraint]:
        return [c for c in self.constraints
                if c.joint_id == joint_id and (kind is None or c.kind == kind)]

    def kinds_for_joint(self, joint_id: int) -> set:
        return {c.kind for c in self.constraints if c.joint_id == joint_id}

    def covered_joints(self, required_kinds: Sequence[str] = ALL_KINDS) -> set:
        """Joints carrying every required kind."""
        required = set(required_kinds)
        return {joint_id for joint_id in JOINT_IDS
                if required <= self.kinds_for_joint(joint_id)}

    @property
    def coverage(self) -> float:
        """Fraction of the 26 H18 joints carrying every required kind.

        Computed against ``JOINT_IDS``, never against a caller-supplied length,
        so a manifest cannot widen its own denominator by adding joints.
        """
        return len(self.covered_joints()) / REAL_JOINT_COUNT

    def missing_joints(self) -> List[int]:
        covered = self.covered_joints()
        return [j for j in JOINT_IDS if j not in covered]

    def source_for(self, source_id: str) -> SourceRef:
        if source_id not in self.sources:
            raise ConstraintRefusal(
                REFUSAL_UNKNOWN_SOURCE,
                "constraint cites source {!r} which the manifest does not "
                "declare".format(source_id),
                detail={"source_id": source_id,
                        "declared": sorted(self.sources)})
        return self.sources[source_id]

    def require_use(self, use: str, constraints: Optional[Iterable[Constraint]] = None):
        """Refuse if any constraint's grade may not justify ``use``."""
        for constraint in (self.constraints if constraints is None else constraints):
            if not constraint.source.permits(use):
                raise ConstraintRefusal(
                    REFUSAL_GRADE_USE_MISMATCH,
                    "a {} source may not justify {}".format(
                        constraint.source.grade, use),
                    detail={"joint_id": constraint.joint_id,
                            "kind": constraint.kind,
                            "grade": constraint.source.grade, "use": use,
                            "allowed": sorted(constraint.source.allowed_uses)})

    def require_population(self, population: str,
                           constraints: Optional[Iterable[Constraint]] = None):
        """Refuse if any constraint's scope does not cover ``population``."""
        for constraint in (self.constraints if constraints is None else constraints):
            if constraint.source.population != population:
                raise ConstraintRefusal(
                    REFUSAL_POPULATION_MISMATCH,
                    "constraint is scoped to {!r} but {!r} was requested".format(
                        constraint.source.population, population),
                    detail={"joint_id": constraint.joint_id,
                            "kind": constraint.kind,
                            "declared_population": constraint.source.population,
                            "requested_population": population})

    # -- mirror ------------------------------------------------------------

    def mirrored(self) -> "AnatomyConstraintManifest":
        """The same hand described as the other hand.

        Bone lengths are invariant under mirroring; the x component of an axis
        negates, because a mirror reverses handedness. Getting this wrong is
        exactly the ``mirror mismatch`` fault family.
        """
        flipped = []
        for constraint in self.constraints:
            if constraint.kind == KIND_AXIS:
                nominal = -constraint.nominal
                low, high = -constraint.interval[1], -constraint.interval[0]
            else:
                nominal = constraint.nominal
                low, high = constraint.interval
            flipped.append(Constraint(
                joint_id=constraint.joint_id, kind=constraint.kind,
                unit=constraint.unit, nominal=nominal, interval=(low, high),
                source=constraint.source))
        return AnatomyConstraintManifest(
            manifest_id=self.manifest_id, version=self.version,
            sources=dict(self.sources), constraints=flipped,
            handedness=(HANDEDNESS_LEFT if self.handedness == HANDEDNESS_RIGHT
                        else HANDEDNESS_RIGHT),
            scale_interval=self.scale_interval, scale_source=self.scale_source,
            layout_id=self.layout_id, layout_version=self.layout_version)

    def as_dict(self) -> Dict[str, object]:
        """Document form.

        ``scale_source`` is emitted as an ID and restored by
        :func:`load_manifest`. Omitting it dropped the scale provenance entirely
        on a round-trip, which silently skipped the grade check for every scale
        normalisation after a save/load cycle.
        """
        return {
            "schema": SCHEMA_ID, "manifest_id": self.manifest_id,
            "version": self.version, "layout_id": self.layout_id,
            "layout_version": self.layout_version,
            "joint_count": REAL_JOINT_COUNT,
            "handedness": self.handedness,
            "scale_interval": list(self.scale_interval),
            "scale_source": (self.scale_source.source_id
                             if self.scale_source is not None else None),
            "sources": {k: v.as_dict() for k, v in sorted(self.sources.items())},
            "constraints": [c.as_dict() for c in self.constraints],
        }

    def require_scale_use(self, use: str):
        """Refuse if the scale source's grade may not justify ``use``."""
        if self.scale_source is None:
            raise ConstraintRefusal(
                REFUSAL_UNSOURCED,
                "the manifest declares no source for its scale interval")
        if not self.scale_source.permits(use):
            raise ConstraintRefusal(
                REFUSAL_GRADE_USE_MISMATCH,
                "a {} scale source may not justify {}".format(
                    self.scale_source.grade, use),
                detail={"grade": self.scale_source.grade, "use": use})


# ------------------------------------------------------------------ loading ---

def load_manifest(payload) -> AnatomyConstraintManifest:
    """Parse and fully validate a manifest payload.

    Accepts a JSON string, a mapping or a path to a JSON file. Everything is
    checked here rather than lazily, so a manifest that loads is a manifest
    whose every constraint is typed, sourced, scoped and bounded.
    """
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    if isinstance(payload, str):
        stripped = payload.strip()
        if stripped.startswith("{"):
            document = json.loads(stripped)
        else:
            with open(payload, "r", encoding="utf-8") as handle:
                document = json.load(handle)
    elif isinstance(payload, dict):
        document = payload
    else:
        raise ConstraintRefusal(REFUSAL_MALFORMED,
                                "manifest payload must be JSON text, a mapping "
                                "or a path; got {}".format(type(payload).__name__))

    for key in ("manifest_id", "version", "sources", "constraints"):
        if key not in document:
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "manifest is missing {!r}".format(key))

    sources: Dict[str, SourceRef] = {}
    for source_id, entry in document["sources"].items():
        if not isinstance(entry, dict):
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "source {!r} is not an object".format(source_id))
        sources[source_id] = SourceRef(
            source_id=source_id,
            grade=entry.get("grade"),
            population=entry.get("population"),
            citation=entry.get("citation"))

    constraints: List[Constraint] = []
    for entry in document["constraints"]:
        if not isinstance(entry, dict):
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "a constraint entry is not an object")
        joint_id = entry.get("joint_id")
        if not isinstance(joint_id, int) or isinstance(joint_id, bool):
            raise ConstraintRefusal(REFUSAL_UNKNOWN_JOINT,
                                    "joint_id must be an integer; got {!r}".format(joint_id))
        if not FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID:
            raise ConstraintRefusal(
                REFUSAL_UNKNOWN_JOINT,
                "joint_id {} is outside the frozen layout {}-{}".format(
                    joint_id, FIRST_JOINT_ID, LAST_JOINT_ID),
                detail={"joint_id": joint_id, "last_joint_id": LAST_JOINT_ID})
        source_id = entry.get("source")
        if not isinstance(source_id, str) or not source_id:
            raise ConstraintRefusal(
                REFUSAL_UNSOURCED,
                "constraint on joint {} carries no source".format(joint_id),
                detail={"joint_id": joint_id, "kind": entry.get("kind")})
        interval = entry.get("interval")
        if interval is None:
            raise ConstraintRefusal(
                REFUSAL_MISSING_UNCERTAINTY,
                "constraint on joint {} carries no uncertainty interval".format(joint_id),
                detail={"joint_id": joint_id, "kind": entry.get("kind")})
        constraints.append(Constraint(
            joint_id=joint_id, kind=entry.get("kind"), unit=entry.get("unit"),
            nominal=entry.get("nominal"), interval=tuple(interval),
            source=sources.get(source_id) or _missing_source(source_id)))

    scale_source_id = document.get("scale_source")
    scale_source = None
    if scale_source_id is not None:
        scale_source = sources.get(scale_source_id) or _missing_source(scale_source_id)

    return AnatomyConstraintManifest(
        manifest_id=document["manifest_id"], version=str(document["version"]),
        sources=sources, constraints=constraints,
        handedness=document.get("handedness", HANDEDNESS_RIGHT),
        scale_interval=tuple(document.get("scale_interval", (0.5, 2.0))),
        scale_source=scale_source,
        layout_id=document.get("layout_id", LAYOUT_ID),
        layout_version=document.get("layout_version", LAYOUT_VERSION))


def _missing_source(source_id):
    raise ConstraintRefusal(
        REFUSAL_UNKNOWN_SOURCE,
        "constraint cites source {!r} which the manifest does not declare".format(
            source_id),
        detail={"source_id": source_id})


# ------------------------------------------------------------------ scale ---

def normalize_scale(measured_span, population_span,
                    interval: Optional[Tuple[float, float]] = None,
                    source: Optional[SourceRef] = None,
                    use: str = USE_REGRESSION) -> float:
    """Scale factor of a measured span against a population span.

    ``scale = measured / population``, so 1.0 means the subject matches the
    population mean. The result is checked against the accepted interval; an
    outlier is refused rather than clamped, because a hand twice the population
    mean is far more likely to be a unit or axis error than a genuinely large
    hand.

    ``use`` is the use the CALLER intends, and the source's grade is checked
    against it. Hard-coding ``USE_REGRESSION`` here made every scale
    normalisation permission-equivalent, so a SYNTHETIC scale source satisfied
    an admission check.
    """
    measured = _require_finite(measured_span, "measured_span")
    population = _require_finite(population_span, "population_span")
    if population <= 0.0:
        raise ConstraintRefusal(REFUSAL_MALFORMED,
                                "population_span must be positive")
    if measured <= 0.0:
        raise ConstraintRefusal(REFUSAL_MALFORMED, "measured_span must be positive")
    if use not in ALL_USES:
        raise ConstraintRefusal(REFUSAL_MALFORMED, "unknown use {!r}".format(use))
    if source is not None and not source.permits(use):
        raise ConstraintRefusal(
            REFUSAL_GRADE_USE_MISMATCH,
            "a {} source may not justify {} (scale normalisation)".format(
                source.grade, use),
            detail={"grade": source.grade, "use": use,
                    "allowed": sorted(source.allowed_uses)})
    scale = measured / population
    if interval is not None:
        low = _require_finite(interval[0], "scale interval low")
        high = _require_finite(interval[1], "scale interval high")
        if not low <= scale <= high:
            raise ConstraintRefusal(
                REFUSAL_SCALE_OUTLIER,
                "scale {:.6f} lies outside the accepted interval [{}, {}]".format(
                    scale, low, high),
                detail={"scale": scale, "interval": [low, high],
                        "measured_span": measured, "population_span": population})
    return scale


# -------------------------------------------------------------- validator ---

@dataclass
class JointValidation:
    joint_id: int
    name: str
    ok: bool
    refusals: List[str] = field(default_factory=list)
    detail: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {"joint_id": self.joint_id, "name": self.name, "ok": self.ok,
                "refusals": sorted(set(self.refusals)),
                "detail": list(self.detail)}


class ConstraintValidator:
    """Full validator: provenance, unit, scope, uncertainty, mirror, scale."""

    name = "full"
    #: Capability flags, so an ablation can switch exactly one check off and the
    #: fault matrix can attribute a detection drop to that check.
    applies_mirror_check = True
    applies_scale_check = True

    def __init__(self, use: str = USE_REGRESSION,
                 population: Optional[str] = None) -> None:
        if use not in ALL_USES:
            raise ConstraintRefusal(REFUSAL_MALFORMED,
                                    "unknown use {!r}".format(use))
        self.use = use
        self.population = population

    def check_scale(self, manifest: AnatomyConstraintManifest,
                    measured_span, population_span) -> Tuple[bool, Optional[str]]:
        """Scale-outlier check. Returns ``(ok, refusal_code)``.

        The source is checked against **this validator's** use, so the same
        SYNTHETIC scale source passes a regression check and is refused for an
        admission.
        """
        if not self.applies_scale_check:
            return True, None
        try:
            normalize_scale(measured_span, population_span,
                            manifest.scale_interval, manifest.scale_source,
                            use=self.use)
        except ConstraintRefusal as refusal:
            return False, refusal.code
        return True, None

    def validate_joint(self, manifest: AnatomyConstraintManifest,
                       joint_id: int) -> JointValidation:
        """Validate one joint. Never raises for a bad joint; reports instead."""
        name = (JOINT_NAMES[joint_id]
                if FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID else "<invalid>")
        if not FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID:
            return JointValidation(joint_id, name, False,
                                   [REFUSAL_UNKNOWN_JOINT],
                                   ["joint id outside the frozen layout"])
        constraints = manifest.for_joint(joint_id)
        if not constraints:
            return JointValidation(joint_id, name, False,
                                   [REFUSAL_MISSING_JOINT],
                                   ["no constraints declared for this joint"])
        refusals: List[str] = []
        detail: List[str] = []
        present = {c.kind for c in constraints}
        for kind in ALL_KINDS:
            if kind not in present:
                refusals.append(REFUSAL_MISSING_JOINT)
                detail.append("missing {} constraint".format(kind))
        for constraint in constraints:
            # A constraint may carry a SourceRef that the MANIFEST does not
            # declare. That is exactly the "unsourced value" fault: it loads as
            # an object but nothing in the document vouches for it, so the
            # check has to happen at validation time too, not only in
            # load_manifest.
            declared = manifest.sources.get(constraint.source.source_id)
            if declared is None:
                refusals.append(REFUSAL_UNKNOWN_SOURCE)
                detail.append("{} {} cites undeclared source {!r}".format(
                    constraint.kind, constraint.unit,
                    constraint.source.source_id))
            elif declared != constraint.source:
                # Sharing an ID is not enough. A constraint carrying its own
                # PUBLISHED SourceRef under a SYNTHETIC source's ID passed the
                # ID-only check and reached an admission decision on a grade the
                # manifest never declared.
                refusals.append(REFUSAL_SOURCE_MISMATCH)
                detail.append(
                    "{} {} carries a SourceRef that is not field-equal to the "
                    "declared source {!r} (declared grade {}, carried grade "
                    "{})".format(constraint.kind, constraint.unit,
                                 constraint.source.source_id, declared.grade,
                                 constraint.source.grade))
            if not constraint.source.permits(self.use):
                refusals.append(REFUSAL_GRADE_USE_MISMATCH)
                detail.append("{} {} from a {} source may not justify {}".format(
                    constraint.kind, constraint.unit, constraint.source.grade,
                    self.use))
            if (self.population is not None
                    and constraint.source.population != self.population):
                refusals.append(REFUSAL_POPULATION_MISMATCH)
                detail.append("{} scoped to {} but {} requested".format(
                    constraint.kind, constraint.source.population,
                    self.population))
        return JointValidation(joint_id, name, not refusals, refusals, detail)

    def validate_all(self, manifest: AnatomyConstraintManifest) -> List[JointValidation]:
        """Validate every joint, including the mirror-consistency check.

        The mirror check belongs inside ``validate_all`` rather than beside it:
        an axis that does not negate under mirroring is a defect of the
        manifest, and a validator that only reports it when asked separately
        will be run without being asked.
        """
        results = [self.validate_joint(manifest, j) for j in JOINT_IDS]
        if self.applies_mirror_check:
            by_id = {r.joint_id: r for r in results}
            for message in self.check_axis_mirror(manifest):
                # messages read "joint N axis did not negate"
                try:
                    joint_id = int(message.split()[1])
                except (IndexError, ValueError):
                    continue
                record = by_id.get(joint_id)
                if record is not None:
                    record.refusals.append(REFUSAL_MIRROR_MISMATCH)
                    record.detail.append(message)
                    record.ok = False
        return results

    def check_mirror_involution(self, manifest: AnatomyConstraintManifest) -> bool:
        """Mirroring twice must return the original manifest.

        This is a structural sanity check, NOT a fault detector: because
        :meth:`mirrored` is defined by negation, it holds for every manifest
        including a broken one. It is kept only to catch a future change to
        ``mirrored`` that stops being an involution; the actual mirror fault is
        caught by :meth:`check_axis_mirror`.
        """
        return manifest.mirrored().mirrored().as_dict() == manifest.as_dict()

    def check_axis_mirror(self, manifest: AnatomyConstraintManifest) -> List[str]:
        """Every axis interval must be symmetric about zero.

        Mirroring an axis negates it, so a manifest can only describe the
        mirrored hand if each axis interval admits the negated value. An
        interval such as ``(0.1, 1.0)`` is strictly positive: the mirror of
        every value it allows falls outside it, so the manifest quietly
        describes one hand while appearing mirrorable.

        Comparing the manifest against its own mirror cannot detect this --
        negation is what ``mirrored`` does, so that comparison is true by
        construction. Symmetry is the property that actually has content.
        """
        problems = []
        for constraint in manifest.constraints:
            if constraint.kind != KIND_AXIS:
                continue
            low, high = constraint.interval
            if abs(low + high) > 1e-12:
                problems.append(
                    "joint {} axis interval [{}, {}] is not symmetric about "
                    "zero".format(constraint.joint_id, low, high))
        return problems


class AcceptAllValidator(ConstraintValidator):
    """Baseline A: accepts everything.

    This is the pipeline that has no refusal contract at all. It exists so the
    fault matrix can show what it waves through.
    """

    name = "accept_all"
    applies_mirror_check = False
    applies_scale_check = False

    def validate_joint(self, manifest, joint_id):
        name = (JOINT_NAMES[joint_id]
                if FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID else "<invalid>")
        return JointValidation(joint_id, name, True, [], [])


class BoundsOnlyValidator(ConstraintValidator):
    """Baseline B: checks numeric ranges, ignores provenance and typing.

    This is the state the task spec calls out as the *current* one: provisional
    bounds with no typed evidence level, uncertainty interval or refusal
    contract. It is the most dangerous baseline precisely because it looks
    diligent -- it catches a gross outlier while accepting a fully unsourced or
    wrongly scoped bound.
    """

    name = "bounds_only"
    applies_mirror_check = False
    applies_scale_check = False

    def validate_joint(self, manifest, joint_id):
        name = (JOINT_NAMES[joint_id]
                if FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID else "<invalid>")
        if not FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID:
            return JointValidation(joint_id, name, False,
                                   [REFUSAL_UNKNOWN_JOINT], [])
        constraints = manifest.for_joint(joint_id)
        if not constraints:
            return JointValidation(joint_id, name, True, [], [])
        refusals, detail = [], []
        for constraint in constraints:
            if constraint.nominal < constraint.interval[0] or \
                    constraint.nominal > constraint.interval[1]:
                refusals.append(REFUSAL_MALFORMED)
                detail.append("nominal outside its interval")
        return JointValidation(joint_id, name, not refusals, refusals, detail)


class CoverageOnlyValidator(ConstraintValidator):
    """Baseline C: checks that every joint is present, nothing about values."""

    name = "coverage_only"
    applies_mirror_check = False
    applies_scale_check = False

    def validate_joint(self, manifest, joint_id):
        name = (JOINT_NAMES[joint_id]
                if FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID else "<invalid>")
        if not FIRST_JOINT_ID <= joint_id <= LAST_JOINT_ID:
            return JointValidation(joint_id, name, False,
                                   [REFUSAL_UNKNOWN_JOINT], [])
        constraints = manifest.for_joint(joint_id)
        if not constraints:
            return JointValidation(joint_id, name, False,
                                   [REFUSAL_MISSING_JOINT], [])
        return JointValidation(joint_id, name, True, [], [])


BASELINES = (AcceptAllValidator, BoundsOnlyValidator, CoverageOnlyValidator)


# ------------------------------------------------------------------ corpus ---

#: A single source for the synthetic corpus. Declared as SYNTHETIC on purpose:
#: nothing in this module may be reported as a population bound.
SYNTHETIC_SOURCE_ID = "synth-anatomy-v1"
SYNTHETIC_POPULATION = "synthetic_adult_reference"


def synthetic_manifest(handedness: str = HANDEDNESS_RIGHT,
                       joint_count: int = REAL_JOINT_COUNT,
                       **overrides) -> AnatomyConstraintManifest:
    """A deterministic, explicitly SYNTHETIC reference manifest.

    Values are plausible in shape -- they are not measurements and must not be
    read as anatomy. Their job is to exercise the manifest type, the coverage
    metric and the fault matrix.
    """
    source = SourceRef(source_id=SYNTHETIC_SOURCE_ID, grade=EVIDENCE_SYNTHETIC,
                       population=SYNTHETIC_POPULATION)
    constraints: List[Constraint] = []
    for joint_id in JOINT_IDS[:joint_count]:
        # A deterministic, monotonically decreasing span, so a mutation is
        # easy to spot and every joint differs from its neighbours.
        base = 0.050 - 0.001 * (joint_id - FIRST_JOINT_ID)
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_BONE_LENGTH, unit=UNIT_METRE,
            nominal=base, interval=(base * 0.8, base * 1.2), source=source))
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_AXIS, unit=UNIT_DIMENSIONLESS,
            nominal=0.0, interval=(-1.0, 1.0), source=source))
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_ROM, unit=UNIT_RADIAN,
            nominal=0.0, interval=(-math.pi / 2.0, math.pi / 2.0), source=source))
    return AnatomyConstraintManifest(
        manifest_id=overrides.pop("manifest_id", "synth-anatomy-manifest"),
        version=overrides.pop("version", "1.0.0"),
        sources={SYNTHETIC_SOURCE_ID: source}, constraints=constraints,
        handedness=handedness, scale_interval=(0.5, 2.0), scale_source=source)


def published_manifest(citation: str = "synthetic placeholder citation",
                       population: str = "adult_general_reference",
                       grade: str = EVIDENCE_PUBLISHED,
                       joint_count: int = REAL_JOINT_COUNT,
                       **overrides) -> AnatomyConstraintManifest:
    """A manifest whose single source is PUBLISHED for a named population.

    ``citation`` is a placeholder: this module ships no anthropometric dataset.
    A real deployment must replace it, and the PUBLISHED grade enforces that a
    citation exists at all.
    """
    source = SourceRef(source_id="published-anatomy-v1", grade=grade,
                       population=population, citation=citation)
    constraints: List[Constraint] = []
    for joint_id in JOINT_IDS[:joint_count]:
        base = 0.045 - 0.001 * (joint_id - FIRST_JOINT_ID)
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_BONE_LENGTH, unit=UNIT_METRE,
            nominal=base, interval=(base * 0.85, base * 1.15), source=source))
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_AXIS, unit=UNIT_DIMENSIONLESS,
            nominal=0.0, interval=(-1.0, 1.0), source=source))
        constraints.append(Constraint(
            joint_id=joint_id, kind=KIND_ROM, unit=UNIT_RADIAN,
            nominal=0.0, interval=(-math.pi / 3.0, math.pi / 3.0), source=source))
    return AnatomyConstraintManifest(
        manifest_id=overrides.pop("manifest_id", "published-anatomy-manifest"),
        version=overrides.pop("version", "1.0.0"),
        sources={source.source_id: source}, constraints=constraints,
        handedness=overrides.pop("handedness", HANDEDNESS_RIGHT),
        scale_interval=(0.5, 2.0), scale_source=source)


# -------------------------------------------------------- fault injection ---

def mutate(manifest: AnatomyConstraintManifest, mutation: str,
           target_joint: int = 1) -> AnatomyConstraintManifest:
    """Apply one injected fault, returning a NEW manifest.

    The original is never modified, so a fault family can be applied to the
    same reference manifest repeatedly and the comparison stays fair.
    """
    source = SourceRef(source_id=SYNTHETIC_SOURCE_ID, grade=EVIDENCE_SYNTHETIC,
                       population=SYNTHETIC_POPULATION)
    sources = dict(manifest.sources)
    constraints = list(manifest.constraints)
    handedness = manifest.handedness
    scale_interval = manifest.scale_interval
    scale_source = manifest.scale_source

    if mutation == MUTATION_UNSOURCE:
        # Replace every constraint on one joint with an unsourced twin by
        # dropping its source from the manifest: load_manifest then refuses it.
        # scale_source is cleared too, so the manifest still CONSTRUCTS and the
        # fault is one the VALIDATOR has to catch. Leaving it pointing at the
        # removed source would make the constructor refuse first, which is
        # stronger but would delete the evidence that the validator checks
        # provenance at all.
        constraints = [c for c in constraints if c.joint_id != target_joint]
        for kind in ALL_KINDS:
            constraints.append(Constraint(
                joint_id=target_joint, kind=kind, unit=REQUIRED_UNIT[kind],
                nominal=0.0, interval=(-1.0, 1.0), source=source))
        sources = {k: v for k, v in sources.items() if k != SYNTHETIC_SOURCE_ID}
        scale_source = None
    elif mutation == MUTATION_POPULATION:
        # The classic error: an adult-mean bound treated as universal.
        sources = dict(sources)
        sources[SYNTHETIC_SOURCE_ID] = SourceRef(
            source_id=SYNTHETIC_SOURCE_ID, grade=EVIDENCE_SYNTHETIC,
            population=SYNTHETIC_POPULATION)
        constraints = [c for c in constraints
                       if c.joint_id != target_joint or c.kind != KIND_BONE_LENGTH]
        constraints.append(Constraint(
            joint_id=target_joint, kind=KIND_BONE_LENGTH, unit=UNIT_METRE,
            nominal=0.05, interval=(0.04, 0.06),
            source=SourceRef(source_id="adult-mean-v1", grade=EVIDENCE_PUBLISHED,
                             population="adult_general_reference",
                             citation="placeholder adult-mean citation")))
        sources["adult-mean-v1"] = SourceRef(
            source_id="adult-mean-v1", grade=EVIDENCE_PUBLISHED,
            population="adult_general_reference",
            citation="placeholder adult-mean citation")
    elif mutation == MUTATION_MIRROR:
        # An axis whose accepted interval is strictly positive, so no mirrored
        # value can ever fall inside it. The nominal stays inside its own
        # interval, so this manifest is internally consistent and only the
        # mirror invariant rejects it.
        constraints = [
            (Constraint(joint_id=c.joint_id, kind=c.kind, unit=c.unit,
                        nominal=0.5, interval=(0.1, 1.0), source=c.source)
             if c.joint_id == target_joint and c.kind == KIND_AXIS else c)
            for c in constraints]
    elif mutation == MUTATION_SCALE:
        scale_interval = (0.5, 2.0)
        # The measured span is injected by the caller through scale_case().
    elif mutation == MUTATION_MISSING_JOINT:
        constraints = [c for c in constraints if c.joint_id != target_joint]
    elif mutation == MUTATION_UNIT:
        constraints = [
            (Constraint(joint_id=c.joint_id, kind=KIND_AXIS, unit=UNIT_METRE,
                        nominal=c.nominal, interval=c.interval, source=c.source)
             if c.joint_id == target_joint and c.kind == KIND_AXIS else c)
            for c in constraints]
    else:
        raise ConstraintRefusal(REFUSAL_MALFORMED,
                                "unknown mutation {!r}".format(mutation))

    return AnatomyConstraintManifest(
        manifest_id=manifest.manifest_id, version=manifest.version,
        sources=sources, constraints=constraints, handedness=handedness,
        scale_interval=scale_interval, scale_source=scale_source,
        layout_id=manifest.layout_id, layout_version=manifest.layout_version)


def scale_case(manifest, measured_span, population_span, source=None):
    """Run ``normalize_scale`` and report the outcome without raising."""
    try:
        value = normalize_scale(measured_span, population_span,
                                manifest.scale_interval, source)
    except ConstraintRefusal as refusal:
        return {"ok": False, "refusal": refusal.code, "scale": None}
    return {"ok": True, "refusal": None, "scale": value}
