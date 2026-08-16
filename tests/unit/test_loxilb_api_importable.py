# tests/unit/test_loxilb_api_importable.py
"""Smoke test: generated _loxilb_api package is importable (covers D-32 / SCHEMA-01).

The third test (`test_generated_code_uses_attrs`) encodes the A1-RESOLUTION-ADDENDUM
(2026-05-25, Option A) as a regression guard: openapi-python-client 0.21.5 emits
attrs-based classes for the transport layer; pydantic is reserved for the driver-
owned intent layer (Plan 02-02). A future regen that silently flips the transport
layer to pydantic would surprise translators that expect attrs, so this test fails
fast if any model file imports from pydantic.
"""

import inspect
from pathlib import Path


def test_client_class_importable() -> None:
    """`from octavia_loxilb_driver._loxilb_api.client import Client` must succeed."""
    from octavia_loxilb_driver._loxilb_api.client import Client

    assert inspect.isclass(Client), (
        f"Expected `Client` to be a class, got {type(Client).__name__}"
    )


def test_models_subpackage_importable() -> None:
    """The generated `models` sub-package must be importable as a Python module."""
    import octavia_loxilb_driver._loxilb_api.models as _models

    assert _models.__name__ == "octavia_loxilb_driver._loxilb_api.models", (
        f"Unexpected models module name: {_models.__name__}"
    )


def test_generated_code_uses_attrs() -> None:
    """A1-RESOLUTION-ADDENDUM (2026-05-25, Option A) regression guard.

    The generated transport client MUST use attrs (not pydantic). This test fails
    fast if openapi-python-client output ever flips to pydantic at the transport
    layer; pydantic v2 is reserved for the driver-owned intent layer in Plan 02-02.
    """
    models_dir = (
        Path(__file__).resolve().parents[2]
        / "octavia_loxilb_driver"
        / "_loxilb_api"
        / "models"
    )
    assert models_dir.is_dir(), f"Expected models directory at {models_dir}"

    model_files = sorted(models_dir.rglob("*.py"))
    # Exclude the package __init__.py from the "at least one model" requirement
    # (it re-exports symbols but does not declare attrs classes itself).
    candidate_models = [p for p in model_files if p.name != "__init__.py"]
    assert candidate_models, f"No model files found under {models_dir}"

    attrs_seen = False
    for model_path in candidate_models:
        source = model_path.read_text(encoding="utf-8")
        assert "from pydantic" not in source, (
            f"A1-resolution regression: {model_path} imports from pydantic. "
            "Transport layer must remain attrs-based per A1-RESOLUTION-ADDENDUM "
            "(2026-05-25, Option A); pydantic is reserved for the intent layer "
            "in Plan 02-02."
        )
        if "from attrs" in source:
            attrs_seen = True

    assert attrs_seen, (
        f"No model file under {models_dir} imports from attrs. "
        "Generated transport code MUST be attrs-based per A1-RESOLUTION-ADDENDUM."
    )
