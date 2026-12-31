import sys
from pathlib import Path

import fitz

pdf = Path(sys.argv[1] if len(sys.argv) > 1 else "Dashboard.pdf")
out = pdf.parent / "page_pngs"
out.mkdir(exist_ok=True)

with fitz.open(pdf) as doc:
    for i, page in enumerate(doc, 1):
        page.get_pixmap(dpi=200).save(out / f"page_{i}.png")
        print("saved", out / f"page_{i}.png")
