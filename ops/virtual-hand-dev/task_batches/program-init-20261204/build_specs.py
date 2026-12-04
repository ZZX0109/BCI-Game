#!/usr/bin/env python3
"""Build six conservative TODO specifications for the new S/B/C directions."""
from __future__ import annotations

import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
COMMON = {
    "spec_version": 1,
    "initial_state": "TODO",
    "planning_status": "SOURCE_AND_WORKTREE_FREEZE_REQUIRED",
    "workdir": "PLANNED: isolated worktree to be provisioned after cycle authorization and code ownership review",
    "git_baseline": "PLANNED: freeze an actual Git SHA before moving to READY; no worktree or model run is asserted",
    "data_contract": {
        "coordinates": ["Declare source and target coordinate frames before consuming spatial data."],
        "units": ["Record sample time in seconds and all spatial units explicitly; reject unknown units."],
        "provenance": ["Separate synthetic, replayed, estimated and device-measured records."],
        "permissions": ["No real-device control, personal data ingestion or human experiment in this planning task."],
    },
    "rollback": ["Revert only the eventual isolated task commit; leave H01-H18 and shared public contracts intact."],
    "forbidden_scope": ["No model execution in the expired 72-hour cycle; no real-device or human claim; no public contract edits without Codex review."],
}


def make(identifier, module, owner, phase, problem, current, deps, proposed_files,
         classes, functions, method, inputs, outputs, steps, edges, unit, integration,
         visual, metrics, artifacts, downstream):
    return {
        **COMMON,
        "id": identifier, "h_module": module, "phase": phase, "owner": owner,
        "priority": "P0", "problem": problem, "current_code": current,
        "dependencies": deps or ["NONE: no registered upstream task; source and worktree freeze still required"],
        "targets": {"files": proposed_files, "classes": classes, "functions": functions},
        "change_plan": {
            "add": [f"Proposed isolated implementation for {module}; paths are not yet owned or created."],
            "modify": ["None until source and ownership are frozen."],
            "preserve": ["All accepted H01-H18 code, evidence and task history."],
        },
        "algorithm": {"method": method, "rationale": "Provide a reproducible, source-labelled foundation without claiming device validation."},
        "io": {"inputs": inputs, "outputs": outputs},
        "steps": steps, "edge_cases": edges,
        "experiments": ["Run deterministic synthetic/replay fixtures; label each input provenance and save raw outputs."],
        "tests": {"unit": unit, "integration": integration, "visual": visual},
        "metrics": metrics,
        "reproduce_commands": [f"PLANNED after source freeze: python -m unittest discover -s tests/program/{module.lower()} -v"],
        "artifacts": artifacts, "deliverables": artifacts,
        "acceptance": metrics + ["Codex independently reviews exact commit, commands, exit codes, provenance and limitations before ACCEPTED."],
        "downstream_dependencies": downstream or ["None registered yet; link dependents when their specs are frozen."],
    }


