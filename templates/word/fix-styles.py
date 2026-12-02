#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make.js・make-short.js の出力を、AI のツール（python-docx など）からも正しく使える形に直す。

使い方: python3 fix-styles.py rs1-report.docx rs1-short.docx

- 組み込みスタイルの名前を Word 本来の小文字（heading 1・caption など）にする。
  npm の docx は「Heading 1」「Caption」と大文字で書くため、python-docx の
  add_heading()・style="Caption" が「そのスタイルは無い」とエラーになり、
  AI が直接書式（文字の大きさ・太字の手付け）に逃げる原因になる。
- 図表の説明のスタイル（caption）が無ければ足す。
- 見出し 1–3 のスタイルに自動番号（1　/ 1.1　/ 1.1.1　、番号の後ろは全角スペース）を入れ、
  参考文献・付録・謝辞用に「RS1 見出し（番号なし）」を足す。
- 見本の表の行に「次の段落と分離しない」を付ける（表が頁をまたがない）。何度かけても同じ結果になる。
- 使わない見出し 4–6 とハイパーリンクの青を、文字色 ink（#242424）に直す。
  RS1 では文書の中の文字は黒と灰色だけ。
"""
import re
import shutil
import sys
import tempfile
import zipfile

RENAME = {
    "Heading 1": "heading 1", "Heading 2": "heading 2", "Heading 3": "heading 3",
    "Heading 4": "heading 4", "Heading 5": "heading 5", "Heading 6": "heading 6",
    "Caption": "caption", "List Paragraph": "List Paragraph", "Hyperlink": "Hyperlink",
}
INK = "242424"


def fix_styles(xml):
    for old, new in RENAME.items():
        xml = xml.replace(f'<w:name w:val="{old}"/>', f'<w:name w:val="{new}"/>')

    def recolor(m):
        block = m.group(0)
        sid = m.group(1)
        if sid in ("Heading4", "Heading5", "Heading6", "Hyperlink"):
            block = re.sub(r'<w:color w:val="[0-9A-Fa-f]{6}"', f'<w:color w:val="{INK}"', block)
        return block

    return re.sub(r'<w:style [^>]*w:styleId="([^"]+)".*?</w:style>', recolor, xml, flags=re.S)


CAPTION = ('<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/>'
           '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:snapToGrid w:val="0"/><w:spacing w:before="120" w:after="120"/>'
           '<w:jc w:val="center"/></w:pPr><w:rPr><w:color w:val="616161"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr></w:style>')


def add_caption(xml):
    """図表の説明のスタイルが無いテンプレート（rs1-short.docx）に足す。"""
    if 'w:styleId="Caption"' in xml:
        return xml
    return xml.replace("</w:styles>", CAPTION + "</w:styles>")


HEAD_ABS = ('<w:abstractNum w:abstractNumId="90"><w:multiLevelType w:val="multilevel"/>'
            + "".join(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="{t}"/>'
                      f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="0" w:hanging="0"/></w:pPr></w:lvl>'
                      for i, t in enumerate(("%1", "%1.%2", "%1.%2.%3")))
            + '</w:abstractNum>')
UNNUM = ('<w:style w:type="paragraph" w:styleId="RS1Unnumbered"><w:name w:val="RS1 見出し（番号なし）"/>'
         '<w:basedOn w:val="Heading1"/><w:next w:val="Normal"/><w:qFormat/>'
         '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="0"/></w:numPr><w:outlineLvl w:val="0"/></w:pPr></w:style>')


def heading_num_id(numbering):
    """見出し用の番号（1 / 1.1 / 1.1.1）の numId。無ければ足す。"""
    for m in re.finditer(r'<w:abstractNum w:abstractNumId="(\d+)".*?</w:abstractNum>', numbering, re.S):
        if '<w:lvlText w:val="%1"/>' in m.group(0) or '<w:lvlText w:val="%1　"/>' in m.group(0):
            n = re.search(r'<w:num w:numId="(\d+)"[^>]*><w:abstractNumId w:val="%s"/>' % m.group(1), numbering)
            if n:
                return n.group(1), numbering
    numbering = re.sub(r"(<w:num )", HEAD_ABS + r"\1", numbering, count=1) if "<w:num " in numbering \
        else numbering.replace("</w:numbering>", HEAD_ABS + "</w:numbering>")
    numbering = numbering.replace("</w:numbering>", '<w:num w:numId="90"><w:abstractNumId w:val="90"/></w:num></w:numbering>')
    return "90", numbering


def number_style(numbering):
    """見出し番号の後ろを全角スペース 1 つにする（「1　目的」）。"""
    def fix(m):
        block = m.group(0)
        if '<w:lvlText w:val="%1"/>' not in block:
            return block
        for t in ("%1", "%1.%2", "%1.%2.%3"):
            block = block.replace(f'<w:lvlText w:val="{t}"/>', f'<w:suff w:val="nothing"/><w:lvlText w:val="{t}　"/>')
        return block
    return re.sub(r'<w:abstractNum .*?</w:abstractNum>', fix, numbering, flags=re.S)


def heading_styles(xml, num_id):
    """見出し 1–3 のスタイルに自動番号を入れ、番号なしの見出しスタイルを足す。
    python-docx の add_heading() でも番号が付き、AI が番号を手で打たずに済む。"""
    for lvl in (1, 2, 3):
        def add(m):
            block = m.group(0)
            if "<w:numPr>" in block:
                return block
            num = f'<w:numPr><w:ilvl w:val="{lvl - 1}"/><w:numId w:val="{num_id}"/></w:numPr>'
            if "<w:pPr>" in block:
                return block.replace("<w:pPr>", "<w:pPr>" + num, 1)
            return block.replace("</w:name>", "</w:name>", 1).replace("<w:rPr>", f"<w:pPr>{num}</w:pPr><w:rPr>", 1)
        xml = re.sub(r'<w:style [^>]*w:styleId="Heading%d".*?</w:style>' % lvl, add, xml, flags=re.S)
    if 'w:styleId="RS1Unnumbered"' not in xml:
        xml = xml.replace("</w:styles>", UNNUM + "</w:styles>")
    return xml


def unnumbered_paragraphs(doc):
    """本文の「参考文献」「付録」「謝辞」の見出しを、番号なしのスタイルにする。"""
    def fix(m):
        p = m.group(0)
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))
        if re.match(r"^(参考文献|引用文献|付録|謝辞)", text) and '<w:pStyle w:val="Heading1"/>' in p and "<w:numPr>" not in p:
            p = p.replace('<w:pStyle w:val="Heading1"/>', '<w:pStyle w:val="RS1Unnumbered"/>')
        return p
    return re.sub(r"<w:p>(?:(?!</w:p>).)*</w:p>|<w:p .*?</w:p>", fix, doc, flags=re.S)


def keep_tables(doc):
    """表が頁をまたがないよう、最後の行以外のセルの段落に「次の段落と分離しない」を付ける。"""
    def tbl(m):
        t = m.group(0)
        rows = re.findall(r"<w:tr[ >].*?</w:tr>", t, re.S)
        for r in rows[:-1]:
            r2 = re.sub(r"<w:pPr>(?!<w:keepNext/>)", "<w:pPr><w:keepNext/>", r)
            r2 = re.sub(r"<w:p>", "<w:p><w:pPr><w:keepNext/></w:pPr>", r2)
            t = t.replace(r, r2, 1)
        return t
    return re.sub(r"<w:tbl>.*?</w:tbl>", tbl, doc, flags=re.S)


def main(paths):
    for path in paths:
        tmp = tempfile.mktemp(suffix=".docx")
        with zipfile.ZipFile(path) as zin:
            numbering = zin.read("word/numbering.xml").decode("utf-8")
            num_id, numbering = heading_num_id(numbering)
            numbering = number_style(numbering)
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename == "word/styles.xml":
                        data = heading_styles(add_caption(fix_styles(data.decode("utf-8"))), num_id).encode("utf-8")
                    elif item.filename == "word/numbering.xml":
                        data = numbering.encode("utf-8")
                    elif item.filename == "word/document.xml":
                        data = keep_tables(unnumbered_paragraphs(data.decode("utf-8"))).encode("utf-8")
                    zout.writestr(item, data)
        shutil.move(tmp, path)
        print("fixed", path)


if __name__ == "__main__":
    main(sys.argv[1:])
