#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rs1check — RS1 の規定のうち、機械で確かめられるものを検査する。

使い方:
    python3 rs1check.py レポート.docx --pattern A
    python3 rs1check.py report.tex --pattern G --chars 3000
    python3 rs1check.py 下書き.md --pattern H
    python3 rs1check.py report.pdf

対応形式: .docx / .tex / .md / .txt / .pdf（pdf は poppler の pdffonts・pdftotext・pdfinfo を使う）
標準ライブラリだけで動く（Python 3.8 以降）。

終了コード: 0 = エラーなし（注意はあってよい）、1 = エラーあり、2 = 読めない。

授業・提出先の指定は RS1 より優先する。指定で RS1 と違う書式にしたときは、
--mincho（明朝の指定）、--grid（40 字×30 行などの指定）、--abstract（要旨の指示）、
--no-filename（ファイル名の指定）で、その規則を外す。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

VERSION = "1.0"

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

# ---------------------------------------------------------------- 結果

class Findings:
    def __init__(self):
        self.items = []

    def add(self, level, rule, where, msg, fix=""):
        key = (level, rule, where, msg)
        if any((i["level"], i["rule"], i["where"], i["msg"]) == key for i in self.items):
            return
        self.items.append({"level": level, "rule": rule, "where": where, "msg": msg, "fix": fix})

    def err(self, rule, where, msg, fix=""):
        self.add("ERROR", rule, where, msg, fix)

    def warn(self, rule, where, msg, fix=""):
        self.add("WARN", rule, where, msg, fix)

    @property
    def errors(self):
        return [i for i in self.items if i["level"] == "ERROR"]


# ---------------------------------------------------------------- 文書モデル
# block: dict(kind=p|h|cap|tbl|fig|title|head|ref|code|count|abstract, level, text, where)

def short(s, n=28):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n] + "…"


# ---------------------------------------------------------------- 文字の規則

FORBIDDEN = [
    (re.compile(r"[〜～]"), "波ダッシュ・全角チルダ（〜 ～）", "数値の範囲は「10–20」（en ダッシュ）、文では「から」"),
    (re.compile(r"[\u2460-\u24FF\u2776-\u2793]"), "丸数字・括弧数字（① ⑴ など）", "(1) (2) (3) と半角で"),
    (re.compile(r"[\u2160-\u217F]"), "ローマ数字の 1 文字（Ⅰ Ⅱ など）", "半角英字の I II III"),
    (re.compile(r"[\u3300-\u33FF]"), "単位記号の 1 文字（㎜ ㎏ など）", "mm kg m² を半角の文字で（℃ は可）"),
    (re.compile(r"[\u3200-\u32FF\u2116\u2121]"), "組文字（㈱ № ℡ など）", "株式会社、No. などと文字で"),
    (re.compile(r"[\uFF61-\uFF9F]"), "半角カナ", "全角カナ"),
    (re.compile(r"[\uFF10-\uFF19\uFF21-\uFF3A\uFF41-\uFF5A]"), "全角の英数字", "半角の英数字"),
    (re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u26FF\u2700-\u27BF\uFE0F]"), "絵文字・記号の絵", "語で書く"),
]

UNITS = (r"mg/L|μg/L|ng/L|μg/m³|mg/m³|μg/m3|mg/m3|mg/kg|g/L|mol/L|mmol/L|μmol/L|mS/m|μS/cm|mS/cm|S/m|"
         r"m/s|km/h|mm/h|mm/d|m²|km²|cm²|m³|cm³|m2|m3|"
         r"kg|mg|μg|ng|g|mL|μL|L|km|cm|mm|μm|nm|m|ms|min|h|Hz|kHz|MHz|GHz|"
         r"kPa|hPa|MPa|Pa|mol|ppm|ppb|kW|MW|kJ|MJ|mV|mA|dB|℃|°C|%|‰")
RE_NOSPACE = re.compile(r"(?<![A-Za-z0-9_.\-])(\d+(?:\.\d+)?)(" + UNITS + r")(?![A-Za-z0-9/²³])")
RE_ZENSPACE = re.compile(r"\d\u3000(?:" + UNITS + r")(?![A-Za-z])")
RE_DESUMASU = re.compile(r"(です|でした|でしょう|ました|ません|ましょう|ます)(?=[。．、，！？!?\s」）)\u2460-\u2473]|$|が|ね|よ|し|か)")
RE_OMOU = re.compile(r"(思う|思った|思います|思いました|思っ|感じた|感じる|感じました|感じます|感じられた)")
RE_COLLOQ = re.compile(r"(すごく|とても|めっちゃ|やっぱり|やはり|おもしろかった|面白かった|勉強になった|！)")
RE_HYPHEN_RANGE = re.compile(r"(?<![\w/.\-])(\d+)-(\d+)(?![\w/\-])")
RE_DATE_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
RE_SLASH_DATE = re.compile(r"(?<!\d)(20\d\d)/(\d{1,2})/(\d{1,2})(?!\d)")
RE_MINUS = re.compile(r"(?:^|[\s（(=,，、：:])[-ー](\d)")

def strip_quotes(s):
    return re.sub(r"「[^「」]*」|『[^『』]*』|“[^”]*”", "", s)


def check_text(b, F, opts):
    """1 ブロック分の文字の規則。"""
    t = b["text"]
    where = b["where"]
    if b["kind"] in ("code",):
        return
    for rx, name, fix in FORBIDDEN:
        m = rx.search(t)
        if m:
            F.err("char", where, f"使わない文字：{name}「{m.group(0)}」", fix)
    if b["kind"] == "ref":
        for m in RE_HYPHEN_RANGE.finditer(re.sub(r"(doi:|https?://)\S+", "", t)):
            F.warn("range-dash", where, f"頁の範囲にハイフン「{m.group(0)}」", f"en ダッシュで「{m.group(1)}–{m.group(2)}」")
        return
    for m in RE_NOSPACE.finditer(t):
        # 数式・コードの中や、年号（2026年）は対象外
        F.err("unit-space", where, f"数値と単位の間にスペースがない「{m.group(0)}」",
              f"「{m.group(1)} {m.group(2)}」と半角スペースを 1 つ")
    if RE_ZENSPACE.search(t):
        F.err("unit-space", where, "数値と単位の間が全角スペース", "半角スペース 1 つにする")
    if b["kind"] in ("p", "cap", "abstract"):
        body = strip_quotes(t)
        m = RE_DESUMASU.search(body)
        if m:
            F.err("style-dearu", where, f"です・ます調「…{m.group(0)}」", "「だ・である」調に統一する")
        m = RE_OMOU.search(body)
        if m:
            F.err("style-omou", where, f"感想の言い方「{m.group(0)}」", "根拠を添えて「…と考えられる」「…が示唆される」")
        m = RE_COLLOQ.search(body)
        if m:
            F.warn("style-colloq", where, f"口語・感想の言い方「{m.group(0)}」", "事実と根拠で書き直す")
    for m in RE_HYPHEN_RANGE.finditer(t):
        span = t[max(0, m.start() - 4):m.end() + 4]
        if RE_DATE_ISO.search(span) or "doi" in t.lower()[max(0, m.start() - 30):m.start()]:
            continue
        F.warn("range-dash", where, f"範囲にハイフン「{m.group(0)}」", f"en ダッシュで「{m.group(1)}–{m.group(2)}」")
    if b["kind"] == "p" and RE_SLASH_DATE.search(t):
        F.warn("date", where, "本文の日付がスラッシュ区切り", "本文は「2026年11月16日」、表の中は「2026-11-16」")
    if b["kind"] in ("p", "tbl", "cap") and RE_MINUS.search(t):
        F.warn("minus", where, "負号にハイフンか長音を使っている", "数式のマイナス（−）で書く")


