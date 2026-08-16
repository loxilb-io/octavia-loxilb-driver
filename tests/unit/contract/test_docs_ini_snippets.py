"""CI guard: copy-pastable ```ini blocks in the docs must survive oslo.config.

Empirically confirmed during quick task 260811-n4h::

    StrOpt('deployment_topology', choices=['external', 'amphora_style'])
    [loxilb]
    deployment_topology = amphora_style       # amphora_style | external
    -> ConfigFileValueError: Valid values are [external, amphora_style], but found
       'amphora_style       # amphora_style | external'

oslo.config does NOT strip a trailing ``#`` comment from a value. Every ``key = value``
line in a ```ini fence must therefore keep its comment on a separate line. A reader who
copy-pastes an offending block cannot start ``octavia-api`` at all, so this is gated in
CI rather than left to review.

Only ```ini fences are inspected - inline ``#`` comments are perfectly legal in the
```bash blocks.
"""

import pathlib
import re
import unittest

# tests/unit/contract/test_docs_ini_snippets.py -> parents[3] == repo root.
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]

DOCS = ["README.md", "docs/INSTALL.md"]

# A key = value line whose value is followed by whitespace and a '#'.
TRAILING_INLINE_COMMENT = re.compile(r"^\s*[A-Za-z_][A-Za-z_0-9]*\s*=\s*\S.*\s#")

_FENCE = re.compile(r"^\s*```\s*([A-Za-z0-9_+-]*)\s*$")


def _ini_block_lines(text: str):
    """Yield ``(lineno, line)`` for every line inside a ```ini fence."""
    in_ini = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        fence = _FENCE.match(line)
        if fence:
            if in_ini:
                in_ini = False
            elif fence.group(1).lower() == "ini":
                in_ini = True
            continue
        if in_ini:
            yield lineno, line


class TestDocsIniSnippets(unittest.TestCase):
    """No ```ini block in the operator docs may use a trailing inline # comment."""

    def test_repo_root_resolves(self):
        # Guards the parents[3] arithmetic above against a future test-tree move.
        self.assertTrue(
            (REPO_ROOT / "pyproject.toml").is_file(),
            f"REPO_ROOT resolved to {REPO_ROOT}, which has no pyproject.toml",
        )

    def test_ini_blocks_are_discovered(self):
        # A regression in the fence parser would silently make the real test vacuous.
        for doc in DOCS:
            path = REPO_ROOT / doc
            self.assertTrue(path.is_file(), f"missing doc: {path}")
            blocks = list(_ini_block_lines(path.read_text()))
            self.assertTrue(blocks, f"no ```ini blocks found in {doc}")

    def test_no_trailing_inline_comments_in_ini_blocks(self):
        offenders = []
        for doc in DOCS:
            path = REPO_ROOT / doc
            for lineno, line in _ini_block_lines(path.read_text()):
                if TRAILING_INLINE_COMMENT.search(line):
                    offenders.append(f"{doc}:{lineno}: {line.rstrip()}")
        self.assertEqual(
            [],
            offenders,
            "oslo.config does not strip trailing '#' comments - these lines would be "
            "read with the comment as part of the value. Move each comment onto its "
            "own line:\n" + "\n".join(offenders),
        )


if __name__ == "__main__":
    unittest.main()
