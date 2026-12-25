"""The pages quote the source and real runs. When either changes, the page that quotes it fails here.

A quoted block has a marker in the line above it:

    <!-- code lab/ops.py Operation.run -->   lines of that function. A line with only ... leaves some out.
    <!-- run 3 1 -->                         lines that lesson 3, variant 1 prints. A … at the end cuts a line short.
"""

import ast
import re
import textwrap
from functools import cache
from pathlib import Path

import pytest

from lab.concepts import CONCEPTS
from lab.lessons import base
from lab.paths import ROOT
from tests.lesson_runs import run

LESSONS = sorted((ROOT / "docs" / "lessons").glob("*.md"))
PAGES = [
    ROOT / "README.md",
    *(
        ROOT / "docs" / f"{name}.md"
        for name in (
            "README",
            "START",
            "ONE-STEP",
            "BLOCKS",
            "ORCA-BOTS",
            "TRACES",
            "MONITOR",
            "PLAYGROUND",
            "STRESS",
            "LIMITS",
        )
    ),
    *LESSONS,
]
LONGEST = {16: 1100}  # words. The statistics of lesson 16 need an example in full; the others stay under 600
BLOCK = re.compile(r"^(?:<!-- (?P<marker>.+?) -->\n)?```(?P<language>\w*)\n(?P<body>.*?)^```$", re.M | re.S)

each_page = pytest.mark.parametrize("page", PAGES, ids=lambda p: f"{p.parent.name}/{p.name}")
each_lesson = pytest.mark.parametrize("page", LESSONS, ids=lambda p: p.name)


def blocks(page: Path, kind: str) -> list[tuple[list[str], str]]:
    """The arguments of each marker of this kind, and the block below it."""
    found = [(m["marker"].split(), m["body"]) for m in BLOCK.finditer(page.read_text()) if m["marker"]]
    return [(marker[1:], body) for marker, body in found if marker[0] == kind]


# --- the source ---


@cache
def source(file: str, name: str) -> list[str]:
    """The lines of a function, a method (Class.method) or a class."""
    text = (ROOT / file).read_text()
    node: ast.AST = ast.parse(text)
    for part in name.split("."):
        inside = [n for n in ast.iter_child_nodes(node) if getattr(n, "name", None) == part]
        assert inside, f"{file} has no {name}"
        node = inside[0]
    assert isinstance(node, ast.FunctionDef | ast.ClassDef)
    return text.splitlines()[node.lineno - 1 : node.end_lineno]


def pieces(body: str) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for line in body.splitlines():
        if line.strip() == "...":
            out.append([])
        else:
            out[-1].append(line)
    return [textwrap.dedent("\n".join(piece)).splitlines() for piece in out if piece]


def missing_code(body: str, lines: list[str]) -> str | None:
    """The first piece that is not in the source, in order and letter for letter. Only the margin may differ."""
    start = 0
    for piece in pieces(body):
        for at in range(start, len(lines) - len(piece) + 1):
            if textwrap.dedent("\n".join(lines[at : at + len(piece)])).splitlines() == piece:
                start = at + len(piece)
                break
        else:
            return "\n".join(piece)
    return None


# --- the runs ---


def missing_output(body: str, printed: str) -> str | None:
    """The first line that the run did not print, in order. Spaces do not count."""
    rest = iter(" ".join(line.split()) for line in printed.splitlines())
    for line in body.splitlines():
        wanted = " ".join(line.split())
        if not wanted:
            continue
        start = wanted.removesuffix("…").rstrip()
        cut = start != wanted
        if not any(got.startswith(start) if cut else got == wanted for got in rest):
            return line
    return None


# --- the tests ---


def test_the_check_itself_notices_a_change():
    lines = ["def f():", "    a = 1", "    b = 2", "    c = 3"]
    assert missing_code("a = 1\n...\nc = 3\n", lines) is None
    assert missing_code("a = 1\nc = 3\n", lines) == "a = 1\nc = 3"
    assert missing_code("c = 3\n...\na = 1\n", lines) == "a = 1"
    assert missing_output("one  two\nfour…\n", "one two\nthree\nfour five") is None
    assert missing_output("one\n", "one two") == "one"
    assert missing_output("three\none\n", "one\nthree") == "one"


