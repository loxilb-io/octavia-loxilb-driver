# tests/fixtures/quarantine_violation.py
"""Negative fixture for ruff TID251 banned-api enforcement.

This file MUST fail `ruff check` with TID251 when the quarantine rule is active.
Used as part of the Phase 1 ARCH-03 verification suite.

Do NOT add this file to [tool.ruff.lint.per-file-ignores] or [tool.ruff] extend-exclude
in pyproject.toml. Doing so silently disables the quarantine negative test.
The everyday `ruff check .` invocation excludes this path at the CLI level
(see .github/workflows/lint.yml from Task 2.5).
"""

from octavia.common import constants  # noqa: F401  # intentional TID251 violation
