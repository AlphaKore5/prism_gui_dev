"""agentkit stands on its own: no screen, no engine, no add-on.

Add-ons import it so that they never import each other. If it imported one of
them, or Qt, that would stop being true (CONTRIBUTING.md rules 1, 2 and 4).
"""
from __future__ import annotations

import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "agentkit")


def _imports(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                yield name.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: write imports in full, not relative"
            yield (node.module or "").split(".")[0]


def test_agentkit_uses_only_python_itself():
    allowed = set(sys.stdlib_module_names) | {"agentkit", "__future__"}
    offenders = []
    for name in sorted(os.listdir(PACKAGE)):
        if name.endswith(".py"):
            offenders += [f"{name} imports {m}" for m in _imports(os.path.join(PACKAGE, name))
                          if m not in allowed]
    assert offenders == []
