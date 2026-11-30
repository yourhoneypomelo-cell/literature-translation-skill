# Sample papers

Two open-access papers that `tests/test_pipeline.py` uses as real input.
Each file is an unmodified copy of version 1 of the arXiv PDF, redistributed under its license.
The files are test material of this repository and are not part of the Skill submission.

| File | Paper | Authors | arXiv | License | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `arxiv-2611.34188v1.pdf` | MINE: A Training-Free Defense against Indirect Prompt Injection via Mutual Information and Embedding Variance | Truong Phan, Ngoc-Quan Pham, Dat Quoc Nguyen | <https://arxiv.org/abs/2611.34188v1> | CC BY 4.0 | `44e4aef69761b448ae8763e0d9cc45757ad014786367b5dab2401c1c68044b35` |
| `arxiv-2611.29520v1.pdf` | Restricted open-shell Kohn-Sham theory for arbitrary genealogical spin coupling | Hugh G. A. Burton, Cameron Y. Z. Brown | <https://arxiv.org/abs/2611.29520v1> | CC BY 4.0 | `c3e92831e79640ed369515ee4431f838da1e9bba458915a98a5058444363c344` |

License text: <https://creativecommons.org/licenses/by/4.0/>.
The license of each paper was read from its arXiv OAI record on 2026-11-30.
No changes were made to the files.

## What each paper exercises

Counts are what `lt.py prepare` reports with PyMuPDF 1.27 on 2026-11-30.

| File | Pages | Layout | Paragraphs found | What it stresses |
| --- | --- | --- | --- | --- |
| `arxiv-2611.34188v1.pdf` | 14 | Two columns | 219, of which 104 are translated by default | Citations by author and year, 12 captions, 6 tables, 99 reference entries, 16 paragraphs that continue across a column or a page |
| `arxiv-2611.29520v1.pdf` | 18 | Two columns | 302, of which 160 are translated by default | 55 display equations with sentences that run into and out of them, 22 paragraphs that continue across a column or a page |

## Adding a paper

Use a paper whose license allows redistribution, keep the file unmodified, and add a row to both tables
with the license source and the SHA-256 of the file.
