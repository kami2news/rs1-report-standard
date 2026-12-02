#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rs1check の検証用の見本を作る（python-docx が必要：pip install python-docx）。

- good_a.docx : RS1 のテンプレート rs1-report.docx を元に、規定どおりに書いた実験レポート
- bad_a.docx  : 生成 AI がよくやる崩れ（既定テンプレート・色付き見出し・囲み・格子の表・です／ます・〜 など）を入れた実験レポート
"""
import copy
import os
import sys

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TEMPLATE = os.path.join(ROOT, "templates", "word", "rs1-report.docx")
OUT = os.path.join(HERE, "fixtures")


def seq(par, kind):
    """「表 1」の番号を SEQ フィールドで入れる。"""
    r = par.add_run(kind + " ")
    r.bold = True
    for typ, txt in (("begin", None), (None, "SEQ " + kind), ("separate", None), (None, None), ("end", None)):
        run = par.add_run()
        if typ:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), typ)
            run._r.append(fc)
        elif txt:
            it = OxmlElement("w:instrText")
            it.text = txt
            run._r.append(it)
        else:
            t = OxmlElement("w:t")
            t.text = "1"
            run._r.append(t)


def three_line_table(doc, rows):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    tblPr = t._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side, sz in (("top", "12"), ("bottom", "12"), ("left", None), ("right", None), ("insideH", None), ("insideV", None)):
        e = OxmlElement("w:" + side)
        e.set(qn("w:val"), "single" if sz else "none")
        if sz:
            e.set(qn("w:sz"), sz)
            e.set(qn("w:color"), "242424")
        b.append(e)
    tblPr.append(b)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.text = v
            if i < len(rows) - 1:
                c.paragraphs[0].paragraph_format.keep_with_next = True  # 表を頁でまたがせない
            if i == 0:
                tcPr = c._tc.get_or_add_tcPr()
                tb = OxmlElement("w:tcBorders")
                e = OxmlElement("w:bottom")
                e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "6"); e.set(qn("w:color"), "242424")
                tb.append(e)
                tcPr.append(tb)
    return t


def clear_body(doc):
    body = doc.element.body
    for el in list(body):
        if el.tag != qn("w:sectPr"):
            body.remove(el)


def good():
    doc = Document(TEMPLATE)
    clear_body(doc)
    doc.core_properties.title = "河川水の電気伝導度とカルシウムイオン濃度の関係"
    doc.core_properties.author = "神谷 彩月"
    P = doc.add_paragraph
    P("環境化学実験　実験レポート", style="RS1 頭書き")
    P("提出日　2026年11月16日（月）", style="RS1 頭書き")
    P("24xx000　神谷 彩月", style="RS1 頭書き")
    P("河川水の電気伝導度とカルシウムイオン濃度の関係", style="Title")
    P("実験日：2026年10月14日（水）　天候：晴れ　気温：20 ℃　湿度：50 %", style="RS1 条件")
    h = lambda t, l=1: doc.add_heading(t, level=l)  # テンプレートの見出しスタイルが自動で番号を付ける
    h("目的")
    P("河川水の電気伝導度と Ca²⁺ 濃度の関係を調べ、電気伝導度から Ca²⁺ 濃度を見積もれるかを確かめる。")
    h("原理・背景")
    P("電気伝導度は溶存イオンの総量に比例して大きくなることが知られている [1]。本実験では、Ca²⁺ 濃度を原子吸光法で求め、電気伝導度と比べた。")
    h("試料・装置・方法")
    h("試料", 2)
    P("2026年10月14日に、地点 A と地点 B で表層水を 500 mL ずつ採取した。")
    h("装置", 2)
    P("電気伝導度計（型番 CM-31P、東亜ディーケーケー）と原子吸光光度計を用いた。")
    h("手順", 2)
    P("採水した試料を 0.45 μm のフィルターでろ過し、25 ℃ で電気伝導度を測定した。")
    h("結果")
    P("各地点の測定値を表 1 に示す。地点 B の電気伝導度は 24.9 mS/m で、地点 A の 14.2 mS/m より大きかった。")
    cap = P(style="Caption")
    seq(cap, "表")
    cap.add_run("　各地点の水質測定値（2026年10月14日採水、n = 3 の平均）")
    three_line_table(doc, [["地点", "pH", "電気伝導度 (mS/m)", "Ca²⁺ (mg/L)"], ["A", "7.3", "14.2", "17.8"], ["B", "7.6", "24.9", "31.5"]])
    h("考察")
    P("表 1 のとおり、電気伝導度の大きい地点 B ほど Ca²⁺ 濃度も高かった。流域に石灰岩が分布すると Ca²⁺ が溶け出しやすいとされ [2]、地点 B の高い値は流域の地質の違いによると考えられる。ただし 2 地点だけでは比例関係とまではいえない。")
    h("結論")
    P("電気伝導度と Ca²⁺ 濃度は同じ向きに変化し、電気伝導度から Ca²⁺ 濃度をおおまかに見積もれる見込みが得られた。")
    P("参考文献", style="RS1 見出し（番号なし）")
    P("[1]　山田 太郎・鈴木 花子（2020）河川水の電気伝導度と溶存成分．陸水学雑誌，81（2），45–67．doi:10.0000/example.2020", style="RS1 参考文献")
    P("[2]　国土交通省（2025）水文水質データベース．https://www1.river.go.jp/（最終閲覧日：2026年11月16日）", style="RS1 参考文献")
    doc.save(os.path.join(OUT, "good_a.docx"))


def bad():
    doc = Document()  # python-docx の既定テンプレート（テーマの書体・青い見出し・Letter 判）
    doc.add_heading("河川水の電気伝導度とカルシウムイオン濃度の関係", 0)
    doc.add_paragraph("環境化学実験　24xx000　神谷 彩月")
    doc.add_heading("要旨", 1)
    doc.add_paragraph("本レポートでは、河川水の電気伝導度とCa²⁺濃度の関係について調べました。")
    doc.add_heading("1. 目的", 1)
    doc.add_paragraph("電気伝導度からCa²⁺濃度を見積もれるかを確かめます。")
    doc.add_heading("2. 方法", 1)
    doc.add_paragraph("① 地点A・Bで表層水を500mLずつ採取した。")
    doc.add_paragraph("② 気温は18〜22℃で、電気伝導度を測った。")
    doc.add_heading("2.1 試料", 2)
    doc.add_heading("2.1.1 採水", 3)
    doc.add_heading("2.1.1.1 容器", 4)
    doc.add_paragraph("ポリ瓶を使った。")
    doc.add_heading("3. 結果", 1)
    doc.add_paragraph("結果は以下の通りです。")
    t = doc.add_table(rows=3, cols=3)
    t.style = "Table Grid"
    for i, row in enumerate([["地点", "EC", "Ca"], ["A", "14.2", "17.8"], ["B", "24.9", "31.5"]]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    doc.add_paragraph("表1 測定結果", style="Caption")
    doc.add_heading("4. 考察", 1)
    p = doc.add_paragraph()
    r = p.add_run("地点Bの値が高いのは地質のせいだと思う [2]。とても面白い結果だった！")
    r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    note = doc.add_paragraph("注意：2 地点しかない [1]。")
    pPr = note._p.get_or_add_pPr()
    bd = OxmlElement("w:pBdr")
    for side in ("top", "left", "bottom", "right"):
        e = OxmlElement("w:" + side); e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); bd.append(e)
    pPr.append(bd)
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "E8F0FE"); pPr.append(shd)
    doc.add_heading("5. 参考文献", 1)
    doc.add_paragraph("[1] 山田太郎, 鈴木花子. 河川水の電気伝導度. 陸水学雑誌 81(2) 45-67.")
    doc.add_paragraph("[2] 水文水質データベース https://www1.river.go.jp/")
    doc.add_paragraph("[3] 田中一郎・佐藤二郎・高橋三郎・伊藤四郎・渡辺五郎・小林六郎（2019）河川の化学．")
    doc.save(os.path.join(OUT, "bad_a.docx"))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    good()
    bad()
    print("fixtures:", sorted(os.listdir(OUT)))
