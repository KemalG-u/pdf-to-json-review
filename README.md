# PDF to JSON, with a person on the doubtful fields

A reader that is right most of the time still leaves you guessing which fields are wrong. Here every field is read twice by separate methods, and anything that disagrees or does not add up goes to a review list instead of into your data.

**[Open the review page](https://kemalg-u.github.io/pdf-to-json-review/)** (no sign-up)

![The review page: invoice on the left, fields on the right, one disagreement marked](docs/screenshot.png)

Portfolio demo with fictional invoices. The page shows recorded output from a real run. Correcting fields, checking sums and downloading JSON work live in the browser.

## What it shows

- **Two separate readings.** One uses the PDF's text and table positions. The other sees only the page image and reads it with OCR. They share number and date parsing, not the code that finds fields.
- **Agreement is not enough.** Quantity times price, line sums, and subtotal plus tax must also hold.
- **You see why.** Each open field says what is wrong, shows both readings and marks its place on the page.
- **Corrections count at once.** Fix an amount and the sums, the open fields and the JSON update.
- **Honest output.** The JSON lists open fields, fields a person confirmed and sums that still fail.

Try "Old total in text layer": the page shows 416.88 while the text inside the file still says 316.88. A text-only reader would return the wrong total.

## Measured result

| Sample set | Fields | Approved, correct | **Approved, wrong** | Sent to review | Text layer alone, correct | Page image alone, correct |
|---|---|---|---|---|---|---|
| 14 reference files | 354 | 280 | **0** | 74 | 297 | 343 |
| 6 files the reader never saw | 110 | 49 | **0** | 61 | 66 | 80 |

The answers come from the script that draws the invoices, not from the reader. The second set was written before the reader and kept away from it until the reader was committed. It has two new layouts, and the reader was not tuned on it afterwards.

What this says: on unfamiliar layouts the reader asks for help more often, 61 of 110 fields, but it did not approve a wrong value. These figures hold for these 20 invoices only. They do not predict results on yours.

## Run it

Python 3.11 or newer and [Tesseract OCR](https://tesseract-ocr.github.io/) 5. Node.js 22 is needed for the page tests only.

```sh
pip install -r requirements.txt
python -m reader.run samples/reference --out output   # your own folder of PDFs works too
python -m reader.measure samples/holdout              # the table above
python build.py                                       # record data for the page
python -m http.server -d site                         # open http://localhost:8000
pytest && npm test
```

## Known limits

- Invoices only, with English labels and some German ones.
- A scan has no text layer, so there is only one reading. Every field of a scan goes to review.
- 03/04/2026 can mean two dates. Without other evidence in the file, a person chooses.
- If both readings make the same mistake and the sums still hold, the mistake passes.
- Corrections live in the open page. They are not saved to a server.

## What a real project would add

Your document types and fields, a second reading for scans (another OCR engine or a vision model), saved review work with a history, export to your system, and a measurement on your own labelled files before anything is approved without a person.

## License

MIT. Uses pdfplumber (MIT), pypdfium2 (BSD-3-Clause or Apache-2.0), Tesseract (Apache-2.0), ReportLab (BSD) for the samples, and [Public Sans](https://github.com/uswds/public-sans) (SIL OFL 1.1).
