"""PDF를 페이지별 PNG 이미지로 바꾼다."""
from pathlib import Path

import pymupdf as fitz


def render_pages(pdf_path: Path, out_dir: Path, dpi: int = 200):
    """각 페이지를 PNG로 저장하고 (페이지번호, 경로) 목록을 돌려준다. 이미 있으면 다시 만들지 않는다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    result = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            png = out_dir / f"p{i:03d}.png"
            if not png.exists():
                page.get_pixmap(dpi=dpi).save(png)
            result.append((i, png))
    return result
