"""Shared manuscript layout and optional local TeX proofing (Tectonic + PyMuPDF)."""
from pathlib import Path

TEX_LAYOUT = r"""
\renewcommand{\floatpagefraction}{.83}
\renewcommand{\topfraction}{.88}
\renewcommand{\bottomfraction}{.80}
\renewcommand{\textfraction}{.10}
\setlength{\textfloatsep}{14pt plus 2pt minus 2pt}
\setlength{\floatsep}{12pt plus 2pt minus 2pt}
\setlength{\intextsep}{12pt plus 2pt minus 2pt}
\makeatletter
\setlength{\@fptop}{0pt}
\setlength{\@fpsep}{16pt}
\setlength{\@fpbot}{0pt plus 1fil}
\makeatother
\widowpenalty=10000
\clubpenalty=10000
\raggedbottom
"""
GRAPHICS = r"width=.96\linewidth,height=.36\textheight,keepaspectratio"


def inspect_pdf(path):
    """Measure vertical whitespace inside letter pages, ignoring running heads and folios."""
    import pymupdf
    pages = []
    with pymupdf.open(path) as doc:
        for page in doc:
            top, bottom = 62, page.rect.height - 62
            # Rasterize to include vector charts and rules as well as embedded images.
            pixels = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
            raw = pixels.samples
            rows = [y for y in range(top, int(bottom))
                    if min(raw[y*pixels.stride:(y+1)*pixels.stride]) < 215]
            gap = max((b-a-1 for a,b in zip(rows,rows[1:])), default=0)
            start = rows[0]-top if rows else bottom-top
            tail = bottom-rows[-1] if rows else bottom-top
            issues = []
            if start > 65 or gap > 72:
                issues.append("large gap")
            if tail > 185 and page.number != len(doc)-1:
                issues.append("short page")
            if not rows:
                issues.append("empty")
            pages.append(dict(page=page.number+1, start=int(start), gap=gap,
                              tail=int(tail), issues=issues))
    return pages


def proof(source):
    """Compile a trusted local manuscript. Try a compact figure size only on flagged pages."""
    import subprocess
    import tempfile
    import shutil
    source = Path(source).resolve()
    def build(path):
        subprocess.run(['tectonic','-C','--untrusted','--keep-logs',path.name],
                       cwd=path.parent,check=True)
        return inspect_pdf(path.with_suffix('.pdf'))
    def score(pages):
        return (sum(len(p['issues']) for p in pages), len(pages),
                max(p['gap'] for p in pages))
    pages = build(source)
    text = source.read_text('utf8')
    if score(pages)[0] and GRAPHICS in text and (source.parent/'figures').is_dir():
        with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
            candidate = Path(tmp)/source.name
            shutil.copytree(source.parent/'figures',candidate.parent/'figures')
            candidate.write_text(text.replace(GRAPHICS,GRAPHICS.replace('.96','.88').replace('.36','.32')),encoding='utf8')
            other = build(candidate)
            if score(other) < score(pages):
                for ext in ('.tex','.pdf','.log'):
                    shutil.copy2(candidate.with_suffix(ext),source.with_suffix(ext))
                pages = other
    return pages


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    args = parser.parse_args()
    for result in proof(args.source) if args.source.suffix == '.tex' else inspect_pdf(args.source):
        print(result)
