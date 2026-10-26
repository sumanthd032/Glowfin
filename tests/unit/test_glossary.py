"""A project's vocabulary: terms from its config, its glossary pages and its own type names."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from glowfin.retrieval.glossary import (
    Glossary,
    Term,
    acronym,
    build_glossary,
    doc_terms,
    glossary_section,
)
from glowfin.storage.symbols import DefRow, RefRow, SymbolTable


def _table() -> SymbolTable:
    defs = [
        DefRow("api/types.go", "KubeadmControlPlane", "", "struct", 1, 20, "a"),
        DefRow("api/types.go", "MachineDeployment", "", "struct", 30, 60, "b"),
        DefRow("api/types.go", "MachineDrainRule", "", "struct", 70, 80, "c"),
        DefRow("api/types.go", "MachineSet", "", "struct", 90, 99, "d"),
        DefRow("api/types.go", "MachineSpec", "", "struct", 100, 110, "e"),
        DefRow("pkg/ctrl.go", "Reconcile", "MachineDeployment", "method", 5, 50, "f"),
        DefRow("pkg/ctrl.go", "scale", "MachineDeployment", "method", 60, 90, "g"),
        DefRow("pkg/ctrl.go", "sync", "MachineDeployment", "method", 95, 99, "h"),
        DefRow("pkg/set.go", "Reconcile", "MachineSet", "method", 5, 50, "i"),
        DefRow("pkg/set.go", "scale", "MachineSet", "method", 60, 90, "j"),
        DefRow("pkg/q.go", "AdmissionCheck", "", "struct", 1, 9, "k"),
        DefRow("pkg/q.go", "CPU", "", "constant", 1, 1, "l"),
    ]
    return SymbolTable(defs, [RefRow("pkg/x.go", "z", "MachineSpec", "", 3)], [])


def test_initials_of_camel_case_names() -> None:
    assert acronym("ClusterQueue") == "CQ"
    assert acronym("KubeadmControlPlane") == "KCP"
    assert acronym("HTTPRoute") == "HR"
    assert acronym("Pod") == "P"


def test_abbreviations_the_code_makes_clear() -> None:
    glossary = Glossary([], _table())
    # MD: MachineDeployment has 3 methods, MachineDrainRule none.
    assert glossary.find("MDs don't scale") == [Term("MD", ("MachineDeployment",), "code")]
    # MS: MachineSet (2 methods) isn't 3x MachineSpec (1 call): too close to call.
    assert glossary.find("the MS is stuck") == []
    assert glossary.find("CPU and API usage") == []  # general vocabulary, or a defined name
    assert glossary.find("md files") == []  # abbreviations match as written


def test_a_glossary_page_maps_terms_to_types() -> None:
    page = (
        "# Glossary\n\n## A\n---\n\n### KCP\n\nKubeadm Control plane Provider\n\n"
        "### Machine Deployment\n\nManages MachineSets.\n\n"
        "### Bootstrap\n\nThe process of turning a server into a node.\n\n"
        "- **Admission check**: a gate, see `AdmissionCheck`.\n"
        "| Term | Meaning |\n|---|---|\n| KCPs | `KubeadmControlPlane` |\n"
    )
    terms = {t.term: t.names for t in doc_terms(page, _table(), "docs/glossary.md")}
    assert terms == {
        "KCP": ("KubeadmControlPlane",),  # its definition's leading words, initials checked
        "Machine Deployment": ("MachineDeployment",),  # the term's own words
        "Admission check": ("AdmissionCheck",),  # backticks in its definition
        "KCPs": ("KubeadmControlPlane",),
    }


def test_the_glossary_section_of_a_document() -> None:
    text = "# Project\n\n## Glossary\n\n- **KCP**: x\n\n### Sub\n\nmore\n\n## Building\n\nmake\n"
    assert glossary_section(text) == "\n\n- **KCP**: x\n\n### Sub\n\nmore\n\n"
    assert glossary_section("# Project\n\nNo glossary.\n") == ""


def test_build_reads_config_then_pages(tmp_path: Path) -> None:
    (tmp_path / ".glowfin.toml").write_text(
        '[glossary]\nKCP = "KubeadmControlPlane"\n"admission check" = ["AdmissionCheck"]\n'
        'typo = "NoSuchType"\n'
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "glossary.md").write_text("### MD\n\nMachine Deployment\n")
    (tmp_path / "AGENTS.md").write_text("# Agents\n\n## Terminology\n\n- **MS**: `MachineSet`\n")
    files = ["docs/glossary.md", "AGENTS.md", "README.md", "src/main.go"]
    glossary = build_glossary(tmp_path, _table(), files)
    found = glossary.find("Why does the KCP wait for each MD and MS? An Admission Checks issue.")
    assert [(t.term, t.names, t.source) for t in found] == [
        ("KCP", ("KubeadmControlPlane",), ".glowfin.toml"),
        ("MD", ("MachineDeployment",), "docs/glossary.md"),
        ("MS", ("MachineSet",), "AGENTS.md"),  # the docs settle what the code can't
        ("admission check", ("AdmissionCheck",), ".glowfin.toml"),
    ]
    assert glossary.listed == 4  # the typo maps to nothing the code defines
    assert found[0].note == "KCP means KubeadmControlPlane"


def search_in(chunks: list[tuple[str, str]]) -> Any:
    """The chunk store's exact-text scan over (file, text) pairs."""

    def search(texts: Sequence[str]) -> list[Any]:
        return [
            SimpleNamespace(file_path=f, body=b) for f, b in chunks if any(t in b for t in texts)
        ]

    return search


