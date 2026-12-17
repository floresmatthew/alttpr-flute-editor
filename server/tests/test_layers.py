"""The layers may only call downward: web -> services -> data. This test fails the build if a
module reaches past the layer below it."""
import ast
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# layer -> top-level packages it must never import
FORBIDDEN = {
    "web": {"data", "sqlalchemy"},
    "services": {"web", "flask"},
    "data": {"web", "services", "flask"},
}


def imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                yield a.name.split(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module.split(".")[0], node.lineno


def test_layers_only_call_downward():
    problems = []
    for layer, banned in FORBIDDEN.items():
        for dirpath, _, files in os.walk(os.path.join(ROOT, layer)):
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(dirpath, f)
                    for mod, line in imports(p):
                        if mod in banned:
                            problems.append("%s:%d imports %s" % (os.path.relpath(p, ROOT), line, mod))
    assert not problems, "Layer rule broken:\n" + "\n".join(problems)
