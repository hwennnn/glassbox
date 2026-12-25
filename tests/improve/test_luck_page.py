"""The table on the page of lesson 16 is what the script prints."""

from lab.improve import luck
from lab.paths import ROOT

PAGE = ROOT / "docs" / "lessons" / "16-getting-better-and-proving-it.md"


def test_the_table_on_the_page_is_what_the_script_prints(capsys):
    text = PAGE.read_text()
    assert "lab.improve.luck 40`" in text
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.splitlines() if line[:2] == "| "]
    rows = [row for row in rows if row[1] in ("1", "3")]
    luck.main(40)
    printed = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 4
    for row in rows:
        assert " ".join(row) in printed