def test_the_files_naming_each_type_decide_between_initials() -> None:
    chunks = [(f"m{i}.go", "x := MachineSet{}") for i in range(4)] + [("s.go", "MachineSpec")]
    glossary = Glossary([], _table(), search_in(chunks))
    assert [t.names for t in glossary.find("MS")] == [("MachineSet",)]


def test_variables_of_a_type_say_what_its_abbreviation_means() -> None:
    table = _table()
    table = SymbolTable(
        [
            *table.defs,
            DefRow("api/wl.go", "Workload", "", "struct", 1, 9, "w"),
            DefRow("api/wl.go", "WorkloadList", "", "struct", 10, 19, "wl"),
        ],
        [],
        [],
    )
    code = [
        ("a.go", "func f(ctx context.Context, wl *kueue.Workload) {"),
        ("b.go", "func (r *R) g(wls []*kueue.Workload, x int) {\n  wl := &kueue.Workload{}"),
        ("c.py", "def h(wl: Workload) -> None:"),
        ("d.java", "Workload wl = load();"),
    ]
    glossary = Glossary([], table, search_in(code))
    # Not the initials (WorkloadList): the code calls a Workload `wl`, five times.
    assert glossary.find("WL is evicted") == [Term("WL", ("Workload",), "code")]


def test_an_abbreviation_the_code_uses_as_a_word_is_left_alone() -> None:
    table = SymbolTable(
        [
            DefRow("tas/a.go", "TopologyAssignmentSlice", "", "struct", 1, 9, "a"),
            DefRow("tas/a.go", "TASFlavorSnapshot", "", "struct", 10, 19, "b"),
            DefRow("tas/a.go", "Assign", "TopologyAssignmentSlice", "method", 2, 8, "c"),
            DefRow("tas/a.go", "Fit", "TopologyAssignmentSlice", "method", 3, 7, "d"),
        ],
        [],
        [],
    )
    assert Glossary([], table).find("TAS ignores the slice") == []  # a name of its own here


def test_page_and_section_headings_are_not_entries() -> None:
    text = (
        "# Glossary\n\nThe words used around `MachineSet` and `MachineSpec`.\n\n"
        "## Control plane terms\n\nThese are about `KubeadmControlPlane`.\n\n"
        "### KCP\n\nShort for `KubeadmControlPlane`.\n"
    )
    terms = {t.term: t.names for t in doc_terms(text, _table(), "docs/glossary.md")}
    assert terms == {"KCP": ("KubeadmControlPlane",)}
