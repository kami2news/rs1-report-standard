# RS1

研究レポート標準（RS1）。大学のレポート・ゼミのレジュメ・卒業論文を、報告の種類に応じた同じ骨格で書くための規定とテンプレート。

- AI が文書を作るときの手順：[`ai/README.md`](ai/README.md)（Claude・GPT はここから読む）
- 共通ルール：[`rules/README.md`](rules/README.md)
- 報告の種類別パターン A–H：[`patterns/`](patterns/)（選び方は [`patterns/00-chooser.md`](patterns/00-chooser.md)）
- 出力規定（環境差・LaTeX・Word・PDF）：[`typeset/`](typeset/)
- テンプレート：[`templates/latex/`](templates/latex/)（`rs1.sty`・`rs1-report.tex`・`refs.bib`・出力見本 PDF）、[`templates/word/`](templates/word/)（`rs1-report.docx`・`rs1-short.docx`）
- 自動チェック：[`tools/rs1check.py`](tools/)（docx・tex・md・txt・pdf を規定で検査）
- GPT 用の設定：[`gpt/`](gpt/)
- デザインシステムの部品とトークン：[`design-system/`](design-system/)

授業・学科・提出先の指定は、常に RS1 より優先する。

## ファイルの直リンク（GPT・ツールから読むとき）

| ファイル | URL |
| --- | --- |
| `ai/README.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/ai/README.md |
| `rules/README.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/rules/README.md |
| `patterns/00-chooser.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/00-chooser.md |
| `patterns/01-experiment.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/01-experiment.md |
| `patterns/02-literature-review.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/02-literature-review.md |
| `patterns/03-field-observation.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/03-field-observation.md |
| `patterns/04-data-analysis.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/04-data-analysis.md |
| `patterns/05-progress-report.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/05-progress-report.md |
| `patterns/06-thesis.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/06-thesis.md |
| `patterns/07-argumentative.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/07-argumentative.md |
| `patterns/08-short-report.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/08-short-report.md |
| `patterns/99-sources.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/patterns/99-sources.md |
| `typeset/00-environment.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/typeset/00-environment.md |
| `typeset/10-latex.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/typeset/10-latex.md |
| `typeset/11-docx.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/typeset/11-docx.md |
| `typeset/12-pdf.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/typeset/12-pdf.md |
| `typeset/13-latex-source.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/typeset/13-latex-source.md |
| `tools/README.md` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/tools/README.md |
| `tools/rs1check.py` | https://raw.githubusercontent.com/kami2news/rs1-report-standard/main/tools/rs1check.py |

## 対象

RS1 が決めるのは、授業・ゼミ・卒業研究で提出または配布する文書（レポート・レジュメ・論文。紙と PDF）だけ。発表スライド・アプリや画面のデザインは対象外で、RS1 は他の標準の値や部品に頼らず、この中だけで完結する。

## 正本と更新の流れ

**このリポジトリが RS1 の正本。** 変更はまずここで行い、そのあとで claude.ai のデザインシステム「RS1」と GPT に反映する。

| 置き場所 | 役割 | 更新のしかた |
| --- | --- | --- |
| このリポジトリ | 正本（規定・パターン・出力規定・テンプレート・部品の見本・自動チェック） | 直接編集してコミット |
| claude.ai のデザインシステム「RS1」 | 画面で見るための写し | `design-system/` と `rules/`・`patterns/`・`typeset/` の内容を反映する |
| 自分の GPT | 規定はこのリポジトリを直接読む | 規定は自動で最新。Word テンプレートか `tools/rs1check.py` を変えたときだけ知識ファイルを差し替える |

- `design-system/`：デザインシステムの部品の見本（`components/`）、トークン（`tokens.json`・`tokens.css`）、索引（`design-system.json`）。
- `templates/word/make.js`・`make-short.js`：Word テンプレートを作り直すスクリプト（Node.js と npm の `docx`）。作り直したら、続けて `python3 fix-styles.py rs1-report.docx rs1-short.docx` をかける（スタイル名を Word 本来の小文字にし、見出しの自動番号・番号なしの見出し・図表の説明のスタイル・表の頁またぎ防止を入れる。python-docx を使う AI がテンプレートのスタイルをそのまま使えるようにするため）。
- `tools/`：自動チェック `rs1check.py` とそのテスト。規定を変えたら `python3 tools/tests/run_tests.py` を通す。
