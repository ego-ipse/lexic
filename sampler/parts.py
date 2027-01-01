"""parts.py TREE PART...: take back, in an exported tree, one of the things commit ac5ca352 brought in where the vyx document runs. To measure, not a patch: programs whose sub-runs nest no longer work in such a tree.

handlers: every `except Suspended` in decisions.py. same: same_value compares by recursion again. scope: RunScope without bound, catching and nested, and nobody saving or setting them on the plain kernel. floors: Floors no base class of its own, its members put into Sides.
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1]) / "src/lexic/parsing"; K = "pda/runtime/kernel/"
def put(name, *pairs):
    p = root / name; s = p.read_text()
    for a, b in pairs:
        assert s.count(a) == 1, (name, a, s.count(a)); s = s.replace(a, b)
    p.write_text(s)
def cut(name, start, end, new):
    p = root / name; s = p.read_text(); assert s.count(start) == 1, start
    i = s.index(start); j = s.index(end, i); p.write_text(s[:i] + new + s[j:])
def handlers():
    put(K + "decisions.py",
        ("        except Suspended:  # the drive settles it, as below\n            Suspended.called_by(frame, None)\n            raise\n", ""),
        ("            except Suspended:  # the drive settles it, and goes on from here\n                Suspended.called_by(None, (clone, out, idx, None, None))\n                raise\n", ""),
        ("        try:\n            self._settle_arm(got, self._attempt_audit(clone, ran, got, None), out)\n        except Suspended:  # an audited entry's: the kept arm splices into `out`\n            Suspended.splicing_into(out)\n            raise\n", "        self._settle_arm(got, self._attempt_audit(clone, ran, got, None), out)\n"),
        ("                try:\n                    got = self._attempt_run(sub, pos, -1)\n                except Suspended:\n                    Suspended.called_by(None, (clone, None, idx, won, rivals))\n                    raise\n", "                got = self._attempt_run(sub, pos, -1)\n"),
        ("                except Suspended:  # the record stays until the drive settles it\n                    Suspended.called_by(None, (clone, None, idx, won, rivals))\n                    raise\n                except BaseException:  # a split's or a failure's: it goes\n                    self._caches.audits.pop()\n                    raise\n                self._caches.audits.pop()\n", "                finally:\n                    self._caches.audits.pop()\n"))
    cut(K + "decisions.py", "        except Suspended as up:  # last: a miss never tests for it\n", "        finally:\n", "")
def same():
    cut("earley/kernel/forest/support/ambiguity.py", "def same_value(", "\n\n\n_NESTED", '''def same_value(one: object, other: object) -> bool:
    """Do two built values differ in anything a consumer could observe?"""
    if type(one) is not type(other):
        return False
    if isinstance(one, (tuple, list)) and isinstance(other, (tuple, list)):
        return len(one) == len(other) and all(map(same_value, one, other))
    if isinstance(one, dict) and isinstance(other, dict):
        return one.keys() == other.keys() and all(
            same_value(one[k], other[k]) for k in one
        )
    return _same_leaf(one, other)''')
def scope():
    put("pda/runtime/admission.py", ('        "ahead",\n        "bound",\n        "catching",\n        "cut",\n        "delegate",\n        "nested",\n', '        "ahead",\n        "cut",\n        "delegate",\n'), ("        self.bound = 0\n        self.catching = 0\n", ""), ("        self.nested = 0\n", ""))
    put(K + "driver.py", ("        self._caches.scope.bound = in_place_depth()\n", ""), ("        catching, caches.scope.catching = caches.scope.catching, 0\n", ""), ("            caches.scope.catching = catching\n", ""))
    put(K + "decisions.py", ("        catching, caches.scope.catching = caches.scope.catching, 0\n", ""), ("            caches.scope.catching = catching\n", ""))
def floors():
    import ast
    f = root / K / "verdicts/floors.py"; body = next(n for n in ast.parse(f.read_text()).body if isinstance(n, ast.ClassDef) and n.name == "Floors")
    have = {n.name for n in next(n for n in ast.parse((root / K / "verdicts/sides.py").read_text()).body if isinstance(n, ast.ClassDef) and n.name == "Sides").body if isinstance(n, ast.FunctionDef)}
    names = [n.name for n in body.body if isinstance(n, ast.FunctionDef) and n.name not in have]
    put(K + "verdicts/sides.py", ("class Sides[Carry](Floors[Carry]):\n", "class Sides[Carry]:\n"))
    s = (root / K / "verdicts/sides.py").read_text(); i = s.index("class Sides[Carry]:"); a = "    __slots__ = ()\n"; j = s.index(a, i) + len(a)
    (root / K / "verdicts/sides.py").write_text(s[:j] + "".join(f"    {n} = Floors.{n}\n" for n in names) + s[j:])
for part in sys.argv[2:]: {"handlers": handlers, "same": same, "scope": scope, "floors": floors}[part]()
