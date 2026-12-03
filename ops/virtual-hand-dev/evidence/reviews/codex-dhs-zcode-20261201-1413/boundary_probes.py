"""Synthetic adversarial checks against the audited sources."""
import math
import sys

target = sys.argv[1]
if target == "h14":
    from research.virtual_hand import bci_emg_decoder as b
    dataset = b.build_dataset(participants=6, sessions=3, trials=3)
    groups = [r["group"] for r in dataset["samples"]]
    group_to_participant = {r["group"]: r["participant"] for r in dataset["samples"]}
    for fold in b.grouped_folds(groups, 3):
        held = {group_to_participant[g] for g in fold["test_groups"]}
        train = {group_to_participant[g] for g in fold["train_groups"]}
        print("fold", fold["fold"], "participants shared", sorted(held & train))
    class Model:
        def predict(self, rows):
            return {"labels": ["a"] * 3, "classes": ["a", "c"],
                    "probabilities": [[0.9, 0.1]] * 3, "abstained": [False] * 3}
    result = b.evaluate(Model(), [[0.0]] * 3, ["a", "a", "0"])
    print("ECE with held-only label sorted before fitted classes:",
          result["calibration"]["ece"], "manual expected", abs(0.9 - 2/3))
elif target == "h12":
    from research.virtual_hand import virtual_key_geometry_oracle as k
    oracle = k.VirtualKeyGeometryOracle()
    rows = ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")
    checks = 0
    for r, row in enumerate(rows):
        for c, key in enumerate(row):
            u, v = 19000*c + (0,4750,14250)[r], 19000*r
            for x, y, z, want in ((u,v,0,key), (u+8500,v+8500,-6000,key), (u+8500,v+8500,6000,key),
                 (u+8500,v+8500,-6001,None), (u+8500,v+8500,6001,None),
                 (u+17000,v+8500,0,None), (u+8500,v+17000,0,None)):
                assert oracle.expected_candidate(x,y,z)["key_id"] == want
                checks += 1
    print(checks, "independent signed/half-open boundary checks")
    print("missing normal classified as", oracle.expected_candidate(8500,8500)["key_id"])
    probe = math.nextafter(0.0000005, 0.0)
    print("positive value below half micron", repr(probe), "scaled", probe * 1_000_000,
          "rounded to", k.to_micrometres(probe))
elif target == "h15":
    from research.virtual_hand import shared_control_simulator as s
    sim = s.SharedControlSimulator(combine=s.COMBINE_ADDITIVE)
    policy = s.AdaptiveAuthorityPolicy()
    row = {"t_s": 0, "user_command": [0.2]*20, "assist_command": [0.2]*20,
           "target_command": [0.5]*20, "confidence": 0.0, "risk": 1.0,
           "tracking_valid": True, "contact_eligible": True, "intent_matches": True}
    for flag in s.SAFETY_FLAGS:
        for value in ("false", None, False, 1):
            assert sim.arbitrate([dict(row, **{flag:value})], policy)["steps"][0]["authority"] == 0.0
        copy = row.copy()
        del copy[flag]
        assert sim.arbitrate([copy], policy)["steps"][0]["authority"] == 0.0
    print("15 independent invalid/false/missing flag checks through the simulator all grant zero")
    print("direct policy for string false:", policy.authority(dict(row, tracking_valid="false")))
    print("reference fixed policy for string false:", sim.arbitrate([dict(row, tracking_valid="false")], s.FixedAuthorityPolicy())["steps"][0]["authority"])
elif target == "h09":
    from research.virtual_hand import planar_contact_margin as p
    document = {"basis":{"origin_m":[1.0,2.0,3.0],"u":[1,0,0],"v":[0,1,0]},
                "points":[{"id":"a","valid":True,"position_m":[1,2,3]},
                          {"id":"b","valid":True,"position_m":[1.04,2,3]},
                          {"id":"c","valid":True,"position_m":[1,2.03,3]}]}
    for goal in ([1.005,2.005,3], [1.05,2.05,3], [1.005,2.005,3.01]):
        document["target_m"] = goal
        result = p.evaluate_support(document)
        print("target", goal, result["status"], result["margin_m"], result["refusal_code"])
    document["target_m"] = [1.005,2.005,3]
    document["points"][2]["valid"] = False
    result = p.evaluate_support(document)
    print("too few usable points:", result["usable_point_count"], result["status"], result["refusal_code"])
elif target == "h09track":
    from research.virtual_hand import grasp_metrics as m
    def frame(t, x):
        return {"t_s": t, "position_m": [x, 0.0, 0.0]}
    doc = {"hands": ["left"], "objects": {"cube": {"radius_m": 0.02}},
           "events": [{"t_s": t, "hand": "left", "object": "cube", "kind": k}
                      for t, k in [(0.0, m.co.EVENT_DOWN), (1.0, m.co.EVENT_UP)]],
           "object_tracks": {"cube": [frame(0.0, 0.0), frame(1.0, 0.20)]},
           "grip_points": {"left": [frame(1.0, 0.22)]}}
    evaluator = m.GraspEvaluator()
    interval = evaluator.pair_events(doc)["intervals"][0]
    metrics = evaluator._evaluate_interval(evaluator._parse(doc), interval)
    print({key: metrics[key] for key in ("sample_pairs", "final_offset_m", "dropped",
                                          "degraded", "unmatched_object_frames")})
elif target == "h10":
    from research.virtual_hand import palm_relative_motion as m
    z, q = [0.0] * 3, [0, 0, 0, 1]
    s = m._sample(0, 0.0, z, q, z, q)
    doc = m._trial("mixed", [s])
    s["declared_relative_position_m"] = ["bad", 0, 0]
    s["declared_relative_rotation_xyzw"] = q
    result = m.compare_declared_result(doc)
    print("mixed valid/malformed readback", result["declared_field_errors"], result["agrees"], result["gates"])
