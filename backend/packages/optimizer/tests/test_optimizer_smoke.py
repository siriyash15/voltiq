import ast
from pathlib import Path

import optimizer

FORBIDDEN_WEB_MODULES = {"fastapi", "starlette", "uvicorn", "firebase_admin", "pydantic_settings"}


def test_optimizer_has_zero_web_dependencies() -> None:
    assert optimizer.DEFAULT_SLOT_DURATION_MINUTES == 15
    assert optimizer.DEFAULT_HORIZON_SLOTS == 40
    assert optimizer.DEFAULT_POWER_LEVELS_KW == (0.0, 7.4, 11.0, 22.0)

    src_root = Path(__file__).resolve().parents[1] / "src" / "optimizer"
    for py_file in src_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_WEB_MODULES, (
                        f"{py_file} imports forbidden web module {top}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in FORBIDDEN_WEB_MODULES, (
                    f"{py_file} imports forbidden web module {top}"
                )