SPECS = [
    make("CODEX-S01-001", "S01", "codex", "S-M1-SIGNAL-LAB-SOURCE-ADAPTER",
         "A shared Signal Lab cannot yet replay EEG, EMG, eye and IMU records under one proven source schema.",
         "The existing virtual-hand research contains specialised inputs; a cross-program signal source inventory and versioned adapter are not yet verified.",
         [], ["PROPOSED research/signal_lab/source.py", "PROPOSED tests/program/s01/test_source.py"],
         ["SignalRecord", "SignalReplaySource"], ["read_record", "validate_source"],
         "Define a timestamped channel record and deterministic file replay adapter; verify licensing and field semantics before adapter implementation.",
         ["Public dataset or synthetic labelled file with channel metadata, rate and timestamps"],
         ["Typed records with source, channel, units, device/replay flag and validity"],
         ["Inventory existing source code and candidate files; freeze schema; implement one deterministic replay adapter; reject malformed records; preserve raw hashes."],
         ["Missing timestamps, nonfinite samples, sample-rate changes, channel name collisions and absent licence"],
         ["Schema and replay determinism tests, including malformed record rejection"],
         ["One sample file replayed twice with identical records; no device integration asserted"],
         ["Inspect source-labelled waveform and missing-channel indication only if a viewer is added"],
         ["100% records retain source and time; replay hashes match; malformed input refused"],
         ["Proposed source adapter, schema, fixture hashes, licence inventory and test log"],
         ["CODEX-S06-001"]),
    make("CODEX-S06-001", "S06", "codex", "S-M2-CROSS-PROGRAM-CONTROL-CONTRACT",
         "A/B/C lack one frozen intent-to-command envelope with independent user, prediction, assistance and final authority fields.",
         "H14/H15 and virtual-hand control contracts exist; compatibility and ownership must be audited before any new public type is written.",
         ["CODEX-S01-001"], ["PROPOSED ops/virtual-hand-dev/boards/S06_CONTROL_CONTRACT.md", "PROPOSED tests/program/s06/test_envelope.py"],
         ["ControlEnvelope schema"], ["validate_command", "map_target"],
         "Audit existing contracts, then version a transport-neutral envelope with explicit target class and source/authority separation; add one replayable mapping fixture.",
         ["Versioned source record, model prediction, optional user and assistance commands"],
         ["Authorized target-specific command or explicit refusal plus reason and provenance"],
         ["Audit current A contract; freeze source and action vocabulary; define refusal rules; test virtual-hand and wheelchair mapping on recorded examples."],
         ["Unknown target, stale epoch, lost source, authority outside [0,1], nonfinite command and incompatible units"],
         ["Schema validation and refusal tests"], ["Replay two target mappings without duplicate decoder implementation"],
         ["No UI claim; inspect a human-readable command trace"],
         ["All rejected inputs carry reason; no assistance command is labelled measured user intent; source-to-output trace complete"],
         ["Versioned contract, dependency map, mapping fixtures and test log"], ["GLM-B02-001"]),
    make("GLM-B01-001", "B01", "glm", "B-M1-VIRTUAL-WHEELCHAIR-MODEL",
         "There is no verified reusable virtual wheelchair body, kinematics and collision baseline in the current task registry.",
         "No B-owned source path is frozen; first audit repository assets and licences before creating a wheel model.",
         [], ["PROPOSED Unity/AssistiveDevices/Assets/Wheelchair/Scripts/WheelchairKinematics.cs", "PROPOSED Unity/AssistiveDevices/Assets/Wheelchair/Scenes/WheelchairLab.unity"],
         ["WheelchairKinematics"], ["Step", "Stop"],
         "Implement bounded planar differential-drive motion and collision-aware stopping using a licensed or primitive virtual model.",
         ["Manual velocity and turn-rate command with fixed-step timestamp"],
         ["Pose, speed, collision and emergency-stop state"],
         ["Audit assets and worktree ownership; freeze coordinates and limits; build model; add narrow path scene and reproducible traces."],
         ["Stop at obstacle, zero command, long delta time, invalid velocity and model reset"],
         ["Deterministic kinematic step and bound tests"], ["Straight, turning, narrow doorway and collision-stop traces"],
         ["Visual check wheels/body/collider alignment in the test scene"],
         ["No commanded speed exceeds configured bounds; collision stop produces zero commanded velocity; repeat trace matches"],
         ["Wheelchair prototype, scene, source licence, traces and test report"], ["GLM-B02-001"]),
    make("GLM-B02-001", "B02", "glm", "B-M1-MANUAL-WHEELCHAIR-CONTROL",
         "A wheelchair model needs an authorized manual forward/back/turn/stop control path before brain control or shared navigation.",
         "Depends on B01 kinematics; no B controller or scene binding is presently verified.",
         ["GLM-B01-001"], ["PROPOSED Unity/AssistiveDevices/Assets/Wheelchair/Scripts/ManualWheelchairInput.cs"],
         ["ManualWheelchairInput"], ["ApplyCommand", "EmergencyStop"],
         "Use a single bounded manual command adapter feeding B01; reserve a future S06 envelope adapter without copying decoder logic.",
         ["Authorized manual axis input and explicit stop event"], ["B01 speed/turn command, source=MANUAL and refusal reason"],
         ["Freeze B01 API; build manual adapter; expose stop and source; record command-to-pose trace; verify no second actuator writer."],
         ["Simultaneous opposite controls, stale input, focus loss and stop during turn"],
         ["Axis mapping, bounds, stale-source and stop tests"], ["Model moves and stops from the one adapter"],
         ["Human-readable source and stop state in the lab scene"],
         ["Manual source retained in every command; stale or lost control stops within one simulation step"],
         ["Manual adapter, command trace and test report"], ["Future B03 brain-control adapter after S06 freeze"]),
    make("CODEX-C01-001", "C01", "codex", "C-M1-GAZE-REPLAY-SCHEMA",
         "No common provenance-preserving gaze replay schema is registered for screen and 3D gaze streams.",
         "C has no frozen existing implementation or fixed developer assignment; this task establishes a source audit and reference fixture only.",
         [], ["PROPOSED research/gaze_lab/gaze_record.py", "PROPOSED tests/program/c01/test_gaze_record.py"],
         ["GazeRecord", "GazeReplaySource"], ["read_gaze", "validate_gaze"],
         "Define gaze origin/direction or screen point, calibration ID, timestamp, confidence and missing-data markers; replay licensed/synthetic records.",
         ["Source-labelled gaze samples, camera/screen calibration metadata and licence"],
         ["Validated replay records or explicit invalid/missing sample"],
         ["Audit candidate public gaze data and licence; freeze coordinate frames; implement reference replay; hash fixtures and reject mixed units."],
         ["Blink, lost sample, confidence zero, invalid direction, unsorted timestamps and absent calibration"],
         ["Schema, coordinate and malformed-input tests"], ["Replay same input twice with identical valid/invalid events"],
         ["Plot only synthetic/replay gaze points, clearly labelled"],
         ["Every sample has source, time, coordinate frame and calibration ID; invalid samples never become target selection"],
         ["Gaze schema, fixture, licence table and test log"], ["CODEX-C02-001"]),
    make("CODEX-C02-001", "C02", "codex", "C-M1-GAZE-CALIBRATION-REFERENCE",
         "A gaze stream cannot drive target choice until screen and scene calibration are explicit and validity checked.",
         "Depends on C01 source semantics; no device calibration is claimed or currently verified.",
         ["CODEX-C01-001"], ["PROPOSED research/gaze_lab/calibration.py", "PROPOSED tests/program/c02/test_calibration.py"],
         ["GazeCalibration"], ["fit_screen_map", "project_ray"],
         "Fit a deterministic reference screen mapping from labelled points; keep 3D ray mapping separate and reject extrapolation or poor fit.",
         ["C01 gaze records and calibration target correspondences"],
         ["Versioned mapping, residuals and explicit valid/invalid gaze projection"],
         ["Freeze C01 units; implement reference fit; calculate held-out residuals; record confidence and fail-closed thresholds."],
         ["Collinear targets, changed display geometry, wrong eye, drift, insufficient points and zero direction"],
         ["Synthetic known-transform recovery and degenerate-input rejection"],
         ["Held-out point projection with recorded residual; no real device claim"],
         ["Optional calibration plot with labelled residual and source"],
         ["Held-out synthetic residual <= 1 pixel for noise-free fixture; degenerate fit refused; no uncalibrated selection"],
         ["Reference calibration, fixture, residual table and test log"], ["Future C04 gaze-ray target task"]),
]


def main() -> None:
    for spec in SPECS:
        path = HERE / f"{spec['id']}.json"
        path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
