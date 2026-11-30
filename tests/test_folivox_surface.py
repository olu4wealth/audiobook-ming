"""ADR 0001 names the Folivox surfaces this package uses. Keep the document and the imports together.

The ADR originally said four surfaces (`TTSEngine`, `ENGINES`, `Voice`, `memory`) and the code quietly grew to
eleven as Assembly and the render command landed. A design document that is false is worse than none — it is
what a reader consults before upgrading Folivox.

Deliberately narrow, and honest about its limits. It catches the failure that actually happened — code reaching
into a *new* Folivox module that the ADR does not name, e.g. `from folivox.journal import Journal` when the ADR
only lists four surfaces. It does NOT catch `from folivox.tts import something_new`, because a static scan
cannot tell a submodule from a name without runtime reflection, and that reflection proved too fragile to be
worth keeping. The ADR table remains the authority; this is the alarm when the code outgrows it.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "folivox_ming"
ADR = ROOT / "docs" / "adr" / "0001-ming-as-out-of-tree-provider.md"

# The module paths ADR 0001's table lists. Exact matches: allowing `folivox.tts` as a prefix would also bless
# every submodule upstream adds under it.
ALLOWED = {
    "folivox",
    "folivox.memory",
    "folivox.voices",
    "folivox.pipeline",
    "folivox.readers",
    "folivox.markup",
    "folivox.journal",
    "folivox.ui",
    "folivox.ui.app",
    "folivox.audio",
    "folivox.audio.assemble",
    "folivox.tts",
    "folivox.tts.base",
    "folivox.tts.voice",
}


def _modules_in_imports() -> set[str]:
    """Every `folivox*` module path written in an import statement, from `import x` or `from x import y`."""
    found: set[str] = set()
    for source in SRC.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name for a in node.names
                             if a.name == "folivox" or a.name.startswith("folivox."))
            elif isinstance(node, ast.ImportFrom) and node.module and (
                    node.module == "folivox" or node.module.startswith("folivox.")):
                found.add(node.module)
    return found


def test_no_folivox_module_outside_the_adr_list_is_imported():
    undeclared = _modules_in_imports() - ALLOWED

    assert not undeclared, (
        f"ADR 0001 does not name these folivox modules: {sorted(undeclared)}. Add them to its table (and to "
        f"ALLOWED here) or stop importing them.")


def test_the_adr_lists_every_folivox_module_the_code_imports():
    adr = ADR.read_text(encoding="utf-8")

    missing = sorted(m for m in _modules_in_imports() if m != "folivox" and f"`{m}`" not in adr)
    assert not missing, (
        f"the code imports these from folivox but the ADR's table omits them: {missing}")


def test_the_adr_no_longer_claims_only_four_surfaces():
    """The original sentence, which stopped being true when Assembly landed."""
    adr = ADR.read_text(encoding="utf-8")

    assert "Nothing imports `folivox.*` internals beyond" not in adr, (
        "ADR 0001 still claims only four folivox surfaces are used; the code uses eleven. "
        "Restore the table instead of restoring that sentence.")