# ---------------------------------------------------------------- パターン

NO_ABSTRACT = {"A", "B", "C", "D", "G", "H", "E2"}
SECTIONS = {
    "A": ["目的", "原理|背景", "方法", "結果", "考察", "結論|まとめ"],
    "B": ["背景|問い", "方法", "整理", "考察", "結論"],
    "C": ["はじめに", "調査地域", "方法", "結果", "考察", "結論"],
    "D": ["はじめに", "データ", "手法|モデル", "結果", "考察", "結論"],
    "E1": ["目的", "途中結果", "分かったこと|言えないこと", "相談", "今後の予定"],
    "E2": ["問いと結論", "要約", "コメント", "議論"],
    "F": ["序論", "結果", "考察", "結論", "謝辞"],
    "G": ["序論|はじめに", "反論", "結論|おわりに"],
    "H": [],
}
NEEDS_REFS = {"A", "B", "C", "D", "F", "G"}
UNNUMBERED = re.compile(r"^(参考文献|引用文献|付録|謝辞)")
RE_NUM_HEAD = re.compile(r"^\s*(\d+(?:\.\d+)*)[\s\u3000.．]")


def check_structure(blocks, F, opts):
    pat = (opts.pattern or "").upper()
    heads = [b for b in blocks if b["kind"] == "h"]
    # 見出しの階層
    for h in heads:
        if h["level"] > 3:
            F.err("heading-depth", h["where"], f"見出しが {h['level']} 階層目「{short(h['text'])}」", "章・節・項の 3 階層までにする")
        if UNNUMBERED.match(re.sub(RE_NUM_HEAD, "", h["text"]).strip()) and (RE_NUM_HEAD.match(h["text"]) or h.get("autonum")):
            F.err("heading-unnumbered", h["where"], f"「{short(h['text'])}」に番号が付いている", "参考文献・付録・謝辞は番号なし")
    # 空の章
    for i, b in enumerate(blocks[:-1]):
        nxt = blocks[i + 1]
        if b["kind"] == "h" and nxt["kind"] == "h" and nxt["level"] <= b["level"]:
            F.warn("empty-section", b["where"], f"中身のない見出し「{short(b['text'])}」", "書くことがなければ章を作らない")
    # 要旨
    has_abs = any(b["kind"] == "abstract" for b in blocks) or any(re.match(r"^(要旨|要約|Abstract)\s*$", b["text"].strip()) for b in blocks if b["kind"] in ("h", "p", "title"))
    if pat in NO_ABSTRACT and has_abs and not opts.abstract:
        F.err("abstract", "文書", f"パターン {pat} に要旨が付いている", "授業のレポートには付けない。指示があるときだけ --abstract")
    if pat in ("F",) and not has_abs:
        F.err("abstract", "文書", "卒業論文（F）に要旨がない", "和文要旨（と英文要旨）を付ける")
    if pat == "E1" and not any(re.search(r"要約", b["text"]) for b in blocks[:12]):
        F.err("abstract", "文書", "E1 の冒頭に「要約（3 行）」がない", "1 行目 目的、2 行目 分かったこと、3 行目 次にすること")
    # 章立て
    if pat == "H":
        heads_h = [h for h in heads if not UNNUMBERED.match(h["text"].strip())]
        if heads_h:
            heads = heads_h
            F.warn("pattern-H", heads[0]["where"], "小レポート（H）に章見出しがある", "章立てせず段落で組む")
    elif pat in SECTIONS:
        names = [re.sub(RE_NUM_HEAD, "", h["text"]).strip() for h in heads]
        pos = []
        for need in SECTIONS[pat]:
            idx = next((i for i, n in enumerate(names) if re.search(need, n)), None)
            if idx is None:
                F.err("pattern-section", "文書", f"パターン {pat} の必須の章「{need.replace('|', '／')}」が見当たらない", f"patterns/ の骨子（{pat}）の章を置く")
            else:
                pos.append((idx, need))
        if [p[0] for p in pos] != sorted(p[0] for p in pos):
            F.err("pattern-order", "文書", f"章の順番が骨子と違う（{' → '.join(names)}）", "目的 → 方法 → 結果 → 考察 → 結論 の順は変えない")
        if pat == "D" and not any(re.search(r"付録|再現", n) for n in names):
            F.err("pattern-section", "文書", "データ解析（D）に「付録　再現情報」がない", "データの版・ソフトの版・パラメータ・コードの所在を書く")
        if pat == "G":
            body = [h for h in heads if h["level"] == 1 and not UNNUMBERED.match(re.sub(RE_NUM_HEAD, "", h["text"]).strip())]
            if len(body) < 4:
                F.warn("pattern-G", "文書", "論述（G）の本論の章が少ない", "序論・根拠の章 2–3・反論への応答・結論")
    # 参考文献
    has_refs = any(b["kind"] == "ref" for b in blocks) or any(re.match(r"^(参考文献|引用文献)", b["text"].strip()) for b in heads)
    if pat in NEEDS_REFS and not has_refs:
        F.err("refs-missing", "文書", f"パターン {pat} に参考文献がない", "本文で引いた文献を番号順に並べる")
    # 表題・頭書き
    if pat in ("A", "B", "C", "D", "G", "H", "E1", "E2"):
        head_text = " ".join(b["text"] for b in blocks[:8])
        if not re.search(r"\d{2}[A-Za-z0-9]{3,}|学籍番号", head_text):
            F.warn("titleblock", "1 頁目の頭", "学籍番号が見当たらない", "頭書き（右上）か簡易ヘッダーに学籍番号・氏名")
        if pat == "H" and not re.search(r"第\s*\d+\s*回", head_text):
            F.warn("titleblock", "1 頁目の頭", "小レポート（H）に「第○回」がない", "科目名　第○回｜学籍番号　氏名")


# ---------------------------------------------------------------- 引用・図表

RE_CITE = re.compile(r"\[(\d+(?:\s*[,，–\-]\s*\d+)*)\]")

