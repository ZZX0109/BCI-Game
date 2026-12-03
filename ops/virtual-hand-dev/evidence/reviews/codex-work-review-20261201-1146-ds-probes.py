"""Run from the DS-H01-151 worktree with its path set on PYTHONPATH."""
from research.virtual_hand import bind_pose_inventory_audit as candidate

identity = candidate._identity()
reflection = identity.copy()
reflection[0] = -1
rows = [
    candidate._bone("root", None, identity),
    candidate._bone("root", None, reflection),
]
inventory = candidate._inventory({"left": rows})
forward = candidate.audit_inventory(inventory)
inventory["hands"][0]["bones"].reverse()
reverse = candidate.audit_inventory(inventory)
print("distinct duplicate rows produce equal digest:",
      forward["audit_digest"] == reverse["audit_digest"])
print("digests:", forward["audit_digest"], reverse["audit_digest"])

malformed = identity.copy()
malformed[0] = "invalid"
inventory = candidate._inventory(
    {"left": [candidate._bone("root", None, identity),
              candidate._bone("child", "root", malformed)]},
    axis_pairs=[{"side": "left", "a_path": "root", "b_path": "child", "axis": 0}],
)
try:
    print("malformed paired basis:", candidate.audit_inventory(inventory)["fault_codes_present"])
except (TypeError, ValueError) as error:
    print("malformed paired basis raised:", type(error).__name__, str(error))

inverse_bind = [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
quaternion = [0, 0, 2 ** -0.5, 2 ** -0.5]
inventory = candidate._inventory(
    {"left": [candidate._bone("root", None, inverse_bind, rotation=quaternion)]},
)
result = candidate.audit_inventory(inventory)
print("valid inverse bind fault codes:", result["fault_codes_present"])
print("valid inverse bind reported angle:", result["bones"][0]["rotation_angle_error_rad"])
