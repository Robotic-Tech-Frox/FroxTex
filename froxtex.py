#!/usr/bin/env python3
"""
latex2svg — Konvertiert LaTeX-Ausdrücke in transparente, skalierbare SVGs.

Verwendung:
    python latex2svg.py [optionen]

Optionen:
    --input   PATH    Eingabedatei mit LaTeX (Standard: input.tex)
    --output  DIR     Ausgabeordner für SVGs      (Standard: output_svgs/)
    --color   COLOR   Textfarbe, z.B. '#1a1a2e', 'black', 'red' (Standard: black)
    --dpi     INT     Render-Auflösung (Standard: 300)
    --help            Diese Hilfe anzeigen

Dateiformat:
    Verschiedene LaTeX-Snippets werden in der Eingabedatei mit einem einzelnen
    '$' auf einer eigenen Zeile (oder auch inline) getrennt.

    Beispiel input.tex:
        E = mc^2
        $
        \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}
        $
        \\begin{pmatrix} a & b \\\\ c & d \\end{pmatrix}

Abhängigkeiten (werden automatisch geprüft):
    - System-Tools:  pdflatex, dvisvgm   (MiKTeX oder TeX Live)
    - Optional:      matplotlib           (pip install matplotlib)
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
import re
from pathlib import Path


# ──────────────────────────────────────────────────────────────────────────────
# Hilfsfunktionen
# ──────────────────────────────────────────────────────────────────────────────

def check_dependencies() -> dict:
    deps = {}
    for tool in ("latex", "pdflatex", "dvisvgm", "pdf2svg", "inkscape"):
        deps[tool] = shutil.which(tool) is not None
    for pkg in ("matplotlib",):
        try:
            __import__(pkg)
            deps[pkg] = True
        except ImportError:
            deps[pkg] = False
    return deps


def color_to_rgb_tuple(color: str):
    """
    Gibt (r, g, b) als Floats 0.0–1.0 zurück.
    Unterstützt: benannte Farben, #rrggbb, #rgb, rgb(...), rgba(...)
    """
    color = color.strip()

    named = {
        "black":     (0, 0, 0),
        "white":     (1, 1, 1),
        "red":       (1, 0, 0),
        "green":     (0, 0.502, 0),
        "blue":      (0, 0, 1),
        "cyan":      (0, 1, 1),
        "magenta":   (1, 0, 1),
        "yellow":    (1, 1, 0),
        "gray":      (0.5, 0.5, 0.5),
        "darkgray":  (0.25, 0.25, 0.25),
        "lightgray": (0.75, 0.75, 0.75),
        "orange":    (1, 0.647, 0),
        "purple":    (0.502, 0, 0.502),
        "violet":    (0.502, 0, 1),
        "brown":     (0.647, 0.165, 0.165),
        "olive":     (0.502, 0.502, 0),
        "teal":      (0, 0.502, 0.502),
        "lime":      (0, 1, 0),
        "pink":      (1, 0.753, 0.796),
    }
    if color.lower() in named:
        return named[color.lower()]

    hex_match = re.fullmatch(r"#([0-9a-fA-F]{3,8})", color)
    if hex_match:
        h = hex_match.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) >= 6:
            return (
                int(h[0:2], 16) / 255,
                int(h[2:4], 16) / 255,
                int(h[4:6], 16) / 255,
            )

    rgb_match = re.fullmatch(
        r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*[\d.]+)?\s*\)",
        color,
    )
    if rgb_match:
        vals = [float(rgb_match.group(i)) for i in range(1, 4)]
        if any(v > 1.0 for v in vals):
            vals = [v / 255 for v in vals]
        return tuple(vals)

    print(f"[Warnung] Farbe '{color}' nicht erkannt — verwende 'black'.")
    return (0, 0, 0)


def rgb_to_latex_definecolor(r, g, b) -> str:
    """Gibt einen vollständigen \\definecolor-Befehl zurück."""
    # xcolor RGB model: Werte 0–1, kommagetrennt
    return f"\\definecolor{{usercolor}}{{rgb}}{{{r:.4f},{g:.4f},{b:.4f}}}"


def rgb_to_css(r, g, b) -> str:
    return f"rgb({int(r*255)},{int(g*255)},{int(b*255)})"


def parse_latex_file(filepath: Path) -> list:
    text = filepath.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^\s*\$\s*$", text)
    return [p.strip() for p in parts if p.strip()]


def prepare_output_dir(output_dir: Path) -> None:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    print(f"[Info] Ausgabeordner bereinigt: {output_dir}")


def patch_svg_color(svg_path: Path, css_color: str) -> None:
    content = svg_path.read_text(encoding="utf-8")
    replacements = [
        (r"fill='#000000'",   f"fill='{css_color}'"),
        (r'fill="#000000"',   f'fill="{css_color}"'),
        (r"fill='black'",     f"fill='{css_color}'"),
        (r'fill="black"',     f'fill="{css_color}"'),
        (r"fill:#000000",     f"fill:{css_color}"),
        (r"fill:black",       f"fill:{css_color}"),
        (r"stroke='#000000'", f"stroke='{css_color}'"),
        (r'stroke="#000000"', f'stroke="{css_color}"'),
        (r"stroke='black'",   f"stroke='{css_color}'"),
        (r'stroke="black"',   f'stroke="{css_color}"'),
    ]
    for pattern, replacement in replacements:
        content = re.sub(pattern, replacement, content)
    svg_path.write_text(content, encoding="utf-8")


def _extract_latex_error(log: str) -> str:
    lines = log.splitlines()
    errors = [l for l in lines if l.startswith("!") or "Error" in l or "undefined" in l.lower()]
    return "\n".join(errors[:10]) if errors else log[-800:]


# ──────────────────────────────────────────────────────────────────────────────
# LaTeX-Templates  (pdflatex-kompatibel, kein unicode-math)
# ──────────────────────────────────────────────────────────────────────────────

# Für math-only Snippets (kein \begin{} auf oberster Ebene)
TEMPLATE_MATH = r"""\documentclass[12pt,border=4pt]{{standalone}}
\usepackage{{amsmath,amssymb,amsfonts,mathtools}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{xcolor}}
{definecolor}
\begin{{document}}
\color{{usercolor}}
$\displaystyle {content} $
\end{{document}}
"""

# Für Snippets die bereits \begin{...} enthalten (align, pmatrix, etc.)
TEMPLATE_ENV = r"""\documentclass[12pt,border=4pt]{{standalone}}
\usepackage{{amsmath,amssymb,amsfonts,mathtools}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{xcolor}}
{definecolor}
\begin{{document}}
\color{{usercolor}}
{content}
\end{{document}}
"""

# Für reinen Text
TEMPLATE_TEXT = r"""\documentclass[12pt,border=4pt]{{standalone}}
\usepackage{{amsmath,amssymb,amsfonts,mathtools}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{xcolor}}
{definecolor}
\begin{{document}}
\color{{usercolor}}
{content}
\end{{document}}
"""


def choose_template(snippet: str) -> str:
    """Wählt das passende Template basierend auf dem Snippet-Inhalt."""
    s = snippet.strip()
    # Enthält das Snippet eine LaTeX-Umgebung?
    if re.search(r"\\begin\s*\{", s):
        return TEMPLATE_ENV
    # Enthält es \text, \mathbf etc. aber kein $ → display math
    if re.search(r"\\[a-zA-Z]", s) and not s.startswith("$"):
        return TEMPLATE_MATH
    # Bereits in $ eingeschlossen
    if s.startswith("$"):
        return TEMPLATE_TEXT
    # Normaler Ausdruck → display math
    return TEMPLATE_MATH


# ──────────────────────────────────────────────────────────────────────────────
# Backend 1: pdflatex + dvisvgm
# ──────────────────────────────────────────────────────────────────────────────

def convert_with_pdflatex_dvisvgm(snippet: str, out_path: Path, color_rgb, tmpdir: Path) -> bool:
    r, g, b = color_rgb
    definecolor = rgb_to_latex_definecolor(r, g, b)

    template = choose_template(snippet)
    tex_content = template.format(definecolor=definecolor, content=snippet)

    tex_file = tmpdir / "input.tex"
    tex_file.write_text(tex_content, encoding="utf-8")

    # pdflatex → PDF
    compiler = "pdflatex" if shutil.which("pdflatex") else ("latex" if shutil.which("latex") else None)
    if not compiler:
        return False

    try:
        result = subprocess.run(
            [compiler, "-interaction=nonstopmode", "-output-directory", str(tmpdir), str(tex_file)],
            capture_output=True, text=True, timeout=60,
        )

        if result.returncode != 0:
            log_file = tmpdir / "input.log"
            log = log_file.read_text(errors="replace") if log_file.exists() else result.stdout + result.stderr
            print(f"[{compiler}-Fehler]\n{_extract_latex_error(log)}")
            return False

        if compiler == "pdflatex":
            # PDF → SVG via dvisvgm --pdf
            pdf_file = tmpdir / "input.pdf"
            svg_tmp  = tmpdir / "input.svg"

            if shutil.which("dvisvgm"):
                r2 = subprocess.run(
                    ["dvisvgm", "--pdf", "--no-fonts", "--exact", f"--output={svg_tmp}", str(pdf_file)],
                    capture_output=True, text=True, timeout=60,
                )
                if r2.returncode != 0 or not svg_tmp.exists():
                    # dvisvgm < 2.x hat kein --pdf, versuche Inkscape
                    if shutil.which("inkscape"):
                        subprocess.run(
                            ["inkscape", "--export-type=svg", f"--export-filename={svg_tmp}", str(pdf_file)],
                            capture_output=True, timeout=60,
                        )
                    elif shutil.which("pdf2svg"):
                        subprocess.run(["pdf2svg", str(pdf_file), str(svg_tmp)], capture_output=True, timeout=60)
                    else:
                        print(f"[dvisvgm-Fehler] {r2.stderr.strip()}")
                        return False
            elif shutil.which("inkscape"):
                subprocess.run(
                    ["inkscape", "--export-type=svg", f"--export-filename={svg_tmp}", str(pdf_file)],
                    capture_output=True, timeout=60,
                )
            elif shutil.which("pdf2svg"):
                subprocess.run(["pdf2svg", str(pdf_file), str(svg_tmp)], capture_output=True, timeout=60)
            else:
                print("[Fehler] Kein PDF→SVG Konverter (dvisvgm/inkscape/pdf2svg) gefunden.")
                return False

        else:
            # latex → DVI → SVG
            dvi_file = tmpdir / "input.dvi"
            svg_tmp  = tmpdir / "input.svg"
            r2 = subprocess.run(
                ["dvisvgm", "--no-fonts", "--exact", f"--output={svg_tmp}", str(dvi_file)],
                capture_output=True, text=True, timeout=60,
            )
            if r2.returncode != 0:
                print(f"[dvisvgm-Fehler] {r2.stderr.strip()}")
                return False

        if not svg_tmp.exists():
            print("[Fehler] SVG-Datei wurde nicht erzeugt.")
            return False

        # Farbe nachkorrigieren
        css = rgb_to_css(r, g, b)
        if (r, g, b) != (0, 0, 0):
            patch_svg_color(svg_tmp, css)

        shutil.copy(svg_tmp, out_path)
        return True

    except subprocess.TimeoutExpired:
        print("[Fehler] Zeitüberschreitung.")
        return False
    except Exception as e:
        print(f"[Fehler] {e}")
        return False


# ──────────────────────────────────────────────────────────────────────────────
# Backend 2: matplotlib  (Fallback)
# ──────────────────────────────────────────────────────────────────────────────

def convert_with_matplotlib(snippet: str, out_path: Path, color_rgb) -> bool:
    try:
        import matplotlib
        matplotlib.use("svg")
        import matplotlib.pyplot as plt

        r, g, b = color_rgb
        css_color = rgb_to_css(r, g, b)

        s = snippet.strip()

        # \begin{...} Umgebungen kann matplotlib nicht rendern
        if re.search(r"\\begin\s*\{(?!array)", s):
            print("[matplotlib] Umgebungen nicht unterstützt — übersprungen.")
            return False

        # In math mode wrappen
        if not s.startswith("$"):
            math_str = f"${s}$"
        else:
            math_str = s

        fig = plt.figure(figsize=(8, 2))
        fig.patch.set_alpha(0)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_axis_off()
        ax.patch.set_alpha(0)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)

        txt = ax.text(
            0.5, 0.5,
            math_str,
            ha="center", va="center",
            fontsize=32,
            color=css_color,
            transform=ax.transAxes,
        )

        # Renderer ermitteln — kompatibel mit allen matplotlib-Versionen
        fig.canvas.draw()
        try:
            renderer = fig.canvas.get_renderer()
        except AttributeError:
            from matplotlib.backends.backend_svg import FigureCanvasSVG
            import io
            buf = io.BytesIO()
            fig.savefig(buf, format="svg", transparent=True, bbox_inches="tight", pad_inches=0.05)
            buf.seek(0)
            out_path.write_bytes(buf.read())
            plt.close(fig)
            return True

        bbox = txt.get_window_extent(renderer=renderer)
        if bbox.width > 0 and bbox.height > 0:
            bbox_in = bbox.transformed(fig.dpi_scale_trans.inverted())
            fig.set_size_inches(max(bbox_in.width + 0.2, 0.5), max(bbox_in.height + 0.2, 0.3))

        plt.savefig(str(out_path), format="svg", transparent=True, bbox_inches="tight", pad_inches=0.05)
        plt.close(fig)
        return True

    except Exception as e:
        print(f"[matplotlib-Fehler] {e}")
        return False


# ──────────────────────────────────────────────────────────────────────────────
# Backend-Erkennung
# ──────────────────────────────────────────────────────────────────────────────

def detect_best_backend(deps: dict) -> str:
    has_latex = deps.get("pdflatex") or deps.get("latex")
    has_svg   = deps.get("dvisvgm") or deps.get("inkscape") or deps.get("pdf2svg")
    if has_latex and has_svg:
        return "latex+dvisvgm"
    if deps.get("matplotlib"):
        return "matplotlib"
    return "none"


# ──────────────────────────────────────────────────────────────────────────────
# Hauptprogramm
# ──────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Konvertiert LaTeX-Snippets in transparente SVG-Dateien.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input",   default="input.tex",   help="Eingabedatei (Standard: input.tex)")
    parser.add_argument("--output",  default="output_svgs", help="Ausgabeordner (Standard: output_svgs/)")
    parser.add_argument("--color",   default="black",       help="Textfarbe, z.B. '#ff0000', 'blue'")
    parser.add_argument("--dpi",     default=300, type=int, help="Render-DPI (Standard: 300)")
    parser.add_argument("--backend", choices=["auto", "latex", "matplotlib"], default="auto")
    parser.add_argument("--list-deps", action="store_true", help="Abhängigkeiten anzeigen")

    args = parser.parse_args()
    deps = check_dependencies()

    if args.list_deps:
        print("\n── Verfügbare Abhängigkeiten ─────────────────────────")
        for name, available in sorted(deps.items()):
            print(f"  {'✓' if available else '✗'}  {name}")
        print(f"\nBestes Backend: {detect_best_backend(deps)}")
        print("──────────────────────────────────────────────────────\n")
        sys.exit(0)

    if args.backend == "auto":
        backend = detect_best_backend(deps)
    elif args.backend == "latex":
        backend = "latex+dvisvgm"
    else:
        backend = "matplotlib"

    if backend == "none":
        print(
            "[Fehler] Kein Backend gefunden.\n"
            "  • MiKTeX: https://miktex.org/download\n"
            "  • pip install matplotlib\n"
        )
        sys.exit(1)

    print(f"[Info] Backend: {backend}")

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[Fehler] Eingabedatei nicht gefunden: {input_path}")
        sys.exit(1)

    snippets = parse_latex_file(input_path)
    if not snippets:
        print("[Fehler] Keine LaTeX-Snippets gefunden.")
        sys.exit(1)

    print(f"[Info] {len(snippets)} Snippet(s) gefunden.")

    color_rgb = color_to_rgb_tuple(args.color)
    output_dir = Path(args.output)
    prepare_output_dir(output_dir)

    success_count = 0
    width = len(str(len(snippets)))

    for i, snippet in enumerate(snippets, start=1):
        name = f"latex_{i:0{width}d}.svg"
        out_path = output_dir / name
        preview = snippet[:60].replace("\n", " ")
        print(f"  [{i}/{len(snippets)}] {name}  ← {preview}{'…' if len(snippet) > 60 else ''}")

        ok = False

        if backend == "latex+dvisvgm":
            with tempfile.TemporaryDirectory() as tmpdir:
                ok = convert_with_pdflatex_dvisvgm(snippet, out_path, color_rgb, Path(tmpdir))
            if not ok and deps.get("matplotlib"):
                print("    → Fallback auf matplotlib …")
                ok = convert_with_matplotlib(snippet, out_path, color_rgb)
        else:
            ok = convert_with_matplotlib(snippet, out_path, color_rgb)

        if ok:
            print(f"    ✓ gespeichert ({out_path.stat().st_size:,} Bytes)")
            success_count += 1
        else:
            print(f"    ✗ FEHLER — '{name}' konnte nicht erstellt werden.")

    print(f"\n── Ergebnis ──────────────────────────────────────────")
    print(f"  {success_count}/{len(snippets)} SVGs erfolgreich erstellt")
    print(f"  Ausgabeordner: {output_dir.resolve()}")
    print("──────────────────────────────────────────────────────")

    if success_count < len(snippets):
        sys.exit(1)


if __name__ == "__main__":
    main()