def expand_cite(s):
    out = []
    for part in re.split(r"[,，]", s):
        part = part.strip()
        m = re.match(r"(\d+)\s*[–\-]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.extend(range(a, b + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


def check_citations(blocks, F, opts):
    order, seen = [], set()
    for b in blocks:
        if b["kind"] in ("p", "cap", "tbl", "abstract"):
            for m in RE_CITE.finditer(b["text"]):
                for n in expand_cite(m.group(1)):
                    if n not in seen:
                        seen.add(n)
                        order.append((n, b["where"]))
                if b["kind"] == "abstract":
                    F.err("abstract-cite", b["where"], "要旨の中に引用番号がある", "要旨に [n]・図表番号を書かない")
    refs = []
    for b in blocks:
        if b["kind"] == "ref":
            m = re.match(r"^\s*\[(\d+)\]", b["text"])
            if m:
                refs.append((int(m.group(1)), b))
            elif b["text"].strip():
                refs.append((None, b))
    if not refs and not order:
        return
    nums = [n for n, _ in refs if n is not None]
    if any(n is None for n, _ in refs) and not nums:
        F.err("refs-format", "参考文献", "参考文献に [n] の番号がない", "本文に出てくる順に [1] [2] … を付ける")
    expected = 1
    for n, where in order:
        if n != expected:
            F.err("cite-order", where, f"引用番号が出てくる順になっていない（[{n}] が {expected} 番目）", "本文に出てくる順に振り直す")
            break
        expected += 1
    for n, where in order:
        if nums and n not in nums:
            F.err("cite-missing", where, f"[{n}] が参考文献の一覧にない", "一覧に加えるか、引用を外す")
    for n in nums:
        if n not in seen:
            F.err("cite-unused", "参考文献", f"[{n}] が本文で引かれていない", "引いていない文献は載せない")
    if nums and nums != sorted(nums):
        F.err("refs-order", "参考文献", "一覧の番号順が乱れている", "番号順に並べる")
    for n, b in refs:
        t = b["text"]
        if n is None:
            continue
        if not re.search(r"（(\d{4}[a-z]?|n\.d\.)）|\((\d{4}[a-z]?|n\.d\.)\)", t):
            F.warn("refs-format", b["where"], f"[{n}] に（年）がない", "著者（年）題名．誌名，巻（号），頁．doi:…")
        if re.search(r"https?://", t) and "閲覧日" not in t:
            F.err("refs-web", b["where"], f"[{n}] の Web 資料に閲覧日がない", "URL（最終閲覧日：2026年11月16日）")
        auth = re.split(r"（|\(", t[len(f'[{n}]'):], maxsplit=1)[0]
        if "ほか" not in auth and "et al" not in auth and auth.count("・") >= 5:
            F.err("refs-authors", b["where"], f"[{n}] の著者が 6 名以上なのに全員を書いている", "最初の 3 名＋「ほか」（欧文は et al.）")


RE_CAP = re.compile(r"^\s*(図|表|Fig\.?|Table)\s*([0-9#]+)?")

def check_figures(blocks, F, opts):
    caps = {"図": [], "表": []}
    body = " ".join(b["text"] for b in blocks if b["kind"] in ("p",))
    for i, b in enumerate(blocks):
        if b["kind"] == "tbl":
            prev = next((x for x in reversed(blocks[:i]) if x["text"].strip() or x["kind"] in ("fig", "tbl")), None)
            nxt = next((x for x in blocks[i + 1:] if x["text"].strip() or x["kind"] in ("fig", "tbl")), None)
            if prev is not None and prev["kind"] == "cap" and prev["text"].lstrip().startswith("表"):
                pass
            elif nxt is not None and nxt["kind"] == "cap" and nxt["text"].lstrip().startswith("表"):
                F.err("caption-pos", nxt["where"], "表の説明が表の下にある", "表の説明は表の上")
            elif not b.get("layout"):
                F.err("caption-missing", b["where"], "表に「表 n」の説明がない", "表の上に番号付きの説明")
        if b["kind"] == "fig":
            nxt = next((x for x in blocks[i + 1:] if x["text"].strip() or x["kind"] in ("fig", "tbl")), None)
            prev = next((x for x in reversed(blocks[:i]) if x["text"].strip() or x["kind"] in ("fig", "tbl")), None)
            if nxt is not None and nxt["kind"] == "cap" and nxt["text"].lstrip().startswith("図"):
                pass
            elif prev is not None and prev["kind"] == "cap" and prev["text"].lstrip().startswith("図"):
                F.err("caption-pos", prev["where"], "図の説明が図の上にある", "図の説明は図の下")
            else:
                F.err("caption-missing", b["where"], "図に「図 n」の説明がない", "図の下に番号付きの説明")
        if b["kind"] == "cap":
            m = RE_CAP.match(b["text"])
            if m and m.group(1) in caps:
                num = (m.group(2) or "").lstrip("#") or None
                caps[m.group(1)].append((num, b))
    for kind, lst in caps.items():
        for k, (num, b) in enumerate(lst, 1):
            n = str(k) if num is None else num
            if num is not None and num != str(k):
                F.err("caption-number", b["where"], f"{kind}の番号が連番でない（{kind} {num}）", "文書を通して 1 から連番")
            if not re.search(kind + r"\s*" + re.escape(n) + r"(?!\d)", body):
                F.err("caption-ref", b["where"], f"{kind} {n} が本文で引かれていない", f"本文で「{kind} {n} に示す」と引く")


def check_count(blocks, F, opts):
    # 本文＝表題・頭書き・参考文献・総文字数の行を除いたすべて（見出し・図表の説明・表の中身を含む）。
    # Word で 1 つ目の見出し（なければ本文の 1 段落目）から参考文献の前までを選んで「文字カウント」するのと同じ。
    body = "".join(b["text"] for b in blocks if b["kind"] in ("p", "abstract", "cap", "tbl", "note")
                   or (b["kind"] == "h" and not UNNUMBERED.match(b["text"].strip().lstrip("#").strip())))
    body = body.replace("#", "1")
    n = len(re.sub(r"\s", "", body))
    stated = None
    for b in blocks:
        m = re.search(r"総文字数[：:]\s*([\d,]+)\s*字", b["text"])
        if m:
            stated = int(m.group(1).replace(",", ""))
    if stated is not None and abs(stated - n) > max(20, n * 0.03):
        F.warn("count-stated", "総文字数", f"書いてある総文字数 {stated} 字と、本文の実際 {n} 字（目安）がずれている",
               "Word の「文字カウント」（スペースを含めない）で本文だけを数え直す")
    if opts.chars:
        lo, hi = opts.chars * 0.9, opts.chars * 1.1
        if not (lo <= n <= hi):
            F.err("count", "文書", f"本文が約 {n} 字で、指定 {opts.chars} 字の ±10%（{int(lo)}–{int(hi)} 字）を外れている", "指定の ±10% に収める")
    return n


def check_residue(blocks, F):
    pat = re.compile(r"（(氏名|学籍番号|講義名|雑誌名|論文の題名|DOI|設問 1 への解答)）|著者姓|ダミーデータ|（目的への答え|（実際に行った手順|（機器名")
    for b in blocks:
        m = pat.search(b["text"])
        if m:
            F.err("template-residue", b["where"], f"テンプレートの文字が残っている「{m.group(0)}」", "自分の内容に置き換えるか消す")


def check_filename(path, F, opts):
    if opts.no_filename:
        return
    name = os.path.basename(path)
    if not re.fullmatch(r"[a-z0-9_.\-]+", name):
        F.err("filename", name, "ファイル名に使えない文字（日本語・大文字・空白など）", "半角の英小文字・数字・ハイフン・アンダースコアだけ")
    if len(name) > 64:
        F.err("filename", name, "ファイル名が 64 文字を超える", "短くする")
    if os.path.splitext(name)[1].lower() == ".pdf" and not re.fullmatch(r"[a-z0-9]+_[a-z]+_[a-z0-9\-]+_\d{8}\.pdf", name):
        F.warn("filename", name, "提出用の形になっていない", "学籍番号_姓_課題名_YYYYMMDD.pdf（例：24xx000_yamada_water-quality_20261116.pdf）")


# ---------------------------------------------------------------- docx

def wattr(el, name):
    return el.get(W + name) if el is not None else None


def para_text(p):
    out = []
    in_instr = False
    for el in p.iter():
        tag = el.tag
        if tag == W + "t" or tag == M + "t":
            out.append(el.text or "")
        elif tag == W + "tab":
            out.append("\t")
        elif tag in (W + "br", W + "cr"):
            out.append("\n")
        elif tag == W + "instrText":
            if re.match(r"\s*SEQ\b", el.text or ""):
                out.append("#")
        elif tag == W + "fldSimple":
            if re.match(r"\s*SEQ\b", wattr(el, "instr") or ""):
                out.append("#")
    return "".join(out)


def load_docx(path, F, opts):
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    doc = ET.fromstring(z.read("word/document.xml"))
    styles = ET.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in names else None

    # スタイル表
    st = {}
    if styles is not None:
        for s in styles.findall(W + "style"):
            sid = wattr(s, "styleId")
            nm = s.find(W + "name")
            ppr = s.find(W + "pPr")
            rpr = s.find(W + "rPr")
            based = s.find(W + "basedOn")
            st[sid] = {
                "name": (wattr(nm, "val") or sid).lower(),
                "type": wattr(s, "type"),
                "based": wattr(based, "val"),
                "pPr": ppr, "rPr": rpr, "el": s,
                "numbered": ppr is not None and ppr.find(W + "numPr") is not None,
            }

    def style_chain(sid):
        seen = []
        while sid and sid in st and sid not in seen:
            seen.append(sid)
            sid = st[sid]["based"]
        return seen

    def heading_level(sid, ppr):
        for s in style_chain(sid):
            nm = st[s]["name"]
            m = re.match(r"(heading|見出し)\s*(\d)", nm)
            if m:
                return int(m.group(2))
        ol = ppr.find(W + "outlineLvl") if ppr is not None else None
        if ol is not None and wattr(ol, "val") not in (None, "9"):
            return int(wattr(ol, "val")) + 1
        return None

    def num_of(ppr_el):
        np_ = ppr_el.find(W + "numPr") if ppr_el is not None else None
        if np_ is None:
            return None
        nid = np_.find(W + "numId")
        return wattr(nid, "val") if nid is not None else None

    def para_numbered(ppr, sid):
        n = num_of(ppr)
        if n is None:
            for s_ in style_chain(sid):
                n = num_of(st[s_]["pPr"])
                if n is not None:
                    break
        return n not in (None, "0")

    blocks = []
    used_styles = set()
    body = doc.find(W + "body")
    pi = 0
    in_refs = False
    for el in body:
        if el.tag == W + "p":
            pi += 1
            ppr = el.find(W + "pPr")
            ps = ppr.find(W + "pStyle") if ppr is not None else None
            sid = wattr(ps, "val") or "Normal"
            used_styles.add(sid)
            for r in el.iter(W + "rStyle"):
                used_styles.add(wattr(r, "val"))
            text = para_text(el)
            snames = [st[s]["name"] for s in style_chain(sid)] if sid in st else [sid.lower()]
            lvl = heading_level(sid, ppr)
            where = f"段落 {pi}「{short(text, 18)}」"
            has_fig = any(True for _ in el.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing")) or \
                      any(True for _ in el.iter(W + "pict"))
            autonum = para_numbered(ppr, sid)
            if has_fig:
                blocks.append({"kind": "fig", "level": 0, "text": "", "where": f"段落 {pi}（図）"})
                if text.strip():
                    blocks.append({"kind": "p", "level": 0, "text": text, "where": where})
                continue
            if lvl:
                kind = "h"
                clean = re.sub(RE_NUM_HEAD, "", text).strip()
                in_refs = bool(re.match(r"^(参考文献|引用文献)", clean))
            elif any(n in ("title", "表題") for n in snames):
                kind = "title"
            elif any(n in ("caption", "図表番号") for n in snames) or (RE_CAP.match(text) and "#" in text[:6]):
                kind = "cap"
            elif any("頭書き" in n or "条件" in n or "簡易ヘッダー" in n for n in snames):
                kind = "head"
            elif any("要旨" in n for n in snames):
                kind = "abstract"
            elif any("コード" in n or "code" in n for n in snames):
                kind = "code"
            elif any("総文字数" in n for n in snames):
                kind = "count"
            elif any("参考文献" in n for n in snames) or (in_refs and re.match(r"^\s*\[\d+\]", text)):
                kind = "ref"
            elif re.match(r"^\s*(参考文献|引用文献)\s*$", text):
                kind = "h"; lvl = 1; in_refs = True
            else:
                kind = "p"
                if in_refs and text.strip():
                    kind = "ref"
            blocks.append({"kind": kind, "level": lvl or 0, "text": text, "where": where, "autonum": autonum, "el": el, "sid": sid})
            # 斜体の和文
            for r in el.iter(W + "r"):
                rpr = r.find(W + "rPr")
                if rpr is not None and rpr.find(W + "i") is not None and wattr(rpr.find(W + "i"), "val") not in ("0", "false"):
                    rt = "".join(t.text or "" for t in r.iter(W + "t"))
                    if re.search(r"[\u3040-\u30FF\u4E00-\u9FFF]", rt):
                        F.err("italic-ja", where, f"日本語に斜体「{short(rt, 12)}」", "斜体は欧文の変数と学名だけ")
            # 見出しの手打ち番号
            if lvl and RE_NUM_HEAD.match(text):
                if autonum:
                    F.err("heading-num", where, "見出しの番号が自動番号と手打ちで二重になっている", "手で打った番号を消す")
                else:
                    F.warn("heading-num", where, "見出しの番号を手で打っている", "見出しスタイルの自動番号を使う")
            if kind == "cap" and "#" not in text and re.match(r"^\s*(図|表)\s*\d", text):
                F.warn("caption-manual", where, "図表番号を手で打っている", "「参考資料」→「図表番号の挿入」で入れる")
        elif el.tag == W + "tbl":
            cells = []
            for tc in el.iter(W + "tc"):
                cells.append(" ".join(para_text(p) for p in tc.iter(W + "p")))
            idx = len([b for b in blocks if b["kind"] == "tbl"]) + 1
            blocks.append({"kind": "tbl", "level": 0, "text": "　".join(cells), "where": f"表（{idx} 個目）", "el": el})

    # 脚注も文字の規則に掛ける
    for part in ("word/footnotes.xml",):
        if part in names:
            fx = ET.fromstring(z.read(part))
            for k, p in enumerate(fx.iter(W + "p"), 1):
                t = para_text(p)
                if t.strip():
                    blocks.append({"kind": "note", "level": 0, "text": t, "where": f"脚注「{short(t, 14)}」"})

    docx_layout(z, names, doc, st, used_styles, style_chain, blocks, F, opts)
    return blocks


ALLOWED_FONTS = {"noto sans jp", "noto sans mono", "cambria math"}
ALLOWED_COLORS = {"auto", "000000", "242424", "616161", "8a8a8a", "ffffff"}

def docx_layout(z, names, doc, st, used_styles, style_chain, blocks, F, opts):
    fonts = set(ALLOWED_FONTS)
    if opts.mincho:
        fonts |= {"noto serif jp", "ms 明朝", "游明朝", "yu mincho", "ms mincho"}
    if opts.font:
        fonts |= {f.lower() for f in opts.font}

    # 使われているスタイル（基になるスタイルも含む）＋既定
    chain = set()
    for s in used_styles:
        chain.update(style_chain(s))
    chain.add("Normal")

    def check_rpr(rpr, where):
        if rpr is None:
            return
        rf = rpr.find(W + "rFonts")
        if rf is not None:
            for a in ("ascii", "hAnsi", "eastAsia"):
                v = wattr(rf, a)
                if v and v.lower() not in fonts:
                    F.err("font", where, f"規定外の書体「{v}」", "Noto Sans JP（コードは Noto Sans Mono）にする")
            for a in ("asciiTheme", "eastAsiaTheme", "hAnsiTheme"):
                if wattr(rf, a) and not wattr(rf, a.replace("Theme", "")):
                    F.err("font", where, "テーマの書体（OS ごとに変わる）を使っている", "書体名 Noto Sans JP を直接指定する")
        c = rpr.find(W + "color")
        if c is not None and (wattr(c, "val") or "").lower() not in ALLOWED_COLORS:
            F.err("color", where, f"文字に色 #{wattr(c, 'val')}", "文字は黒と灰色だけ。強調は太字か語順で")
        if rpr.find(W + "highlight") is not None:
            F.err("color", where, "蛍光ペン（強調表示）", "使わない")
        sh = rpr.find(W + "shd")
        if sh is not None and (wattr(sh, "fill") or "auto").lower() not in ("auto", "ffffff"):
            F.err("shading", where, "文字に背景色", "背景色を使わない")

    styles_xml = ET.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in names else None
    if styles_xml is not None:
        dd = styles_xml.find(W + "docDefaults")
        if dd is not None:
            rpd = dd.find(f"{W}rPrDefault/{W}rPr")
            # 既定の書体が規定外でも、Normal 側で上書きされていればよい
            nrpr = st.get("Normal", {}).get("rPr")
            nrf = nrpr.find(W + "rFonts") if nrpr is not None else None
            if rpd is not None and (nrf is None or not wattr(nrf, "eastAsia")):
                check_rpr(rpd, "既定の書式")
    for sid in chain:
        if sid in st:
            check_rpr(st[sid]["rPr"], f"スタイル「{st[sid]['name']}」")
            ppr = st[sid]["pPr"]
            if ppr is not None:
                bd = ppr.find(W + "pBdr")
                if bd is not None:
                    sides = [x for x in ("top", "left", "bottom", "right") if bd.find(W + x) is not None and wattr(bd.find(W + x), "val") not in ("none", "nil")]
                    if len(sides) >= 3:
                        F.err("box", f"スタイル「{st[sid]['name']}」", "段落を枠で囲んでいる", "囲みを使わない。注記はラベルの語と字下げ")
                sh = ppr.find(W + "shd")
                if sh is not None and (wattr(sh, "fill") or "auto").lower() not in ("auto", "ffffff"):
                    F.err("shading", f"スタイル「{st[sid]['name']}」", "段落に背景色", "背景色を使わない")

    for b in blocks:
        el = b.get("el")
        if el is None or el.tag != W + "p":
            continue
        for r in el.iter(W + "r"):
            check_rpr(r.find(W + "rPr"), b["where"])
        ppr = el.find(W + "pPr")
        if ppr is not None:
            bd = ppr.find(W + "pBdr")
            if bd is not None:
                sides = [x for x in ("top", "left", "bottom", "right") if bd.find(W + x) is not None and wattr(bd.find(W + x), "val") not in ("none", "nil")]
                if len(sides) >= 3:
                    F.err("box", b["where"], "段落を枠で囲んでいる", "囲みを使わない。注記はラベルの語と字下げ")
            sh = ppr.find(W + "shd")
            if sh is not None and (wattr(sh, "fill") or "auto").lower() not in ("auto", "ffffff"):
                F.err("shading", b["where"], "段落に背景色", "背景色を使わない")

    # 表：縦罫・背景色・三線表
    for b in blocks:
        el = b.get("el")
        if el is None or el.tag != W + "tbl":
            continue
        tpr = el.find(W + "tblPr")
        ts = tpr.find(W + "tblStyle") if tpr is not None else None
        style_borders = None
        if ts is not None and wattr(ts, "val") in st:
            stp = st[wattr(ts, "val")]["el"].find(W + "tblPr")
            style_borders = stp.find(W + "tblBorders") if stp is not None else None
        borders = [x for x in [tpr.find(W + "tblBorders") if tpr is not None else None, style_borders] if x is not None]
        vert = False
        for bd in borders[:1] or []:
            for side in ("left", "right", "insideV", "start", "end"):
                e = bd.find(W + side)
                if e is not None and wattr(e, "val") not in ("none", "nil"):
                    vert = True
        for tc in el.iter(W + "tcBorders"):
            for side in ("left", "right", "start", "end"):
                e = tc.find(W + side)
                if e is not None and wattr(e, "val") not in ("none", "nil"):
                    vert = True
        if not borders and ts is not None and "grid" in (wattr(ts, "val") or "").lower():
            vert = True
        if vert:
            F.err("table-rule", b["where"], "表に縦罫がある", "三線表：上下に 1.5 pt、見出し行の下に 0.75 pt、縦罫なし")
        rows = el.findall(W + "tr")
        if len(rows) > 1:
            kept = all(any(pp.find(f"{W}pPr/{W}keepNext") is not None for pp in tr.iter(W + "p")) for tr in rows[:-1])
            if not kept:
                F.warn("table-split", b["where"], "表が頁をまたぐおそれ（行に「次の段落と分離しない」がない）",
                       "最後の行以外のセルの段落に keepNext（python-docx は paragraph_format.keep_with_next = True）")
        for shd in el.iter(W + "shd"):
            if (wattr(shd, "fill") or "auto").lower() not in ("auto", "ffffff"):
                F.err("shading", b["where"], "表のセルに背景色", "背景色を使わない")
                break
        for r in el.iter(W + "r"):
            check_rpr(r.find(W + "rPr"), b["where"])

    # 版面
    sect = doc.find(f"{W}body/{W}sectPr")
    if sect is not None:
        pg = sect.find(W + "pgSz")
        if pg is not None:
            w, h = int(wattr(pg, "w") or 0), int(wattr(pg, "h") or 0)
            if not (abs(w - 11906) <= 20 and abs(h - 16838) <= 20):
                F.err("page-size", "ページ設定", f"用紙が A4 縦でない（{w}×{h} twip）", "A4 縦（210×297 mm）")
        grid = sect.find(W + "docGrid")
        grid_mode = grid is not None and wattr(grid, "type") in ("lines", "linesAndChars", "snapToChars")
        mar = sect.find(W + "pgMar")
        if mar is not None and not grid_mode and not opts.grid:
            for side in ("top", "bottom", "left", "right"):
                v = int(wattr(mar, side) or 0)
                if abs(v - 1417) > 30:
                    F.err("margin", "ページ設定", f"余白（{side}）が {v / 56.7:.1f} mm", "上下左右 25 mm（指定があれば指定どおり）")
                    break
        ftr = [r for r in sect.findall(W + "footerReference")]
        has_page = False
        for fr in ftr:
            rid = fr.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            rels = z.read("word/_rels/document.xml.rels").decode("utf-8")
            m = re.search(r'Id="%s"[^>]*Target="([^"]+)"' % rid, rels) or re.search(r'Target="([^"]+)"[^>]*Id="%s"' % rid, rels)
            if m and "word/" + m.group(1) in names:
                fx = z.read("word/" + m.group(1)).decode("utf-8")
                if re.search(r"PAGE", fx):
                    has_page = True
        if not has_page:
            F.err("page-number", "フッター", "頁番号がない", "フッター中央に「- 1 -」の形で頁番号")
        # 行送り
        normal = st.get("Normal", {}).get("pPr")
        sp = normal.find(W + "spacing") if normal is not None else None
        if (sp is None or wattr(sp, "lineRule") is None) and styles_xml is not None:
            sp = styles_xml.find(f"{W}docDefaults/{W}pPrDefault/{W}pPr/{W}spacing")
        rule = wattr(sp, "lineRule") if sp is not None else None
        if grid_mode or opts.grid:
            if rule == "exact":
                F.warn("line-spacing", "標準スタイル", "行数を指定しているのに行送りが固定値", "行数を指定したときは標準の行間を「1 行」に戻す")
        else:
            if rule != "exact":
                F.err("line-spacing", "標準スタイル", "本文の行送りが固定値でない", "固定値 19.5 pt（指定で行数を決めたときは --grid）")
            elif sp is not None and abs(int(wattr(sp, "line") or 0) - 390) > 10:
                F.warn("line-spacing", "標準スタイル", f"本文の行送りが {int(wattr(sp, 'line')) / 20} pt", "固定値 19.5 pt")
        # 本文の大きさ
        nrpr = st.get("Normal", {}).get("rPr")
        sz = nrpr.find(W + "sz") if nrpr is not None else None
        if sz is None and styles_xml is not None:
            sz = styles_xml.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr/{W}sz")
        if sz is not None and wattr(sz, "val") != "21":
            F.warn("font-size", "標準スタイル", f"本文が {int(wattr(sz, 'val')) / 2} pt", "10.5 pt")

    # 変更履歴・コメント・画像の形式
    dx = z.read("word/document.xml").decode("utf-8")
    if re.search(r"<w:(ins|del) ", dx):
        F.err("track-changes", "文書", "変更履歴が残っている", "すべて承諾または削除する")
    if "word/comments.xml" in names and re.search(r"<w:comment ", z.read("word/comments.xml").decode("utf-8")):
        F.err("comments", "文書", "コメントが残っている", "削除する")
    for n in names:
        if n.startswith("word/media/") and os.path.splitext(n)[1].lower() in (".emf", ".wmf", ".webp", ".heic", ".heif"):
            F.err("image-format", n, f"使わない画像形式 {os.path.splitext(n)[1]}", "グラフは SVG、写真は JPEG、画面は PNG")
    # 連続した空段落（改行で位置合わせ）
    run = 0
    for b in blocks:
        if b["kind"] == "p" and not b["text"].strip():
            run += 1
            if run == 2:
                F.warn("blank-lines", b["where"], "空の段落が続いている", "改行を重ねず、段落間隔か改ページで")
        else:
            run = 0
    if re.search(r"(?<!\S)[ \u3000]{3,}\S", "".join(b["text"] for b in blocks if b["kind"] == "p")):
        F.warn("space-align", "本文", "スペースを重ねて位置を合わせている", "タブか段落の設定で")
    # 文書情報
    if "docProps/core.xml" in names:
        core = z.read("docProps/core.xml").decode("utf-8")
        title = re.search(r"<dc:title>(.*?)</dc:title>", core)
        creator = re.search(r"<dc:creator>(.*?)</dc:creator>", core)
        if not title or not title.group(1).strip() or "テンプレート" in title.group(1):
            F.warn("properties", "文書のプロパティ", "タイトルが空かテンプレートのまま", "表題を入れる（PDF のタイトルになる）")
        if not creator or creator.group(1).strip() in ("", "RS1", "python-docx", "Un-named"):
            F.warn("properties", "文書のプロパティ", "作成者が空かテンプレートのまま", "氏名を入れる")


# ---------------------------------------------------------------- tex

def load_tex(path, F, opts):
    src = open(path, encoding="utf-8").read()
    lines = src.split("\n")
    code = "\n".join(re.sub(r"(?<!\\)%.*$", "", l) for l in lines)
    if "\\documentclass" in code:
        dc = re.search(r"\\documentclass(\[[^\]]*\])?\{([^}]+)\}", code, re.S)
        if dc and dc.group(2) != "jlreq" and not opts.tex_class:
            F.err("tex-class", "\\documentclass", f"クラスが {dc.group(2)}", "jlreq（学科・学会の指定クラスがあれば --tex-class）")
        if dc and "lualatex" not in (dc.group(1) or ""):
            F.warn("tex-class", "\\documentclass", "lualatex オプションがない", "LuaLaTeX で組む")
        if not re.search(r"\\usepackage(\[[^\]]*\])?\{[^}]*\brs1\b", code):
            F.err("tex-rs1", "プリアンブル", "\\usepackage{rs1} がない", "rs1.sty を読み込む")
        if re.search(r"\\usepackage(\[[^\]]*\])?\{[^}]*geometry", code):
            F.err("tex-geometry", "プリアンブル", "geometry を使っている", "版面は jlreq のクラスオプションで指定")
        if "\\DocumentMetadata" not in code:
            F.warn("tex-pdfa", "1 行目", "\\DocumentMetadata がない", "\\DocumentMetadata{pdfstandard=a-2b, lang=ja-JP}")
        if re.search(r"pdfauthor=\{?（氏名）", code):
            (F.err if not opts.template else F.warn)("template-residue", "\\hypersetup", "pdfauthor がテンプレートのまま", "氏名を入れる")
    for i, l in enumerate(code.split("\n"), 1):
        loc = f"{i} 行目"
        if re.search(r"\\(paragraph|subparagraph)\b", l):
            F.err("heading-depth", loc, "\\paragraph 以下の見出し", "\\subsubsection（項）まで")
        m = re.search(r"\\begin\{(tabular\*?|tabularx|longtable)\}(\{[^}]*\})?\{([^}]*)\}", l)
        if m and "|" in m.group(3):
            F.err("table-rule", loc, "表に縦罫（|）", "booktabs の三線表。縦罫なし")
        if "\\hline" in l:
            F.err("table-rule", loc, "\\hline", "\\toprule・\\midrule・\\bottomrule")
        if re.search(r"\\begin\{(figure|table)\}\[H\]", l):
            F.warn("tex-float", loc, "[H] で位置を固定", "[htbp]")
        m = re.search(r"\\(textcolor|color)\{([^}]+)\}", l)
        if m and not m.group(2).startswith("rs1ink") and not m.group(2).startswith("rs1line"):
            F.err("color", loc, f"色付きの文字（{m.group(2)}）", "強調は太字か語順で")
        if re.search(r"\\nocite\{\*\}", l):
            (F.err if not opts.template else F.warn)("template-residue", loc, "\\nocite{*} が残っている", "見本用の行なので消す（引いていない文献が載る）")
        if re.search(r"(\\vspace\{[^}]*\}\s*){2,}|(\\\\\s*){3,}", l):
            F.warn("tex-spacing", loc, "\\vspace か \\\\ を重ねている", "余白は rs1.sty に任せる")
        if re.search(r"\\(textit|emph|itshape)\{?[^}]*[\u3040-\u30FF\u4E00-\u9FFF]", l):
            F.err("italic-ja", loc, "日本語に斜体", "強調は太字か語順で")
        if re.search(r"\\section\{(参考文献|付録|謝辞)", l):
            F.err("heading-unnumbered", loc, "参考文献・付録・謝辞に番号", "\\section* か \\printbibliography[title=参考文献]")
    # 図表の説明の位置
    for env, first in (("table", "caption"), ("figure", "graphic")):
        for m in re.finditer(r"\\begin\{%s\*?\}(.*?)\\end\{%s\*?\}" % (env, env), code, re.S):
            body = m.group(1)
            ci = body.find("\\caption")
            gi = body.find("\\begin{tabular") if env == "table" else max(body.find("\\includegraphics"), body.find("\\parbox"))
            line = code[:m.start()].count("\n") + 1
            if ci < 0:
                F.err("caption-missing", f"{line} 行目", f"{env} に \\caption がない", "番号付きの説明を付ける")
            elif gi >= 0 and ((env == "table" and ci > gi) or (env == "figure" and ci < gi)):
                F.err("caption-pos", f"{line} 行目", "表の説明は上、図の説明は下", "\\caption の位置を直す")

    # 本文を文字の規則用に取り出す
    m = re.search(r"\\begin\{document\}(.*)\\end\{document\}", code, re.S)
    bodytex = m.group(1) if m else code
    blocks = []
    pre = code[:m.start()] if m else ""
    for cmd in ("course", "student", "submitted", "conditions"):
        mm = re.search(r"\\%s\{(.*?)\}\s*$" % cmd, pre, re.M | re.S)
        if mm:
            blocks.append({"kind": "head", "level": 0, "text": tex_plain(mm.group(1)), "where": f"\\{cmd}"})
    line_of = lambda pos: (code[:m.start()].count("\n") if m else 0) + bodytex[:pos].count("\n") + 1
    pos = 0
    for mm in re.finditer(r"\\(section|subsection|subsubsection)(\*?)\{([^}]*)\}|\\begin\{rsabstract\}(.*?)\\end\{rsabstract\}|\\caption\{((?:[^{}]|\{[^{}]*\})*)\}|\\begin\{(tabular)\}(.*?)\\end\{tabular\}|\\printbibliography", bodytex, re.S):
        chunk = bodytex[pos:mm.start()]
        for para in re.split(r"\n\s*\n", chunk):
            t = tex_plain(para)
            if t.strip():
                blocks.append({"kind": "p", "level": 0, "text": t, "where": f"{line_of(pos)} 行目付近「{short(t, 14)}」"})
        g = mm.group(0)
        if mm.group(1):
            lvl = {"section": 1, "subsection": 2, "subsubsection": 3}[mm.group(1)]
            blocks.append({"kind": "h", "level": lvl, "text": mm.group(3), "where": f"{line_of(mm.start())} 行目", "autonum": not mm.group(2)})
        elif mm.group(4) is not None:
            blocks.append({"kind": "abstract", "level": 0, "text": tex_plain(mm.group(4)), "where": f"{line_of(mm.start())} 行目（要旨）"})
        elif mm.group(5) is not None:
            kind = "表" if bodytex.rfind("\\begin{table", 0, mm.start()) > bodytex.rfind("\\begin{figure", 0, mm.start()) else "図"
            blocks.append({"kind": "cap", "level": 0, "text": kind + " # " + tex_plain(mm.group(5)), "where": f"{line_of(mm.start())} 行目（説明）"})
        elif mm.group(6):
            blocks.append({"kind": "tbl", "level": 0, "text": tex_plain(mm.group(7)), "where": f"{line_of(mm.start())} 行目（表）"})
        else:
            blocks.append({"kind": "h", "level": 1, "text": "参考文献", "where": f"{line_of(mm.start())} 行目"})
        pos = mm.end()
    for para in re.split(r"\n\s*\n", bodytex[pos:]):
        t = tex_plain(para)
        if t.strip():
            blocks.append({"kind": "p", "level": 0, "text": t, "where": f"{line_of(pos)} 行目付近「{short(t, 14)}」"})
    # tex の図表番号は \ref で引くので、\label と \ref の対応を見る
    labels = set(re.findall(r"\\label\{((?:fig|tab|eq):[^}]+)\}", bodytex))
    refs = set(re.findall(r"\\(?:ref|eqref|autoref|cref)\{([^}]+)\}", bodytex))
    for lb in sorted(labels - refs):
        F.err("caption-ref", lb, f"{lb} が本文で引かれていない", "表~\\ref{…}・図~\\ref{…}・式~\\eqref{…} で引く")
    for rf in sorted(refs - labels):
        F.err("caption-ref", rf, f"\\ref{{{rf}}} の先がない", "\\label を確かめる")
    for b in blocks:
        if b["kind"] in ("p",) and re.search(r"\\(?:ref|eqref)\{", b["text"]):
            pass
    return blocks


def tex_plain(s):
    s = re.sub(r"\\(qty|SI)\{([^}]*)\}\{([^}]*)\}", r"\2 \3", s)
    s = re.sub(r"\\(si|unit)\{([^}]*)\}", r"\2", s)
    s = re.sub(r"\\(ref|eqref|label|cite|autoref|cref)\{[^}]*\}", "#", s)
    s = re.sub(r"\$[^$]*\$", "x", s)
    s = re.sub(r"\\begin\{equation\*?\}.*?\\end\{equation\*?\}", "", s, flags=re.S)
    s = re.sub(r"\\(textsuperscript|textsubscript|textbf|texttt|mbox|ce)\{([^}]*)\}", r"\2", s)
    s = re.sub(r"\\(rsnote|rsassume|rscaution|rsopen)\{", "", s)
    s = re.sub(r"\\(parbox|makebox|framebox|rule|hspace|vspace|includegraphics)\*?(\[[^\]]*\])*(\{[\d.]+\s*(mm|cm|pt|zw|em|ex)\})*", " ", s)
    s = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])*", " ", s)
    s = s.replace("~", " ").replace("{", "").replace("}", "").replace("\\%", "%").replace("\\\\", "\n").replace("&", "　")
    return re.sub(r"[ \t]+", " ", s).strip()


