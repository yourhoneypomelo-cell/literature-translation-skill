"""ltlib: the library behind `lt.py`, a script-guided pipeline for scientific paper translation.

Modules
    textutil    normalization, language guess, sentence splitting
    extract     text extraction from PDF, DOCX, HTML, LaTeX, Markdown, plain text and OCR
    segment     paragraph reconstruction, kinds, numbering
    invariants  numbers, units, citations, references to figures, tables and equations, formulas
    terms       term candidates, glossary parsing, locking, enforcement and backfill
    align       sentence alignment inside one paragraph pair
    verify      the checks that compare a translation with its source
    case        case.json, task.md, output_contract and material discovery
    assemble    result.json, and the reports for a reader that go to the work folder
    state       folders, state file, timing

Only the Python standard library is required. PDF libraries and command line tools are used when present.
"""

__version__ = "1.1.0"
SKILL_NAME = "weekly-skill"
