"""Unit tests for Kali IDE Master Upgrade (Kilo skills discovery, prompt redaction, runtime integration)."""
from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import httpx  # noqa: F401
except ModuleNotFoundError:
    _httpx_stub = types.ModuleType("httpx")
    _httpx_stub.AsyncClient = object  # type: ignore[attr-defined]
    _httpx_stub.Client = object  # type: ignore[attr-defined]
    _httpx_stub.HTTPError = Exception  # type: ignore[attr-defined]
    sys.modules["httpx"] = _httpx_stub

try:
    import platformdirs  # noqa: F401
except ModuleNotFoundError:
    _pd_stub = types.ModuleType("platformdirs")
    _pd_stub.user_config_dir = lambda app="", author="", **kw: str(Path(tempfile.gettempdir()) / (app or "kali_cfg"))  # type: ignore[attr-defined]
    _pd_stub.user_data_dir = lambda app="", author="", **kw: str(Path(tempfile.gettempdir()) / (app or "kali_data"))  # type: ignore[attr-defined]
    _pd_stub.user_config_path = lambda app="", author="", **kw: Path(tempfile.gettempdir()) / (app or "kali_cfg")  # type: ignore[attr-defined]
    _pd_stub.user_data_path = lambda app="", author="", **kw: Path(tempfile.gettempdir()) / (app or "kali_data")  # type: ignore[attr-defined]
    sys.modules["platformdirs"] = _pd_stub

try:
    import pydantic  # noqa: F401
except ModuleNotFoundError:
    _pyd_stub = types.ModuleType("pydantic")

    class _BaseModel:
        def __init__(self, **kwargs):
            for base in reversed(type(self).__mro__):
                for attr in getattr(base, "__annotations__", {}).items():
                    key = attr[0]
                    if hasattr(base, key) and key not in kwargs:
                        v = getattr(base, key)
                        if isinstance(v, tuple) and len(v) == 2 and v[0] == "__FIELD__":
                            kwargs[key] = v[1]() if callable(v[1]) else v[1]
                        else:
                            kwargs[key] = v() if isinstance(v, type) and issubclass(v, _BaseModel) else v
            for k, v in kwargs.items():
                setattr(self, k, v)

        def model_dump(self, *args, **kwargs):
            return dict(self.__dict__)

        @classmethod
        def model_validate(cls, data):
            return cls(**(data or {}))

    def _field(default=None, default_factory=None, **kwargs):
        if default_factory is not None:
            return ("__FIELD__", default_factory)
        return default

    _pyd_stub.BaseModel = _BaseModel  # type: ignore[attr-defined]
    _pyd_stub.Field = _field  # type: ignore[attr-defined]
    sys.modules["pydantic"] = _pyd_stub

try:
    import keyring  # noqa: F401
except ModuleNotFoundError:
    _kr_stub = types.ModuleType("keyring")
    _kr_stub.get_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    _kr_stub.set_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    _kr_stub.delete_password = lambda *a, **kw: None  # type: ignore[attr-defined]
    sys.modules["keyring"] = _kr_stub

from aura.integrations.kilo_config import discover_skills


class MasterUpgradePythonTests(unittest.TestCase):
    def test_discover_skills_reads_project_agents_and_global_with_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"

            proj_skill = root / ".kilocode" / "skills" / "refactor-guard" / "SKILL.md"
            proj_skill.parent.mkdir(parents=True, exist_ok=True)
            proj_skill.write_text(
                "---\nname: refactor-guard\ndescription: Verify module contracts before editing\n---\n\nDetails.\n",
                encoding="utf-8",
            )

            agents_skill = root / ".agents" / "skills" / "quick-lint" / "SKILL.md"
            agents_skill.parent.mkdir(parents=True, exist_ok=True)
            agents_skill.write_text("# Heading\nRun fast lint pass on changed files.\n", encoding="utf-8")

            global_skill = home / ".config" / "kilo" / "skills" / "global-audit" / "SKILL.md"
            global_skill.parent.mkdir(parents=True, exist_ok=True)
            global_skill.write_text(
                "---\nname: global-audit\ndescription: Global security checklist\n---\n",
                encoding="utf-8",
            )

            with patch("pathlib.Path.home", return_value=home):
                skills = discover_skills(root)

            names = [(s["scope"], s["name"], s["description"]) for s in skills]
            self.assertEqual(len(names), 3)
            self.assertIn(("project", "refactor-guard", "Verify module contracts before editing"), names)
            self.assertIn(("project", "quick-lint", "Run fast lint pass on changed files."), names)
            self.assertIn(("global", "global-audit", "Global security checklist"), names)

if __name__ == "__main__":
    unittest.main()