# ---------------------------------------------------------------- md / txt

def load_text(path, F, opts, text=None):
    if text is None:
        text = open(path, encoding="utf-8-sig").read()
    blocks = []
    in_refs = False
    in_code = False
    tbl = []
    for i, line in enumerate(text.split("\n"), 1):
        loc = f"{i} 行目"
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            blocks.append({"kind": "code", "level": 0, "text": line, "where": loc})
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            tbl.append(line)
            if re.fullmatch(r"\s*\|[\s\-:|]+\|\s*", line):
                continue
            if len(tbl) == 1:
                blocks.append({"kind": "tbl", "level": 0, "text": "", "where": loc})
            blocks[-1]["text"] += " " + line.replace("|", " ")
            continue
        tbl = []
        if not line.strip():
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        num = RE_NUM_HEAD.match(line)
        if m:
            lvl = len(m.group(1))
            t = m.group(2).strip()
            # 表題（# 1 つで番号のないもの）は見出しに数えない
            if lvl == 1 and not RE_NUM_HEAD.match(t) and not UNNUMBERED.match(t) and not blocks_have_heading(blocks):
                blocks.append({"kind": "title", "level": 0, "text": t, "where": loc})
                continue
            if RE_NUM_HEAD.match(t):
                lvl = len(RE_NUM_HEAD.match(t).group(1).split("."))
            elif not UNNUMBERED.match(t) and lvl > 1:
                lvl = lvl - 1 if any(b["kind"] == "title" for b in blocks) else lvl
            in_refs = bool(re.match(r"^(参考文献|引用文献)", t))
            blocks.append({"kind": "h", "level": lvl, "text": t, "where": loc})
        elif num and len(line.strip()) <= 40 and not re.search(r"[。．]$", line.strip()) and re.match(r"^\s*\d+(?:\.\d+)*[\u3000 ]+\S", line):
            lvl = len(num.group(1).split("."))
            blocks.append({"kind": "h", "level": lvl, "text": line.strip(), "where": loc})
            in_refs = False
        elif re.match(r"^\s*(参考文献|引用文献)\s*$", line):
            in_refs = True
            blocks.append({"kind": "h", "level": 1, "text": line.strip(), "where": loc})
        elif re.match(r"^\s*(付録|謝辞)", line) and len(line.strip()) <= 30:
            in_refs = False
            blocks.append({"kind": "h", "level": 1, "text": line.strip(), "where": loc})
        elif re.match(r"^\s*!\[", line):
            blocks.append({"kind": "fig", "level": 0, "text": "", "where": loc})
        elif RE_CAP.match(line) and re.match(r"^\s*(図|表)\s*\d+[\u3000 ]", line) and len(line) < 120:
            blocks.append({"kind": "cap", "level": 0, "text": line.strip(), "where": loc})
        elif in_refs:
            blocks.append({"kind": "ref", "level": 0, "text": line.strip(), "where": f"{loc}（参考文献）"})
        elif re.match(r"^\s*(要旨|要約)\s*[:：]?\s*$", line.replace("#", "")):
            blocks.append({"kind": "abstract", "level": 0, "text": line, "where": loc})
        elif re.search(r"総文字数", line):
            blocks.append({"kind": "count", "level": 0, "text": line, "where": loc})
        elif not any(b["kind"] in ("h", "p") for b in blocks) and len(line) < 60 and not re.search(r"。$", line):
            blocks.append({"kind": "head", "level": 0, "text": line.strip(), "where": loc})
        else:
            blocks.append({"kind": "p", "level": 0, "text": line, "where": f"{loc}「{short(line, 14)}」"})
    return blocks


