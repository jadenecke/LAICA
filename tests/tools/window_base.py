"""Generate ``src/laica/ui/window/base.py``: the typing base of the main window's mixins (feature 008).

The main window is split into mixins (``laica.ui.window``). Each mixin uses attributes and methods
defined in ``MainWindow.__init__`` or in sibling mixins, which the type checker cannot see from the
mixin alone. ``WindowBase`` declares all of them (types taken from the code), only for the type
checker; at runtime it is ``object``. Re-run after changing the window's attributes or methods:

    python -m tests.tools.window_base            # rewrite base.py
    python -m tests.tools.window_base --check    # exit 1 if base.py is out of date (tests use it)
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "src/laica/ui"
MODULES = [UI / "main_window.py", *sorted((UI / "window").glob("*.py"))]
SKIP = {"__init__.py", "base.py", "common.py"}
BUILTIN_TYPES = {"True": "bool", "False": "bool"}


def _classes() -> list[tuple[Path, ast.ClassDef]]:
    out = []
    for path in MODULES:
        if path.name in SKIP:
            continue
        tree = ast.parse(path.read_text())
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and (node.name == "MainWindow" or node.name.endswith("Mixin")):
                out.append((path, node))
    return out


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    lines = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        if isinstance(node, ast.Import | ast.ImportFrom):
            if (isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("laica.ui.window.")
                    and node.module != "laica.ui.window.common"):
                continue  # the mixins themselves
            lines.append(ast.unparse(node))
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            for sub in node.body:
                if isinstance(sub, ast.Import | ast.ImportFrom) and not (
                        isinstance(sub, ast.ImportFrom) and sub.module == "laica.ui.main_window"):
                    lines.append(ast.unparse(sub))
    return lines


def _value_type(value: ast.expr | None) -> str:
    if value is None:
        return "Any"
    if isinstance(value, ast.Constant):
        if isinstance(value.value, bool):
            return "bool"
        if value.value is None:
            return "Any"
        return type(value.value).__name__
    if isinstance(value, ast.Call):
        func = value.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
        if name[:1].isupper() and name not in {"Path"}:
            return ast.unparse(func)
        if name == "Path":
            return "Path"
    return "Any"


BUILTINS = {"bool", "int", "float", "str", "bytes", "None", "dict", "list", "set", "tuple", "object", "type",
            "frozenset"}


def _resolvable(typ: str, known: set[str]) -> bool:
    """Every name in the type expression is imported at module level (or built in)."""
    try:
        tree = ast.parse(typ, mode="eval")
    except SyntaxError:
        return False
    names = [n.id for n in ast.walk(tree) if isinstance(n, ast.Name)]
    return all(n in known or n in BUILTINS for n in names)


def _attributes(classes: list[tuple[Path, ast.ClassDef]], known: set[str]) -> dict[str, str]:
    """Instance attributes and their types. ``known``: names importable at module level (a type
    imported only inside a method is ``Any`` here)."""
    attrs: dict[str, str] = {}
    for _path, cls in classes:
        params: dict[str, str] = {}
        for fn in ast.walk(cls):
            if isinstance(fn, ast.FunctionDef):
                for a in [*fn.args.args, *fn.args.kwonlyargs]:
                    if a.annotation is not None:
                        params[a.arg] = ast.unparse(a.annotation)
        for node in ast.walk(cls):
            target = value = ann = None
            if isinstance(node, ast.AnnAssign):
                target, value, ann = node.target, node.value, node.annotation
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                target, value = node.targets[0], node.value
            if not (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                    and target.value.id == "self"):
                continue
            if ann is not None:
                typ = ast.unparse(ann)
            elif isinstance(value, ast.Name) and value.id in params:
                typ = params[value.id]
            else:
                typ = _value_type(value)
            if typ != "Any" and not _resolvable(typ, known):
                typ = "Any"
            # an annotation wins; otherwise the first inferred type that is not Any
            if ann is not None or target.attr not in attrs or (attrs[target.attr] == "Any" and typ != "Any"):
                attrs[target.attr] = typ
        for node in cls.body:  # class-level attributes (e.g. shortcut_context)
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                attrs.setdefault(node.target.id, ast.unparse(node.annotation))
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                attrs.setdefault(node.targets[0].id, _value_type(node.value))
    return attrs


def _methods(classes: list[tuple[Path, ast.ClassDef]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for _path, cls in classes:
        for node in cls.body:
            if not isinstance(node, ast.FunctionDef) or node.name == "__init__":
                continue
            decorators = [ast.unparse(d) for d in node.decorator_list
                          if ast.unparse(d) in {"property", "staticmethod", "classmethod"}]
            stub = ast.FunctionDef(name=node.name, args=node.args, body=[ast.Expr(ast.Constant(...))],
                                   decorator_list=[], returns=node.returns, type_params=[])
            ast.fix_missing_locations(stub)
            text = "".join(f"@{d}\n" for d in decorators) + ast.unparse(stub)
            out.setdefault(node.name, text)
    return out


def generate() -> str:
    classes = _classes()
    imports: list[str] = []
    for path in MODULES:
        if path.name not in {"__init__.py", "base.py"}:
            imports += _imports(path)
    imports = sorted(set(imports))
    known = set()
    for line in imports:
        node = ast.parse(line).body[0]
        assert isinstance(node, ast.Import | ast.ImportFrom)
        known.update((a.asname or a.name).split(".")[0] for a in node.names)
    attrs = _attributes(classes, known)
    methods = _methods(classes)
    attrs = {k: v for k, v in attrs.items() if k not in methods}
    body = [f"        {name}: {typ}" for name, typ in sorted(attrs.items())]
    for name in sorted(methods):
        for line in methods[name].splitlines():
            body.append(f"        {line}")
    return (
        '"""Typing base of the main window\'s mixins (generated by ``python -m tests.tools.window_base``;\n'
        'do not edit). The type checker sees every attribute and method of the window here; at runtime\n'
        '``WindowBase`` is ``object`` (feature 008)."""\n\n'
        "# ruff: noqa\n"
        "# mypy: disable-error-code=\"no-untyped-def, override\"\n\n"
        "from __future__ import annotations\n\n"
        "from typing import TYPE_CHECKING, Any\n\n"
        "if TYPE_CHECKING:\n"
        + "".join(f"    {line}\n" for line in imports)
        + "\n    from PySide6.QtWidgets import QMainWindow\n\n"
        "    class WindowBase(QMainWindow):\n"
        + "\n".join(body) + "\n"
        "else:\n"
        "    WindowBase = object\n"
    )


def main() -> int:
    target = UI / "window" / "base.py"
    text = generate()
    if "--check" in sys.argv:
        return 0 if target.exists() and target.read_text() == text else 1
    target.write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
