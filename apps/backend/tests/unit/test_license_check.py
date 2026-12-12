"""The licence check maps a few unambiguous free-text spellings to SPDX, nothing else."""

import importlib.util
from email.message import Message
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "check_licenses.py"


@pytest.fixture(scope="module")
def checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_licenses", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeDist:
    """Just enough of ``importlib.metadata.Distribution`` for ``_python_license``."""

    def __init__(self, **fields: Any) -> None:
        self.metadata = Message()
        for key, value in fields.items():
            for item in value if isinstance(value, list) else [value]:
                self.metadata[key.replace("_", "-")] = item


@pytest.mark.parametrize(
    "raw",
    ["Apache 2.0", "apache  2.0", "Apache License, Version 2.0", "Apache License 2.0"],
)
def test_free_text_apache_maps_to_spdx_and_passes(
    checker: ModuleType, raw: str
) -> None:
    lic = checker._python_license(FakeDist(License=raw))
    assert lic == "Apache-2.0"
    assert checker._allowed(lic)


@pytest.mark.parametrize("raw", ["3-Clause BSD License", "BSD 3-Clause License"])
def test_free_text_bsd3_maps_to_spdx_and_passes(checker: ModuleType, raw: str) -> None:
    # protobuf 7.36.2 (the version in requirements-lock.txt) says "3-Clause BSD License".
    lic = checker._python_license(FakeDist(License=raw))
    assert lic == "BSD-3-Clause"
    assert checker._allowed(lic)


def test_other_free_text_is_reported_unchanged(checker: ModuleType) -> None:
    # A licence the map doesn't name stays visible for review, never guessed.
    lic = checker._python_license(FakeDist(License="Apache 2.0 with Commons Clause"))
    assert lic == "Apache 2.0 with Commons Clause"
    assert not checker._allowed(lic)
    gpl = checker._python_license(FakeDist(License="GPL v3"))
    assert not checker._allowed(gpl)
    bsd = checker._python_license(FakeDist(License="BSD License"))  # which BSD?
    assert bsd == "BSD License" and not checker._allowed(bsd)


def test_expression_and_classifiers_still_win(checker: ModuleType) -> None:
    dist = FakeDist(License_Expression="MIT", License="Apache 2.0")
    assert checker._python_license(dist) == "MIT"
    dist = FakeDist(Classifier=["License :: OSI Approved :: Apache Software License"])
    assert checker._python_license(dist) == "Apache-2.0"
