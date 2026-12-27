"""Architecture as tests. The DDD boundaries are rules, so a pull request that breaks one fails.

1. import-linter contracts (pyproject.toml): context independence, layers, no I/O in domains.
2. AST checks import-linter cannot express: domain code never reads the clock or randomness,
   and every published message has a schema file.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.rule("R-25")

SRC = Path(__file__).resolve().parents[2] / "src" / "claims_qa"
ROOT = SRC.parents[1]
DOMAIN_FILES = [
    SRC / "claims" / "domain.py",
    SRC / "policy" / "domain.py",
    SRC / "payout" / "domain.py",
    SRC / "shared" / "money.py",
]


def test_import_linter_contracts_hold():
    exe = Path(sys.executable).with_name("lint-imports")
    result = subprocess.run([str(exe)], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_domain_never_reads_the_clock_or_randomness(path):
    """Hidden inputs make rules untestable. Time and ids are passed in, never fetched."""
    banned = {("date", "today"), ("datetime", "now"), ("datetime", "utcnow"), ("time", "time")}
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            assert (node.value.id, node.attr) not in banned, f"{path.name}:{node.lineno} calls {node.value.id}.{node.attr}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            assert not any(n in ("random", "uuid", "secrets") for n in names), f"{path.name}:{node.lineno}"


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_value_objects_and_events_are_frozen(path):
    """Every @dataclass in a domain module is frozen unless it is an aggregate (has methods that change it)."""
    aggregates = {"Claim", "Policy", "Payout"}
    tree = ast.parse(path.read_text())
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        for dec in cls.decorator_list:
            if isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "dataclass":
                frozen = any(k.arg == "frozen" and getattr(k.value, "value", False) for k in dec.keywords)
                assert frozen or cls.name in aggregates, f"{cls.name} should be frozen"


@pytest.mark.rule("R-20")
def test_every_published_message_type_has_a_contract():
    from claims_qa.claims.adapters import messaging

    tree = ast.parse(Path(messaging.__file__).read_text())
    types = {
        n.values[i].value
        for n in ast.walk(tree)
        if isinstance(n, ast.Dict)
        for i, k in enumerate(n.keys)
        if isinstance(k, ast.Constant) and k.value == "type"
    }
    assert types, "no published message types found"
    for t in types:
        name = t.split(".", 1)[1]
        for v in messaging.PUBLISHED_VERSIONS:
            assert (SRC / "contracts" / f"{name}.v{v}.json").exists(), f"no contract for {t} v{v}"
