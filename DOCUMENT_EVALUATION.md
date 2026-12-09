# Documentary extraction evaluation

## Scope and protocol

The comparison uses five distinct documents. The official TXT was counted once even though multiple claims cite it. Two generated development invoices use a two-page native PDF and a readable image-only PDF. Two reserved layouts use a raster invoice with a bottom total after a right-aligned header, and an image-only PDF with a lower-right total, low contrast, downsampling and blur. The reserved layouts were not used in the regression assertions that exercise the runtime.

The figures below are a provisional fixture run. The synthetic labels were fixed in the fixture source before the run and represent the text and region used to generate each document. They have no independent annotation from Achraf Mouassis or Omar Hansali. The official TXT reference was read directly from line 5 of the supplied document.

Both methods use the same labelled-total selector. Direct reading uses TXT and embedded PDF text. The OCR fallback reuses those readings and invokes Tesseract for raster images and PDF pages without embedded text. The denominator is distinct document content, deduplicated by SHA-256. A correct triplet requires the exact decimal amount and currency and a citation with the correct page and passage, ignoring only whitespace differences. When a line number is annotated it must match. For a raster annotation the cited box must reach at least 0.65 intersection over union with the labelled box. An incorrect returned triplet is an error. An absent selected total is an abstention.

## Observed counts

| Split | Distinct documents | Direct correct | Direct errors | Direct abstentions | OCR fallback correct | OCR fallback errors | OCR fallback abstentions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Official | 1 | 1 | 0 | 0 | 1 | 0 | 0 |
| Development | 2 | 1 | 0 | 1 | 2 | 0 | 0 |
| Reserved | 2 | 0 | 0 | 2 | 1 | 0 | 1 |
| All | 5 | 2 | 0 | 3 | 4 | 0 | 1 |

Measured on Windows with Python 3.14.2, pypdfium2 5.15.2, and Tesseract 5.4.0.20240606 with the bundled `eng` language data. The comparison is limited to this small fixture set.

- Official TXT, line 5 yielded `Montant total TTC: 1850 EUR`.
- Native PDF, page 2 yielded `Montant total TTC: 1 234,56 EUR`. The same file reported VAT and the deposit in separate observations.
- Readable scan, page 1 yielded `Grand Total: EUR 2,510.45`. The verified region was `[82, 517, 598, 551]` at 200 DPI on a 1100 × 800 render. The minimum Tesseract word confidence on the line was 95.617714 on the engine's 0–100 scale.
- Degraded scan, page 1 yielded `OCR returned no readable text.` The pipeline abstained from extracting a total. It retained the document issue without substituting a form amount.

## Reproduce or use team annotations

```powershell
py -3.14 -m pip install -r .\requirements-test.txt
py -3.14 -m tests.measure_documents
```

To evaluate team annotations, freeze a JSON array before extraction and supply it with `--annotations`. The runner joins relative `path` entries from the manifest directory, includes the official TXT once, and reports split totals and per-document outcomes. Use `development` and `reserved` split values. Label the original page, exact visible passage, currency and decimal amount. For a raster region, annotate `bbox` as `[left, top, right, bottom]` in original image pixels or on the 200 DPI PDF render for standard pages. Include `line` when the reference is a specific line. A manifest record has this structure.

```json
{
  "path": "team-estimate.pdf",
  "split": "reserved",
  "amount": "1234.56",
  "currency": "EUR",
  "page": 2,
  "passage": "Montant total TTC: 1 234,56 EUR"
}
```

```powershell
py -3.14 -m tests.measure_documents --annotations .\team-annotations.json
```