def blocks_have_heading(blocks):
    return any(b["kind"] in ("h", "title") for b in blocks)


# ---------------------------------------------------------------- pdf

def load_pdf(path, F, opts):
    for tool in ("pdffonts", "pdftotext", "pdfinfo"):
        if not shutil.which(tool):
            F.warn("pdf-tools", "環境", f"{tool} が無いので PDF の一部を確かめられない", "poppler-utils を入れる")
            return []
    fonts = subprocess.run(["pdffonts", path], capture_output=True, text=True).stdout.splitlines()[2:]
    ok = ("notosansjp", "notosans-", "notosansmono", "haranoaji", "latinmodernmath", "lmroman", "lmmono", "lmmath", "cambriamath", "cambria-math", "notoserifjp", "lmsans", "cmex", "cmsy", "cmmi", "cmr")
    if opts.mincho:
        ok += ("mincho", "ms-mincho", "yumincho")
    for l in fonts:
        cols = l.split()
        if not cols:
            continue
        name = cols[0].split("+")[-1].lower().replace(" ", "")
        if not any(name.startswith(o) for o in ok):
            F.err("font", "PDF の書体", f"規定外の書体 {cols[0]}", "Noto Sans JP／原ノ味角ゴシックと数式の書体だけ")
        emb = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s", l)
        if emb and emb.group(1) == "no":
            F.err("font-embed", "PDF の書体", f"{cols[0]} が埋め込まれていない", "すべて埋め込む")
    info = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    m = re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", info)
    if m and not (abs(float(m.group(1)) - 595.3) < 3 and abs(float(m.group(2)) - 841.9) < 3):
        F.err("page-size", "PDF", f"用紙が A4 縦でない（{m.group(1)}×{m.group(2)} pt）", "A4 縦")
    t = re.search(r"^Title:\s*(.*)$", info, re.M)
    if not t or not t.group(1).strip():
        F.warn("properties", "PDF", "文書のタイトルが空", "表題を入れる")
    if re.search(r"^Encrypted:\s*yes", info, re.M):
        F.err("pdf-protect", "PDF", "パスワード・制限がかかっている", "保護をかけない")
    txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
    blocks = load_text(None, F, opts, text=txt)
    return blocks


