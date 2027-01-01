"""larger.py TREE: main with FlatArm and FlatClone as large as on the branch, its three new slots set at every build and read by nobody."""
import pathlib, sys
root = pathlib.Path(sys.argv[1]) / "src/lexic/parsing/pda/compiler/program"
def put(name, *pairs):
    s = (root / name).read_text()
    for a, b, n in pairs:
        assert s.count(a) == n, (name, a, s.count(a)); s = s.replace(a, b)
    (root / name).write_text(s)
put("flatten.py", ('"gate_kinds", "gate_data")', '"gate_kinds", "gate_data", "deferred")', 1), ('        "sub_root",\n        "entry",\n', '        "sub_root",\n        "park_root",\n        "marks_start",\n        "entry",\n', 1))
put("lower.py", ("    arm = FlatArm.__new__(FlatArm)\n", "    arm = FlatArm.__new__(FlatArm)\n    arm.deferred = None\n", 1), ("    clone.sub_root = False\n", "    clone.sub_root = False; clone.park_root = clone.marks_start = False\n", 2), ("    sub.sub_root = False\n", "    sub.sub_root = False; sub.park_root = sub.marks_start = False\n", 1))
put("specialize/passes.py", ("    arm = FlatArm.__new__(FlatArm)\n", "    arm = FlatArm.__new__(FlatArm)\n    arm.deferred = None\n", 1))
