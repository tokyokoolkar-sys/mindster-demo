import re
import unicodedata
from dataclasses import dataclass

import pymupdf

MAX_FILES = 3
MAX_TOTAL_PAGES = 60
MAX_FILE_BYTES = 20 * 1024 * 1024
MIN_PAGE_CHARS = 20
MAX_SCANNED_FRACTION = 0.2

_FRACTION_BAR_LINE = re.compile(r"[-—–_]{3,}")
_SPACE_RUN = re.compile(r"[ \t]+")


class UploadRejected(Exception):
    """An upload that cannot be processed. The message is shown to the student."""


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-based
    text: str
    formula_flags: tuple[str, ...]  # names of triggered heuristics, empty if clean


def detect_formula_flags(text: str) -> tuple[str, ...]:
    flags: list[str] = []
    if "�" in text:
        flags.append("replacement_glyph")
    if any(_FRACTION_BAR_LINE.fullmatch(line.strip()) for line in text.splitlines()):
        flags.append("orphan_fraction_bar")
    if (
        text.count("(") != text.count(")")
        or text.count("[") != text.count("]")
        or text.count("{") != text.count("}")
    ):
        flags.append("unbalanced_brackets")
    if any("" <= char <= "" for char in text):
        flags.append("private_use_glyph")
    return tuple(flags)


def _open(data: bytes) -> pymupdf.Document:
    return pymupdf.open(stream=data, filetype="pdf")


def _normalize(text: str) -> str:
    # Flags are detected on the raw text before this runs, so U+FFFD is still visible to them.
    text = unicodedata.normalize("NFKC", text)
    return _SPACE_RUN.sub(" ", text)


def _non_whitespace_count(text: str) -> int:
    return len("".join(text.split()))


def extract_pages(data: bytes) -> list[PageText]:
    pages: list[PageText] = []
    with _open(data) as doc:
        for index in range(doc.page_count):
            raw = doc[index].get_text("text")
            # The pymupdf stub types get_text as a union; "text" mode always returns str.
            if not isinstance(raw, str):
                raise TypeError(f"expected plain text for page {index + 1}, got {type(raw).__name__}")
            pages.append(
                PageText(
                    page_number=index + 1,
                    text=_normalize(raw),
                    formula_flags=detect_formula_flags(raw),
                )
            )
    return pages


def validate_upload(files: list[tuple[str, bytes]]) -> None:
    if not files:
        raise UploadRejected("No file was uploaded. Choose at least one PDF and upload again.")
    if len(files) > MAX_FILES:
        raise UploadRejected(
            f"You uploaded {len(files)} files; the limit is {MAX_FILES}. Remove some files and upload again."
        )

    total_pages = 0
    for filename, data in files:
        if len(data) > MAX_FILE_BYTES:
            raise UploadRejected(
                f"{filename} is {len(data) / (1024 * 1024):.1f} MB; the limit is "
                f"{MAX_FILE_BYTES // (1024 * 1024)} MB per file. Split the file or compress it, then upload again."
            )
        if not data.startswith(b"%PDF-"):
            raise UploadRejected(
                f"{filename} is not a PDF file. Export it as PDF from your document app and upload again."
            )
        try:
            doc = _open(data)
        except Exception as error:
            raise UploadRejected(
                f"{filename} could not be read as a PDF. Export it again as PDF and upload again."
            ) from error
        with doc:
            if doc.is_encrypted or doc.needs_pass:
                raise UploadRejected(
                    f"{filename} is password-protected. Remove the password, then upload it again."
                )
            if doc.page_count == 0:
                raise UploadRejected(f"{filename} has no pages. Check the file and upload again.")
            total_pages += doc.page_count

    if total_pages > MAX_TOTAL_PAGES:
        raise UploadRejected(
            f"The files have {total_pages} pages in total; the limit is {MAX_TOTAL_PAGES} across all files. "
            "Upload fewer pages, for example one chapter at a time."
        )

    for filename, data in files:
        pages = extract_pages(data)
        blank = sum(1 for page in pages if _non_whitespace_count(page.text) < MIN_PAGE_CHARS)
        if blank / len(pages) > MAX_SCANNED_FRACTION:
            raise UploadRejected(
                f"{filename} looks scanned: {blank} of {len(pages)} pages have almost no selectable text. "
                "Upload the PDF exported from the original document, not photographs of the pages."
            )


def render_page_png(data: bytes, page_number: int, dpi: int = 200) -> bytes:
    with _open(data) as doc:
        if not 1 <= page_number <= doc.page_count:
            raise ValueError(f"page {page_number} is outside the document (1 to {doc.page_count})")
        return doc[page_number - 1].get_pixmap(dpi=dpi).tobytes("png")
