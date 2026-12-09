"""Create small reproducible invoices from known text and raster source layouts."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
import reportlab
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


TEXT_TOTAL = "Montant total TTC: 1 234,56 EUR"
SCAN_TOTAL = "Grand Total: EUR 2,510.45"
RASTER_TOTAL = "Total TTC: 3 407,15 EUR"
HARD_TOTAL = "Total TTC: 4 921,37 EUR"
FONT_PATH = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"


def native_invoice(path):
    pdf = canvas.Canvas(str(path), invariant=1)
    for lines in (
        ("REPAIR ESTIMATE - WORKSHEET", "Vehicle: Orbit VC-02", "Estimate date: 2026-11-18",
         "Subtotal: 1 000,00 EUR", "VAT: 234,56 EUR"),
        ("REPAIR ESTIMATE - PAYMENT SUMMARY", "Acompte: 150,00 EUR", TEXT_TOTAL, "Solde: 1 084,56 EUR"),
    ):
        text = pdf.beginText(72, 730)
        text.setFont("Helvetica", 14)
        text.textLines(lines)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()


def raster_layout(entries, *, difficult=False):
    image = Image.new("RGB", (1100, 800), "white")
    draw = ImageDraw.Draw(image)
    boxes = {}
    for (x, y), line, size in entries:
        font = ImageFont.truetype(str(FONT_PATH), size)
        draw.text((x, y), line, fill="#a8a8a8" if difficult else "black", font=font)
        boxes[line] = list(draw.textbbox((x, y), line, font=font))
    if difficult:
        image = image.resize((110, 80), Image.Resampling.BILINEAR).resize(image.size, Image.Resampling.BILINEAR)
        image = image.filter(ImageFilter.GaussianBlur(radius=4))
    return image, boxes


def scanned_pdf(path, image):
    width, height = image.width * 72 / 200, image.height * 72 / 200
    pdf = canvas.Canvas(str(path), pagesize=(width, height), invariant=1)
    pdf.drawImage(ImageReader(image), 0, 0, width, height)
    pdf.showPage()
    pdf.save()


def make_documents(directory):
    """Return paths, split and source-authored labels fixed before extraction."""
    text = directory / "native.pdf"
    clean = directory / "scan.pdf"
    raster = directory / "reserved-photo.png"
    hard = directory / "reserved-degraded.pdf"
    native_invoice(text)

    image, boxes = raster_layout([
        ((80, 80), "REPAIR ESTIMATE", 40),
        ((80, 180), "Vehicle: Orbit VC-03", 33),
        ((80, 245), "Estimate date: 2026-11-20", 33),
        ((80, 340), "Subtotal: EUR 2,300.00", 33),
        ((80, 405), "VAT: EUR 210.45", 33),
        ((80, 510), SCAN_TOTAL, 39),
    ])
    scanned_pdf(clean, image)
    image.save(directory / "scan-image.png")
    scan_box = boxes[SCAN_TOTAL]

    image, boxes = raster_layout([
        ((530, 62), "GARAGE QUOTE", 34),
        ((530, 120), "Reference: RES-18", 26),
        ((530, 185), "Vehicle: Orbit VC-09", 26),
        ((530, 250), "Acompte: 200,00 EUR", 26),
        ((120, 620), RASTER_TOTAL, 44),
    ])
    image.save(raster)
    raster_box = boxes[RASTER_TOTAL]

    image, boxes = raster_layout([
        ((515, 80), "GARAGE WORKSHEET", 29),
        ((110, 215), "Vehicle: Orbit VC-10", 25),
        ((110, 280), "Subtotal: 4 650,00 EUR", 25),
        ((520, 570), HARD_TOTAL, 18),
    ], difficult=True)
    scanned_pdf(hard, image)
    return [
        (text, "development", "1234.56", "EUR", 2, TEXT_TOTAL, None),
        (clean, "development", "2510.45", "EUR", 1, SCAN_TOTAL, scan_box),
        (raster, "reserved", "3407.15", "EUR", 1, RASTER_TOTAL, raster_box),
        (hard, "reserved", "4921.37", "EUR", 1, HARD_TOTAL, boxes[HARD_TOTAL]),
    ]
