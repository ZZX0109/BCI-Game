"""Independent probes for the exact DHS worktrees listed in review.md."""
import math
import sys

kind = sys.argv[1]
if kind == "H01":
    from research.virtual_hand import bind_pose_inventory_audit as m
    z90 = [0, 0, 2**-0.5, 2**-0.5]
    inverse_z180 = [-1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    parent = m._bone("root", None, m._rot_z_90(), rotation=z90)
    child = m._bone("root/child", "root", inverse_z180, rotation=z90)
    result = m.audit_inventory(m._inventory({"left": [parent, child]}))
    print("valid Unity child (parent +90°, local +90°, mesh identity):")
    print(result["fault_codes_present"], [(r["path"], r["rotation_angle_error_rad"]) for r in result["bones"]])
elif kind == "H02":
    from research.virtual_hand import independence_metrics as m
    frame = {"t_s": 0.0, "intended": ["L"], "command": {"L": 1.0}}
    doc = {"channels": ["L", "R"], "hand_of": {"L": "left", "R": "right"}, "frames": [frame]}
    baseline = m.coupling_matrix(doc)
    frame["command"]["R"] = 0.0
    explicit = m.coupling_matrix(doc)
    print("absent R readback indistinguishable from observed zero:", baseline == explicit)
elif kind == "H06":
    from research.virtual_hand import arm_coordination as m
    target = [0.0, 0.0, 0.0]
    classified = m.classify_reachability(target)
    solved = m.solve_chain(target)
    print("zero target, minimum possible radius, classification:",
          classified["min_reach_m"], classified["classification"])
    print("solution posture residual:", solved["wrist_error_m"], "converged:", solved["converged"])
elif kind == "H09metrics":
    from research.virtual_hand import grasp_metrics as m
    frame = lambda t, x: {"t_s": t, "position_m": [x, 0.0, 0.0]}
    doc = {"hands": ["left"], "objects": {"cube": {"radius_m": 0.02}},
           "events": [{"t_s": t, "hand": "left", "object": "cube", "kind": k}
                      for t, k in [(0.0, m.co.EVENT_DOWN), (1.0, m.co.EVENT_UP)]],
           "object_tracks": {"cube": [frame(0.0, 0.0), frame(1.0, 0.20)]},
           "grip_points": {"left": [frame(1.0, 0.22)]}}
    result = m.GraspEvaluator()
    interval = result.pair_events(doc)["intervals"][0]
    metrics = result._evaluate_interval(result._parse(doc), interval)
    print("same-time centre/grip distance=0.020m; reported:", {key: metrics[key] for key in
          ("sample_pairs", "final_offset_m", "dropped")})
elif kind == "H09margin":
    from research.virtual_hand import planar_contact_margin as m
    doc = m._document([m._point("a", 0.0, 0.0, 0.0), m._point("b", 0.04, 0.0, 0.0),
                       m._point("c", 0.0, 0.03, 0.0)], "same")
    for target in ([0.005, 0.005, 0.0], [0.05, 0.05, 0.0]):
        doc["target_m"] = target
        out = m.evaluate_support(doc)
        print("target:", target, "status:", out["status"], "margin:", out["margin_m"])
    doc["points"][2]["valid"] = False
    print("with only two valid points:", m.evaluate_support(doc)["status"])
elif kind == "H10":
    from research.virtual_hand import palm_relative_motion as m
    zero, unit = [0, 0, 0], [0, 0, 0, 1]
    sample = m._sample(0, 0.0, zero, unit, zero, unit)
    doc = m._trial("comparison", [sample])
    sample["declared_relative_position_m"] = [0.00009] * 3
    comparison = m.compare_declared_result(doc, position_tolerance_m=0.0001, angle_tolerance_rad=0.001)
    print("Unity position error vector norm:", math.dist(zero, sample["declared_relative_position_m"]),
          "reported:", comparison["max_position_delta_m"], comparison["finding"])
    sample["declared_relative_position_m"] = ["bad", 0, 0]
    try:
        m.evaluate_trial(doc)
        print("malformed readback did not affect independent evaluation")
    except m.PalmMotionRefusal as error:
        print("malformed readback blocked independent evaluation:", error.code)
elif kind == "H15":
    from research.virtual_hand import shared_control_simulator as m
    doc = {"t_s": 0, "user_command": [0.0]*20, "assist_command": [1.0]*20,
           "target_command": [1.0]*20, "confidence": 0, "risk": 1, "tracking_valid": "false",
           "contact_eligible": True, "intent_matches": True}
    result = m.SharedControlSimulator().arbitrate([doc], m.AdaptiveAuthorityPolicy())
    print("tracking_valid='false' -> authority:", result["steps"][0]["authority"])
    del doc["tracking_valid"]
    result = m.SharedControlSimulator().arbitrate([doc], m.AdaptiveAuthorityPolicy())
    print("tracking_valid missing -> authority:", result["steps"][0]["authority"])
elif kind == "H12":
    from research.virtual_hand import virtual_key_geometry_oracle as m
    axis = m.default_layout()
    print("first four key IDs:", [k["key_id"] for k in axis["keys"][:4]])
    try:
        print(m.VirtualKeyGeometryOracle().expected_candidate(1000, 1000, 6001))
    except TypeError as error:
        print("normal coordinate unavailable:", error)