# ---------------------------------------------------------------- 本体

def run(path, opts):
    F = Findings()
    ext = os.path.splitext(path)[1].lower()
    if not os.path.isfile(path):
        return None, "ファイルが無い"
    try:
        if ext == ".docx":
            blocks = load_docx(path, F, opts)
        elif ext == ".tex":
            blocks = load_tex(path, F, opts)
        elif ext in (".md", ".txt", ".markdown"):
            blocks = load_text(path, F, opts)
        elif ext == ".pdf":
            blocks = load_pdf(path, F, opts)
        else:
            raise ValueError(f"対応していない形式：{ext}")
    except (zipfile.BadZipFile, KeyError, ET.ParseError, UnicodeDecodeError, ValueError, FileNotFoundError) as e:
        return None, str(e)
    for b in blocks:
        check_text(b, F, opts)
    if not opts.template:
        check_residue(blocks, F)
    if ext != ".pdf":
        check_structure(blocks, F, opts)
        if ext != ".tex":
            check_citations(blocks, F, opts)
            check_figures(blocks, F, opts)
    n = check_count(blocks, F, opts)
    if opts.submit:
        check_filename(path, F, opts)
    return F, n


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rs1check", description="RS1 の規定のうち機械で確かめられるものを検査する")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--pattern", "-p", help="A B C D E1 E2 F G H（省くと章立ての検査をしない）")
    ap.add_argument("--chars", type=int, help="指定の字数（±10%% で検査）")
    ap.add_argument("--abstract", action="store_true", help="要旨を付ける指示がある")
    ap.add_argument("--mincho", action="store_true", help="授業の指定で明朝にした")
    ap.add_argument("--grid", action="store_true", help="授業の指定で文字数と行数を決めた（40 字×30 行など）")
    ap.add_argument("--font", action="append", help="授業の指定で使う書体（何度でも）")
    ap.add_argument("--tex-class", action="store_true", help="学科・学会の指定クラスを使う")
    ap.add_argument("--submit", action="store_true", help="提出用のファイルとしてファイル名も確かめる")
    ap.add_argument("--no-filename", action="store_true", help="提出先がファイル名を指定している")
    ap.add_argument("--template", action="store_true", help="テンプレート自体を確かめる（書きかけの（　）を許す）")
    ap.add_argument("--json", action="store_true", help="JSON で出す")
    opts = ap.parse_args(argv)
    if opts.pattern and opts.pattern.upper() not in SECTIONS:
        ap.error("--pattern は A B C D E1 E2 F G H のどれか")
    worst = 0
    out = []
    for path in opts.files:
        F, n = run(path, opts)
        if F is None:
            print(f"{path}: 読めない（{n}）", file=sys.stderr)
            worst = max(worst, 2)
            continue
        if opts.json:
            out.append({"file": path, "chars": n, "findings": F.items})
        else:
            e, w = len(F.errors), len(F.items) - len(F.errors)
            print(f"== {path}  本文 約 {n} 字  エラー {e}・注意 {w}")
            for i in sorted(F.items, key=lambda x: x["level"]):
                tag = "エラー" if i["level"] == "ERROR" else "注意　"
                fix = f" → {i['fix']}" if i["fix"] else ""
                print(f"  [{tag}] {i['where']}：{i['msg']}{fix}  ({i['rule']})")
            if not F.items:
                print("  問題なし（機械で確かめられる範囲）")
        if F.errors:
            worst = max(worst, 1)
    if opts.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return worst


if __name__ == "__main__":
    sys.exit(main())
