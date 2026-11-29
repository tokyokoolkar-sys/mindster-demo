"""Writes the Calculus I lecture-notes fixture PDF, one page per PAGES entry.

Run from the backend folder: uv run python seeds/build_fixture_pdf.py
"""

import sys
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from seeds.calculus_i_content import PAGES  # noqa: E402

TEXT_BOX = pymupdf.Rect(56, 56, 540, 790)


def build_pdf() -> bytes:
    doc = pymupdf.open()
    for number, text in enumerate(PAGES, start=1):
        page = doc.new_page()
        # insert_textbox returns the spare height, or a negative value when the text does not fit.
        spare = page.insert_textbox(TEXT_BOX, text, fontsize=11, fontname="helv")
        assert spare >= 0, f"page {number} text does not fit the text box"
    return doc.tobytes()


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent / "fixtures"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "calculus_i_notes.pdf"
    out_path.write_bytes(build_pdf())
    print(f"wrote {out_path} ({len(PAGES)} pages)")
