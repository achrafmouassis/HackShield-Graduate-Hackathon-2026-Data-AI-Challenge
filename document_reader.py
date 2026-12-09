"""Read native document lines or locate OCR lines on an original page."""

from contextlib import closing
import csv
from io import BytesIO, StringIO
from itertools import groupby
import os
from pathlib import Path
import shutil
import subprocess

from PIL import Image
import pypdfium2 as pdfium


IMAGE_FORMATS = {"png", "jpeg", "gif", "webp", "tiff"}
DOCUMENT_FORMATS = IMAGE_FORMATS | {"txt", "pdf"}
PDF_DPI = 200
MAX_OCR_PIXELS = 24_000_000


class DocumentReadError(ValueError):
    """The available document could not be read."""


def tesseract_path():
    configured = os.environ.get("VERICLAIM_TESSERACT") or shutil.which("tesseract")
    if configured:
        return configured
    standard_windows = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR" / "tesseract.exe"
    return str(standard_windows) if os.name == "nt" and standard_windows.is_file() else None


def ocr_lines(image):
    executable = tesseract_path()
    if not executable:
        raise DocumentReadError("Tesseract is unavailable. Install it or set VERICLAIM_TESSERACT.")
    if image.width * image.height > MAX_OCR_PIXELS:
        raise DocumentReadError("The page exceeds the OCR limit of 24 million pixels.")
    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG", dpi=(PDF_DPI, PDF_DPI))
    command = [executable, "stdin", "stdout", "-l", os.environ.get("VERICLAIM_OCR_LANG", "eng"),
               "--psm", "6", "tsv"]
    tessdata = os.environ.get("TESSDATA_PREFIX")
    if tessdata:
        command[3:3] = ["--tessdata-dir", tessdata]
    try:
        process = subprocess.run(command, input=buffer.getvalue(), capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DocumentReadError(f"Tesseract could not complete OCR: {error}") from error
    if process.returncode:
        detail = process.stderr.decode("utf-8", errors="replace").strip()
        raise DocumentReadError(f"Tesseract exited with code {process.returncode}: {detail}")

    rows = csv.DictReader(
        StringIO(process.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE,
    )
    words = (row for row in rows if row["level"] == "5" and row["text"] and row["text"].strip())

    def line_key(row):
        return row["block_num"], row["par_num"], row["line_num"]

    lines = []
    for index, (_, line_rows) in enumerate(groupby(words, key=line_key), 1):
        line = list(line_rows)
        boxes = [tuple(int(word[key]) for key in ("left", "top", "width", "height")) for word in line]
        word_confidences = [float(word["conf"]) for word in line if float(word["conf"]) >= 0]
        lines.append({
            "line": index,
            "text": " ".join(word["text"] for word in line),
            "bbox": [min(x for x, _, _, _ in boxes), min(y for _, y, _, _ in boxes),
                     max(x + width for x, _, width, _ in boxes),
                     max(y + height for _, y, _, height in boxes)],
            "ocr_confidence": min(word_confidences) if word_confidences else None,
        })
    return lines


def native_page(number, method, text):
    return {
        "page": number,
        "method": method,
        "lines": [{"line": index, "text": line} for index, line in enumerate(text.splitlines(), 1)],
    }


def ocr_page(number, image, dpi=None):
    page = {"page": number, "method": "ocr", "lines": [], "pixel_size": list(image.size)}
    if dpi:
        page["render_dpi"] = dpi
    try:
        page["lines"] = ocr_lines(image)
    except (DocumentReadError, ValueError, KeyError, OSError) as error:
        page["issue"] = f"OCR unavailable or unreadable: {error}"
    else:
        if not page["lines"]:
            page["issue"] = "OCR returned no readable text."
    return page


def read_pdf(path, use_ocr):
    pages = []
    with closing(pdfium.PdfDocument(path)) as document:
        for index in range(len(document)):
            with closing(document[index]) as page:
                with closing(page.get_textpage()) as text_page:
                    text = text_page.get_text_bounded()
                if text.strip():
                    pages.append(native_page(index + 1, "pdf_text", text))
                elif use_ocr:
                    scale = min(PDF_DPI / 72, (MAX_OCR_PIXELS / (page.get_width() * page.get_height())) ** 0.5)
                    dpi = max(1, int(scale * 72))
                    with closing(page.render(scale=dpi / 72)) as bitmap:
                        pages.append(ocr_page(index + 1, bitmap.to_pil(), dpi))
                else:
                    pages.append({"page": index + 1, "method": "pdf_text", "lines": [],
                                  "issue": "The page has no embedded text."})
    return pages


def read_document(path, file_format, *, use_ocr=True):
    """Return a fresh reading and page locations for a single input file."""
    path = Path(path)
    result = {"source_ref": str(path), "format": file_format, "pages": []}
    try:
        if file_format == "txt":
            result["pages"] = [native_page(1, "txt", path.read_text(encoding="utf-8-sig"))]
        elif file_format == "pdf":
            result["pages"] = read_pdf(path, use_ocr)
        elif file_format in IMAGE_FORMATS and use_ocr:
            pages = []
            with Image.open(path) as image:
                for index in range(getattr(image, "n_frames", 1)):
                    image.seek(index)
                    pages.append(ocr_page(index + 1, image))
            result["pages"] = pages
        elif file_format in IMAGE_FORMATS:
            result["issue"] = "Direct reading has no text layer for raster images."
        else:
            result["issue"] = "The attachment format is unsupported for document reading."
    except (OSError, ValueError, pdfium.PdfiumError, Image.DecompressionBombError) as error:
        result["issue"] = f"Could not read document: {error}"
    return result


def crop_ocr_region(path, location):
    """Reopen the original source at the recorded scale and return the cited crop."""
    page_number = location["page"]
    bbox = location["bbox"]
    if "render_dpi" in location:
        with closing(pdfium.PdfDocument(path)) as pdf, closing(pdf[page_number - 1]) as page:
            with closing(page.render(scale=location["render_dpi"] / 72)) as bitmap:
                return bitmap.to_pil().crop(bbox)
    with Image.open(path) as image:
        image.seek(page_number - 1)
        return image.crop(bbox)
