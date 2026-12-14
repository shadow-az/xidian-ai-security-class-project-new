"""Read selected excerpts from the project's local material library."""

import json
from pathlib import Path
import sys


FORMATS = {".pdf": "PDF", ".pptx": "PPTX", ".md": "Markdown"}
MAX_FILE_SIZE = 25 * 1024 * 1024


def materials(directory: Path) -> list[Path]:
    if not directory.is_dir() or directory.is_symlink():
        return []
    return sorted(
        (path for path in directory.iterdir() if path.suffix.lower() in FORMATS
         and path.is_file() and path.resolve().parent == directory.resolve()
         and not path.is_symlink() and path.stat().st_size <= MAX_FILE_SIZE),
        key=lambda path: (path.suffix.lower() != ".pdf", path.name.casefold()),
    )


def pdf_units(path: Path, first: int, last: int) -> list[tuple[str, str]]:
    import pymupdf

    with pymupdf.open(path) as document:
        return [(f"第 {number} 页", document[number - 1].get_text(sort=True))
                for number in range(first, min(last, len(document)) + 1)]


def slide_units(path: Path, first: int, last: int) -> list[tuple[str, str]]:
    from pptx import Presentation

    slides = Presentation(path).slides
    units = []
    for number in range(first, min(last, len(slides)) + 1):
        slide = slides[number - 1]
        blocks = [shape.text for shape in slide.shapes if shape.has_text_frame]
        for shape in slide.shapes:
            if shape.has_table:
                blocks.extend(" | ".join(cell.text for cell in row.cells) for row in shape.table.rows)
        units.append((f"第 {number} 张幻灯片", "\n".join(blocks)))
    return units


def note_units(path: Path, first: int, last: int) -> list[tuple[str, str]]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    units = []
    for number in range(first, last + 1):
        start = (number - 1) * 30
        end = min(start + 30, len(lines))
        if start < end:
            units.append((f"第 {start + 1}–{end} 行", "\n".join(lines[start:end])))
    return units


def extract(paths: list[Path], first: int, last: int) -> dict:
    readers = {
        ".pdf": (pdf_units, "fulltext_excerpt"),
        ".pptx": (slide_units, "presentation_excerpt"),
        ".md": (note_units, "note_excerpt"),
    }
    rows = []
    warnings = []
    for path in paths:
        read, kind = readers[path.suffix.lower()]
        try:
            units = read(path, first, last)
        except Exception:
            warnings.append(f"{path.name} · 无法读取，请检查文件格式、加密状态或解析依赖。")
            continue
        if not units:
            warnings.append(f"{path.name} · 所选范围内没有内容。")
        for locator, raw in units:
            content = " ".join(raw.split())
            if not content:
                warnings.append(f"{path.name} · {locator}没有可提取的文字。")
                continue
            rows.append({"title": path.stem, "content": content[:4001], "material_type": kind,
                         "local_source": path.name, "locator": locator})
    return {"rows": rows, "warnings": warnings}


if __name__ == "__main__":
    first, last = map(int, sys.argv[1:3])
    print(json.dumps(extract([Path(value) for value in sys.argv[3:]], first, last), ensure_ascii=False))