@each_page
def test_every_quoted_block_says_where_it_is_from(page):
    for match in BLOCK.finditer(page.read_text()):
        if match["language"] not in ("sh", "mermaid", "picture"):
            assert match["marker"], f"no marker above:\n{match['body']}"


@each_page
def test_quoted_code_is_in_the_source(page):
    for (file, name), body in blocks(page, "code"):
        gone = missing_code(body, source(file, name))
        assert gone is None, f"{file} {name} no longer says:\n{gone}"


@each_page
def test_quoted_output_is_what_the_lesson_prints(page):
    for (number, variant), body in blocks(page, "run"):
        gone = missing_output(body, run(int(number), int(variant))["trace"])
        assert gone is None, f"lesson {number}, variant {variant} does not print:\n{gone}"


@each_page
def test_links_and_paths_in_the_repo_exist(page):
    text = page.read_text()
    for target in re.findall(r"\]\(([^)#]+)[^)]*\)", text):
        if not target.startswith("http"):
            assert (page.parent / target).exists(), f"{page.name} links to {target}"
    for path in re.findall(r"`((?:lab|docs|tests|ui)/[\w./-]+\.\w+)", text):
        assert (ROOT / path).exists(), f"{page.name} names {path}"


def rows_of_blocks() -> dict[int, tuple[str, str]]:
    page = (ROOT / "docs" / "BLOCKS.md").read_text()
    return {int(n): (yes, no) for n, yes, no in re.findall(r"^\| (\d+) \| (.+?) \| (.+?) \|$", page, re.M)}


@pytest.mark.parametrize("number", [*range(1, 16), 17, 18, 19, 20, 21, 22, 23])  # 16 has only frozen prompts
def test_the_table_says_which_blocks_matter(number):
    seen: set[str] = set()
    matter: set[str] = set()
    for variant in range(1, len(base.find(number).variants) + 1):
        for layers in run(number, variant)["matters"].values():
            seen |= set(layers)
            matter |= {layer for layer, changes in layers.items() if changes}
    yes, no = (set(cell.split(", ")) for cell in rows_of_blocks()[number])
    assert (yes, no) == (matter, seen - matter)


@pytest.mark.parametrize("number", range(1, 13))
def test_what_a_lesson_tells_you_to_take_out_changes_that_step(number):
    layers = {"tool list": "tools", "turns": "turn", "pinned facts": "pinned"}
    lesson = base.find(number)
    for step, name in re.findall(r"Run step (\d+) again without the ([a-z ]+)", " ".join(lesson.look_at)):
        name = next((layer for words, layer in layers.items() if name.startswith(words)), name)
        found = [run(number, v)["matters"].values() for v in range(1, len(lesson.variants) + 1)]
        steps = {change["step"] for runs in found for layer in runs for change in layer.get(name, [])}
        assert int(step) in steps, f"without {name}, step {step} is the same"


@each_lesson
def test_a_lesson_page_has_its_shape(page):
    text = page.read_text()
    lesson = base.find(int(page.name[:2]))
    assert text.startswith(f"# {lesson.number}. {lesson.title}\n")
    assert text.count("<details>") == text.count("</details>") == 3
    words = len(re.sub(r"<!--.*?-->|<[^>]+>|\]\([^)]+\)", " ", BLOCK.sub("", text)).split())
    assert 300 <= words <= LONGEST.get(lesson.number, 600), f"{words} words"


def test_every_lesson_has_one_page():
    assert [int(page.name[:2]) for page in LESSONS] == [lesson.number for lesson in base.every()]


def test_the_reading_order_names_every_page():
    order = (ROOT / "docs" / "README.md").read_text()
    pages = [*(ROOT / "docs").glob("*.md"), *LESSONS]
    gone = [page.name for page in pages if page.name != "README.md" and f"{page.name})" not in order]
    assert not gone, f"docs/README.md has no link to {gone}"


@pytest.mark.parametrize("concept", CONCEPTS.values(), ids=lambda c: c.id)
def test_what_a_step_links_to_exists(concept):
    shown = concept.as_json()
    assert (ROOT / shown["doc"]).is_file() and (ROOT / shown["code"]).is_file()
