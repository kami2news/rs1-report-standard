#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rs1check の回帰テスト。規定を変えたら、ここも合わせて直す。
使い方: python3 tools/tests/run_tests.py（先に make_fixtures.py で .docx を作る）"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
CHECK = os.path.join(ROOT, "tools", "rs1check.py")
FX = os.path.join(HERE, "fixtures")

# (ファイル, 引数, エラーが無いこと, 必ず出るべき規則)
CASES = [
    ("templates/word/rs1-report.docx", ["-p", "A", "--template"], True, []),
    ("templates/word/rs1-short.docx", ["--template"], False, ["cite-unused"]),
    ("templates/latex/rs1-report.tex", ["-p", "A", "--template"], True, []),
    ("templates/latex/rs1-report-sample.pdf", ["--template"], True, []),
    ("fixtures/good_a.docx", ["-p", "A"], True, []),
    ("fixtures/good_a.tex", ["-p", "A"], True, []),
    ("fixtures/good_g.md", ["-p", "G", "--chars", "650"], True, []),
    ("fixtures/good_h.txt", ["-p", "H"], True, []),
    ("fixtures/bad_a.docx", ["-p", "A"], False,
     ["font", "color", "box", "shading", "table-rule", "page-size", "page-number", "line-spacing",
      "style-dearu", "style-omou", "char", "unit-space", "heading-depth", "heading-unnumbered",
      "abstract", "pattern-section", "cite-order", "cite-unused", "refs-web", "refs-authors",
      "caption-pos", "caption-ref", "range-dash"]),
    ("fixtures/bad_a.tex", ["-p", "A"], False,
     ["tex-class", "tex-rs1", "tex-geometry", "heading-depth", "table-rule", "color", "caption-pos",
      "caption-ref", "style-dearu", "unit-space", "abstract", "template-residue"]),
    ("fixtures/bad_h.md", ["-p", "H"], False,
     ["style-dearu", "char", "style-omou", "abstract", "unit-space", "cite-unused", "refs-web", "pattern-H"]),
]


def main():
    fail = 0
    for rel, args, clean, must in CASES:
        path = os.path.join(ROOT, rel) if rel.startswith("templates") else os.path.join(HERE, rel)
        out = subprocess.run([sys.executable, CHECK, path, "--json"] + args, capture_output=True, text=True)
        try:
            items = json.loads(out.stdout)[0]["findings"]
        except Exception:
            print("NG", rel, "読めない", out.stderr.strip())
            fail += 1
            continue
        errors = [i for i in items if i["level"] == "ERROR"]
        rules = {i["rule"] for i in items}
        problems = []
        if clean and errors:
            problems.append("誤検出: " + ", ".join(f"{e['rule']}({e['msg']})" for e in errors))
        missing = [r for r in must if r not in rules]
        if missing:
            problems.append("見逃し: " + ", ".join(missing))
        print(("NG " if problems else "ok ") + rel + ("  " + " / ".join(problems) if problems else ""))
        fail += bool(problems)
    print(f"{len(CASES) - fail}/{len(CASES)} 通過")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
