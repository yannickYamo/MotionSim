"""The code's shape, held: no function longer than 60 lines and none taking more than six
arguments (the web's own limits), and the layers kept apart. The functions that break the first
two today are listed by name in code_shape.json. The list may only shrink: a new offender fails,
and so does a listed one that no longer offends until it is taken off the list."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent / "src" / "motionsim"
LISTED = Path(__file__).parent / "code_shape.json"
MOST_LINES, MOST_ARGUMENTS = 60, 6

# What each layer may not import. The engine's core knows nothing of the service, the app or the
# command line; the service knows nothing of the app or the command line.
CORE = ("board", "control", "device", "engine", "event", "fit", "front_end", "motor", "package", "power")
FORBIDDEN = {**{core: ("service", "app", "cli") for core in CORE}, "service": ("app", "cli")}


def _files() -> list[Path]:
    return sorted(p for p in ROOT.rglob("*.py") if "webui" not in p.parts)


def _name(path: Path, node: ast.AST, owner: str) -> str:
    return f"{path.relative_to(ROOT).as_posix()}:{owner}{node.name}"  # type: ignore[attr-defined]


def _lines(node: ast.FunctionDef | ast.AsyncFunctionDef, source: list[str]) -> int:
    """Its lines that hold code: no blank lines, comments or docstring, as the web counts them."""
    body = node.body
    first = (
        body[1]
        if len(body) > 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
        else body[0]
    )
    span = source[first.lineno - 1 : node.end_lineno]
    return sum(1 for line in span if line.strip() and not line.strip().startswith("#"))


def _arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    a = node.args
    names = [*a.posonlyargs, *a.args, *a.kwonlyargs]
    return len([n for n in names if n.arg not in ("self", "cls")])


def _functions():
    for path in _files():
        source = path.read_text(encoding="utf-8").splitlines()
        tree = ast.parse("\n".join(source))
        stack: list[tuple[ast.AST, str]] = [(tree, "")]
        while stack:
            parent, owner = stack.pop()
            for node in ast.iter_child_nodes(parent):
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    yield _name(path, node, owner), node, source
                    stack.append((node, f"{owner}{node.name}."))
                elif isinstance(node, ast.ClassDef):
                    stack.append((node, f"{owner}{node.name}."))


def offenders() -> dict[str, list[str]]:
    long, wide = [], []
    for name, node, source in _functions():
        if _lines(node, source) > MOST_LINES:
            long.append(name)
        if _arguments(node) > MOST_ARGUMENTS:
            wide.append(name)
    return {"longer than 60 lines": sorted(set(long)), "more than 6 arguments": sorted(set(wide))}


@pytest.fixture(scope="module")
def found() -> dict[str, list[str]]:
    return offenders()


@pytest.mark.parametrize("rule", ["longer than 60 lines", "more than 6 arguments"])
def test_no_function_breaks_the_shape_unless_listed_and_the_list_only_shrinks(rule, found) -> None:
    listed = set(json.loads(LISTED.read_text(encoding="utf-8"))[rule])
    new = sorted(set(found[rule]) - listed)
    mended = sorted(listed - set(found[rule]))
    assert not new, f"{rule}: {new}"
    assert not mended, f"no longer {rule}, take them off tests/code_shape.json: {mended}"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module)
    return out


def test_each_layer_imports_only_what_lies_under_it() -> None:
    crossed = []
    for path in _files():
        layer = path.relative_to(ROOT).parts[0]
        for name in _imports(path):
            parts = name.split(".")
            if parts[0] == "motionsim" and len(parts) > 1 and parts[1] in FORBIDDEN.get(layer, ()):
                crossed.append(f"{path.relative_to(ROOT).as_posix()} imports {name}")
    assert not crossed, crossed


if __name__ == "__main__":  # write today's list: python tests/test_code_shape.py
    LISTED.write_text(json.dumps(offenders(), indent=1) + "\n", encoding="utf-8")


def test_no_maker_of_power_semiconductors_and_no_real_part_number_is_named() -> None:
    """Every file kept in the repository, but the page as built (made from the sources looked at
    here) and what is not text. The list of the names holds their fingerprints, so it is read too."""
    import subprocess

    import makers

    repo = ROOT.parent.parent
    kept = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True, check=False).stdout.split("\n")
    if not any(kept):
        pytest.skip("not a git checkout: the files kept cannot be listed")
    found = []
    for name in kept:
        path = repo / name
        if not name or name.startswith("src/motionsim/webui/") or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        found += [f"{name}:{n}: {m.group(0)}" for n, line in enumerate(text.splitlines(), 1)
                  if (m := makers.NAMED.search(line) or makers.INITIALS.search(line))]  # fmt: skip
    assert not found, found[:20]
