#!/usr/bin/env python3
"""
latex2svg — Konvertiert LaTeX-Ausdrücke in transparente, skalierbare SVGs.

Verwendung:
    python latex2svg.py [optionen]

Dateiformat:
    Snippets in der Eingabedatei mit $ auf einer eigenen Zeile trennen:

        E = mc^2
        $
        \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}
        $
        \\begin{align} ... \\end{align}
"""

import argparse
import importlib
import shutil
import subprocess
import sys
import tempfile
import re
from pathlib import Path


# ──────────────────────────────────────────────────────────────────────────────
# Google Sheets Punktgrößen → LaTeX pt
# ──────────────────────────────────────────────────────────────────────────────
DEFAULT_FONT_SIZE_PT = 11


def sheets_pt_to_latex(pt: float) -> str:
    leading = round(pt * 1.2, 1)
    return f"\\fontsize{{{pt}}}{{{leading}}}\\selectfont"


def inject_svg_dimensions(svg_path: Path, font_pt: float) -> None:
    """
    Setzt explizite width/height im <svg>-Tag (in px, 96dpi-Basis),
    behält viewBox → bleibt unendlich skalierbar.
    Bugfix: nur Attribute im öffnenden <svg ...> Tag anfassen,
    nicht stroke-width oder andere width-Vorkommen.
    """
    content = svg_path.read_text(encoding="utf-8")

    # viewBox aus dem SVG-Tag lesen
    vb_match = re.search(r"viewBox=[\"']([^\"']+)[\"']", content)
    if not vb_match:
        return

    try:
        parts = vb_match.group(1).split()
        vb_w = float(parts[2])
        vb_h = float(parts[3])
    except (IndexError, ValueError):
        return

    # dvisvgm: viewBox-Einheiten sind bp (big points = 1/72 inch)
    # 1bp = 96/72 px = 1.3333px am Bildschirm
    scale = font_pt / DEFAULT_FONT_SIZE_PT
    px_w  = round(vb_w * 1.3333 * scale, 2)
    px_h  = round(abs(vb_h) * 1.3333 * scale, 2)

    # Den öffnenden <svg ...> Block isolieren und dort nur width/height setzen
    svg_tag_match = re.search(r"<svg\b([^>]*)>", content, re.DOTALL)
    if not svg_tag_match:
        return

    attrs = svg_tag_match.group(1)

    # width/height aus den Attributen entfernen (falls vorhanden)
    attrs = re.sub(r'\s+width=["\'][^"\']*["\']', '', attrs)
    attrs = re.sub(r'\s+height=["\'][^"\']*["\']', '', attrs)

    # Neu einfügen
    new_tag = f'<svg width="{px_w}px" height="{px_h}px"{attrs}>'
    content  = content[:svg_tag_match.start()] + new_tag + content[svg_tag_match.end():]

    svg_path.write_text(content, encoding="utf-8")


# ──────────────────────────────────────────────────────────────────────────────
# Hilfsfunktionen
# ──────────────────────────────────────────────────────────────────────────────

def check_dependencies() -> dict:
    deps = {}
    for tool in ("latex", "pdflatex", "dvisvgm", "pdf2svg", "inkscape", "magick", "convert"):
        deps[tool] = shutil.which(tool) is not None
    for pkg in ("matplotlib", "cairosvg", "PySide6", "PyQt6", "PyQt5"):
        try:
            __import__(pkg)
            deps[pkg] = True
        except Exception:
            deps[pkg] = False
    return deps


def color_to_rgb_tuple(color: str):
    color = color.strip()
    named = {
        "black":     (0, 0, 0),         "white":     (1, 1, 1),
        "red":       (1, 0, 0),         "green":     (0, 0.502, 0),
        "blue":      (0, 0, 1),         "cyan":      (0, 1, 1),
        "magenta":   (1, 0, 1),         "yellow":    (1, 1, 0),
        "gray":      (0.5, 0.5, 0.5),   "darkgray":  (0.25, 0.25, 0.25),
        "lightgray": (0.75, 0.75, 0.75),"orange":    (1, 0.647, 0),
        "purple":    (0.502, 0, 0.502), "violet":    (0.502, 0, 1),
        "brown":     (0.647, 0.165, 0.165), "olive": (0.502, 0.502, 0),
        "teal":      (0, 0.502, 0.502), "lime":      (0, 1, 0),
        "pink":      (1, 0.753, 0.796),
        "b1":        (0xf8/255, 0x87/255, 0x01/255),   # #f88701
        "m1":        (0xd9/255, 0xd9/255, 0xd0/255),   # #d9d9d0
    }
    if color.lower() in named:
        return named[color.lower()]

    hex_match = re.fullmatch(r"#([0-9a-fA-F]{3,8})", color)
    if hex_match:
        h = hex_match.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) >= 6:
            return (int(h[0:2], 16)/255, int(h[2:4], 16)/255, int(h[4:6], 16)/255)

    rgb_match = re.fullmatch(
        r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*[\d.]+)?\s*\)", color)
    if rgb_match:
        vals = [float(rgb_match.group(i)) for i in range(1, 4)]
        if any(v > 1.0 for v in vals):
            vals = [v / 255 for v in vals]
        return tuple(vals)

    print(f"[Warnung] Farbe '{color}' nicht erkannt — verwende 'black'.")
    return (0, 0, 0)


def rgb_to_hex(r, g, b) -> str:
    """CSS Hex-Farbe — funktioniert überall (matplotlib, SVG-Patches)."""
    return f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"


def rgb_to_latex_definecolor(r, g, b) -> str:
    return f"\\definecolor{{usercolor}}{{rgb}}{{{r:.4f},{g:.4f},{b:.4f}}}"


def parse_latex_file(filepath: Path) -> list:
    text = filepath.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^\s*\$\s*$", text)
    return [p.strip() for p in parts if p.strip()]


def prepare_output_dir(output_dir: Path) -> None:
    """Leert den Ausgabeordner, behält aber .gitignore und .git*-Dateien."""
    if output_dir.exists():
        for item in output_dir.iterdir():
            if item.name.startswith(".git"):
                continue
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
    else:
        output_dir.mkdir(parents=True)
    print(f"[Info] Ausgabeordner bereinigt: {output_dir}")


def patch_svg_color(svg_path: Path, hex_color: str) -> None:
    content = svg_path.read_text(encoding="utf-8")
    # Nur im SVG-Inhalt, nicht in Attributnamen
    patterns = [
        (r"fill='#000000'",    f"fill='{hex_color}'"),
        (r'fill="#000000"',    f'fill="{hex_color}"'),
        (r"fill='black'",      f"fill='{hex_color}'"),
        (r'fill="black"',      f'fill="{hex_color}"'),
        (r"fill:#000000\b",    f"fill:{hex_color}"),
        (r"fill:black\b",      f"fill:{hex_color}"),
        (r"stroke='#000000'",  f"stroke='{hex_color}'"),
        (r'stroke="#000000"',  f'stroke="{hex_color}"'),
        (r"stroke='black'",    f"stroke='{hex_color}'"),
        (r'stroke="black"',    f'stroke="{hex_color}"'),
        (r"stroke:#000000\b",  f"stroke:{hex_color}"),
        (r"stroke:black\b",    f"stroke:{hex_color}"),
    ]
    for pattern, replacement in patterns:
        content = re.sub(pattern, replacement, content)
    svg_path.write_text(content, encoding="utf-8")


def extract_svg_dimensions(svg_path: Path) -> tuple:
    """
    Extrahiert width und height aus dem SVG-Tag (in px).
    Rückgabe: (width, height) als floats, oder (None, None) falls nicht vorhanden
    """
    content = svg_path.read_text(encoding="utf-8")
    
    # width und height aus dem SVG-Tag auslesen
    width_match = re.search(r'width=["\']([^"\']+)(?:px)?["\']', content)
    height_match = re.search(r'height=["\']([^"\']+)(?:px)?["\']', content)
    
    try:
        width = float(width_match.group(1)) if width_match else None
        height = float(height_match.group(1)) if height_match else None
        return (width, height)
    except ValueError:
        return (None, None)


def render_svg_to_png_with_qt(svg_path: Path, png_path: Path, png_dpi: int) -> bool:
    """Rendert ein SVG mit QtSvg direkt in eine transparente PNG-Datei."""
    qt_imports = None
    for variant in ("PySide6", "PyQt6", "PyQt5"):
        try:
            qtcore = importlib.import_module(f"{variant}.QtCore")
            qtgui = importlib.import_module(f"{variant}.QtGui")
            qtsvg = importlib.import_module(f"{variant}.QtSvg")
            qt_imports = (
                getattr(qtcore, "QByteArray"),
                getattr(qtcore, "QRectF"),
                getattr(qtcore, "Qt"),
                getattr(qtgui, "QImage"),
                getattr(qtgui, "QPainter"),
                getattr(qtsvg, "QSvgRenderer"),
            )
            break
        except Exception:
            continue

    if qt_imports is None:
        return False

    QByteArray, QRectF, Qt, QImage, QPainter, QSvgRenderer = qt_imports
    try:
        renderer = QSvgRenderer(QByteArray(svg_path.read_bytes()))
        if hasattr(renderer, "isValid") and not renderer.isValid():
            return False

        size = renderer.defaultSize()
        width = max(1, int(round(size.width())))
        height = max(1, int(round(size.height())))

        if width <= 1 or height <= 1:
            vb_w, vb_h = extract_svg_dimensions(svg_path)
            if vb_w and vb_h:
                width = max(1, int(round(vb_w)))
                height = max(1, int(round(vb_h)))

        fmt = getattr(QImage, "Format_ARGB32", None)
        if fmt is None:
            fmt = QImage.Format.Format_ARGB32

        scale = max(1.0, float(png_dpi) / 96.0)
        hi_w = max(1, int(round(width * scale)))
        hi_h = max(1, int(round(height * scale)))

        image = QImage(hi_w, hi_h, fmt)
        image.fill(0)
        dots_per_meter = max(1, int(round(png_dpi / 0.0254)))
        image.setDotsPerMeterX(dots_per_meter)
        image.setDotsPerMeterY(dots_per_meter)

        painter = QPainter(image)
        try:
            antialias = getattr(QPainter, "Antialiasing", None)
            text_antialias = getattr(QPainter, "TextAntialiasing", None)
            smooth_pixmap = getattr(QPainter, "SmoothPixmapTransform", None)
            if antialias is not None:
                painter.setRenderHint(antialias, True)
            if text_antialias is not None:
                painter.setRenderHint(text_antialias, True)
            if smooth_pixmap is not None:
                painter.setRenderHint(smooth_pixmap, True)
            renderer.render(painter, QRectF(0, 0, hi_w, hi_h))
        finally:
            painter.end()

        return image.save(str(png_path))
    except Exception as e:
        print(f"    [QtSvg-Fehler] {e}")
        return False


def svg_to_png(svg_path: Path, png_path: Path, png_dpi: int) -> bool:
    """
    Konvertiert SVG zu PNG mit erhaltenen Dimensionen und Transparenz.
    Versucht zuerst cairosvg, dann ImageMagick, dann Fallback.
    """
    try:
        # Versuche cairosvg; auf Windows kann der Import an fehlendem Cairo scheitern.
        try:
            import cairosvg
        except Exception:
            cairosvg = None

        if cairosvg is not None:
            # Mit frei wählbarer DPI rendern
            cairosvg.svg2png(
                bytestring=svg_path.read_bytes(),
                write_to=str(png_path),
                dpi=png_dpi,
            )
            return True
    except Exception as e:
        print(f"    [cairosvg-Fehler] {e}")

    # Inkscape rendert Text meist zuverlässiger als QtSvg.
    if shutil.which("inkscape"):
        try:
            subprocess.run(
                [
                    "inkscape",
                    str(svg_path),
                    f"--export-filename={png_path}",
                    "--export-type=png",
                    f"--export-dpi={png_dpi}",
                    "--export-area-drawing",
                ],
                capture_output=True, timeout=30, check=True,
            )
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    
    # Fallback: ImageMagick (convert oder magick command)
    if shutil.which("convert"):
        try:
            subprocess.run(
                ["convert", "-density", str(png_dpi), str(svg_path), "-background", "none", str(png_path)],
                capture_output=True, timeout=30, check=True
            )
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    
    if shutil.which("magick"):
        try:
            subprocess.run(
                ["magick", "-density", str(png_dpi), str(svg_path), "-background", "none", str(png_path)],
                capture_output=True, timeout=30, check=True
            )
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass

    # Letzter Versuch: QtSvg direkt. Das ist schnell, kann aber manche Text-Glyphen schlechter rendern.
    if render_svg_to_png_with_qt(svg_path, png_path, png_dpi):
        return True
    
    print(f"    [Warnung] Kein brauchbarer SVG→PNG Konverter gefunden. Installiere z.B. PySide6, cairosvg oder ImageMagick.")
    return False


def convert_with_matplotlib_png(snippet: str, out_path: Path, color_rgb, font_pt: float) -> bool:
    """PNG-Fallback direkt aus dem LaTeX-Snippet, falls SVG→PNG-Konverter fehlen."""
    try:
        import matplotlib
        matplotlib.use("agg")
        import matplotlib.pyplot as plt

        r, g, b = color_rgb
        hex_color = rgb_to_hex(r, g, b)
        s = sanitize_snippet(snippet)

        if re.search(r"\\begin\s*\{(?!array)", s):
            print("[matplotlib] Umgebungen nicht unterstützt — übersprungen.")
            return False

        math_str = s if s.startswith("$") else f"${s}$"

        fig = plt.figure(figsize=(8, 2))
        fig.patch.set_alpha(0)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_axis_off()
        ax.patch.set_alpha(0)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)

        txt = ax.text(
            0.5, 0.5, math_str,
            ha="center", va="center",
            fontsize=font_pt,
            color=hex_color,
            transform=ax.transAxes,
        )

        fig.canvas.draw()
        try:
            renderer_getter = getattr(fig.canvas, "get_renderer", None)
            if renderer_getter is not None:
                bbox = txt.get_window_extent(renderer=renderer_getter())
                if bbox.width > 0 and bbox.height > 0:
                    bbox_in = bbox.transformed(fig.dpi_scale_trans.inverted())
                    fig.set_size_inches(max(bbox_in.width + 0.2, 0.5), max(bbox_in.height + 0.2, 0.3))
        except Exception:
            pass

        plt.savefig(str(out_path), format="png", transparent=True, bbox_inches="tight", pad_inches=0.05, dpi=300)
        plt.close(fig)
        return True
    except Exception as e:
        print(f"[matplotlib-PNG-Fehler] {e}")
        return False


def _extract_latex_error(log: str) -> str:
    lines = log.splitlines()
    errors = [l for l in lines if l.startswith("!") or "Error" in l or "undefined" in l.lower()]
    return "\n".join(errors[:10]) if errors else log[-800:]


# ──────────────────────────────────────────────────────────────────────────────
# LaTeX-Templates
# ──────────────────────────────────────────────────────────────────────────────

TEMPLATE_BASE = r"""\documentclass[12pt,border=4pt]{{standalone}}
\usepackage{{amsmath,amssymb,amsfonts,mathtools}}
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{xcolor}}
{definecolor}
\begin{{document}}
\color{{usercolor}}
{fontsize_cmd}
{body}
\end{{document}}
"""

# Umgebungen die direkt im Dokument stehen (ohne $ drum herum)
DISPLAY_ENVS = {
    "align", "align*", "aligned",
    "equation", "equation*",
    "gather", "gather*", "gathered",
    "multline", "multline*",
    "flalign", "flalign*",
    "split",
}


def sanitize_snippet(snippet: str) -> str:
    """
    Bereinigt häufige Fehler in Snippets:
    - Entfernt &= außerhalb von align-Umgebungen (& ist nur in tabular/align gültig)
    - Ersetzt \text{...} robust durch \mathrm{...}, damit Text in allen Renderpfaden sichtbar bleibt
    """
    s = snippet.strip()

    # Manche Renderpfade verlieren \text{...}; \mathrm{...} bleibt zuverlässig sichtbar.
    def _text_to_mathrm(match):
        content = match.group(1)
        # In Math-Mode explizite Leerzeichen setzen.
        content = content.replace(" ", r"\ ")
        return rf"\mathrm{{{content}}}"

    s = re.sub(r"\\text\{([^{}]*)\}", _text_to_mathrm, s)

    # Kein \begin{align} aber & vorhanden → & entfernen
    if "&" in s and not re.search(r"\\begin\s*\{", s):
        s = s.replace("&", "")
    return s


def build_tex(snippet: str, definecolor: str, fontsize_cmd: str) -> str:
    s = sanitize_snippet(snippet)

    if s.startswith("$"):
        body = s
    else:
        env_match = re.search(r"\\begin\s*\{([^}]+)}", s)
        if env_match:
            env_name = env_match.group(1).strip()
            if env_name in DISPLAY_ENVS:
                body = s                            # direkt ins Dokument
            else:
                body = f"$\\displaystyle {s} $"    # pmatrix, bmatrix, cases …
        else:
            body = f"$\\displaystyle {s} $"        # normaler Ausdruck

    return TEMPLATE_BASE.format(
        definecolor=definecolor,
        fontsize_cmd=fontsize_cmd,
        body=body,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Backend 1: pdflatex + dvisvgm
# ──────────────────────────────────────────────────────────────────────────────

def convert_with_pdflatex_dvisvgm(
    snippet: str, out_path: Path, color_rgb, tmpdir: Path, font_pt: float
) -> bool:
    r, g, b   = color_rgb
    definecolor  = rgb_to_latex_definecolor(r, g, b)
    fontsize_cmd = sheets_pt_to_latex(font_pt)
    tex_content  = build_tex(snippet, definecolor, fontsize_cmd)

    tex_file = tmpdir / "input.tex"
    tex_file.write_text(tex_content, encoding="utf-8")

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

        svg_tmp = tmpdir / "input.svg"

        if compiler == "pdflatex":
            pdf_file = tmpdir / "input.pdf"
            if shutil.which("dvisvgm"):
                r2 = subprocess.run(
                    ["dvisvgm", "--pdf", "--no-fonts", "--exact", f"--output={svg_tmp}", str(pdf_file)],
                    capture_output=True, text=True, timeout=60,
                )
                if r2.returncode != 0 or not svg_tmp.exists():
                    if shutil.which("inkscape"):
                        subprocess.run(
                            ["inkscape", "--export-type=svg", f"--export-filename={svg_tmp}", str(pdf_file)],
                            capture_output=True, timeout=60,
                        )
                    elif shutil.which("pdf2svg"):
                        subprocess.run(["pdf2svg", str(pdf_file), str(svg_tmp)],
                                       capture_output=True, timeout=60)
                    else:
                        print(f"[dvisvgm-Fehler] {r2.stderr.strip()}")
                        return False
            elif shutil.which("inkscape"):
                subprocess.run(
                    ["inkscape", "--export-type=svg", f"--export-filename={svg_tmp}", str(pdf_file)],
                    capture_output=True, timeout=60,
                )
            elif shutil.which("pdf2svg"):
                subprocess.run(["pdf2svg", str(pdf_file), str(svg_tmp)],
                               capture_output=True, timeout=60)
            else:
                print("[Fehler] Kein PDF→SVG Konverter gefunden.")
                return False
        else:
            dvi_file = tmpdir / "input.dvi"
            r2 = subprocess.run(
                ["dvisvgm", "--no-fonts", "--exact", f"--output={svg_tmp}", str(dvi_file)],
                capture_output=True, text=True, timeout=60,
            )
            if r2.returncode != 0:
                print(f"[dvisvgm-Fehler] {r2.stderr.strip()}")
                return False

        if not svg_tmp.exists():
            print("[Fehler] SVG nicht erzeugt.")
            return False

        if (r, g, b) != (0, 0, 0):
            patch_svg_color(svg_tmp, rgb_to_hex(r, g, b))

        inject_svg_dimensions(svg_tmp, font_pt)
        shutil.copy(svg_tmp, out_path)
        return True

    except subprocess.TimeoutExpired:
        print("[Fehler] Zeitüberschreitung.")
        return False
    except Exception as e:
        print(f"[Fehler] {e}")
        return False


# ──────────────────────────────────────────────────────────────────────────────
# Backend 2: matplotlib (Fallback)
# ──────────────────────────────────────────────────────────────────────────────

def convert_with_matplotlib(snippet: str, out_path: Path, color_rgb, font_pt: float) -> bool:
    try:
        import matplotlib
        matplotlib.use("svg")
        import matplotlib.pyplot as plt

        r, g, b   = color_rgb
        hex_color = rgb_to_hex(r, g, b)   # matplotlib akzeptiert #rrggbb problemlos
        s = sanitize_snippet(snippet)

        if re.search(r"\\begin\s*\{(?!array)", s):
            print("[matplotlib] Umgebungen nicht unterstützt — übersprungen.")
            return False

        math_str = s if s.startswith("$") else f"${s}$"

        fig = plt.figure(figsize=(8, 2))
        fig.patch.set_alpha(0)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_axis_off()
        ax.patch.set_alpha(0)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)

        txt = ax.text(
            0.5, 0.5, math_str,
            ha="center", va="center",
            fontsize=font_pt,
            color=hex_color,
            transform=ax.transAxes,
        )

        fig.canvas.draw()
        try:
            renderer_getter = getattr(fig.canvas, "get_renderer", None)
            if renderer_getter is None:
                raise AttributeError("get_renderer not available")
            renderer = renderer_getter()
            bbox = txt.get_window_extent(renderer=renderer)
            if bbox.width > 0 and bbox.height > 0:
                bbox_in = bbox.transformed(fig.dpi_scale_trans.inverted())
                fig.set_size_inches(max(bbox_in.width + 0.2, 0.5), max(bbox_in.height + 0.2, 0.3))
        except AttributeError:
            pass

        plt.savefig(str(out_path), format="svg", transparent=True,
                    bbox_inches="tight", pad_inches=0.05)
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
        description="Konvertiert LaTeX-Snippets in transparente PNG- oder SVG-Dateien.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input",     default="input.tex",   help="Eingabedatei (Standard: input.tex)")
    parser.add_argument("--output",    default="output_svgs", help="Ausgabeordner (Standard: output_svgs/)")
    parser.add_argument("--color",     default="m1",       help="Textfarbe, z.B. '#ff0000', 'blue', 'b1' (#f88701), 'm1' (#d9d9d0)")
    parser.add_argument("--font-size", default=11.0, type=float,
                        help="Schriftgröße in Google Sheets Punkten (Standard: 11)")
    parser.add_argument("--png-dpi", default=1200, type=int,
                        help="PNG-Renderqualität in DPI; erhöht nur die interne Rasterauflösung (Standard: 1200)")
    parser.add_argument("--backend",   choices=["auto", "latex", "matplotlib"], default="auto")
    parser.add_argument("--format",    choices=["png", "svg", "both"], default="png",
                        help="Ausgabeformat: png (Standard), svg, oder both")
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
        print("[Fehler] Kein Backend gefunden.\n  • MiKTeX: https://miktex.org/download\n  • pip install matplotlib")
        sys.exit(1)

    font_pt = args.font_size
    print(f"[Info] Backend:      {backend}")
    print(f"[Info] Schriftgröße: {font_pt}pt (Google Sheets)")
    print(f"[Info] PNG-DPI:      {args.png_dpi}")
    print(f"[Info] Format:       {args.format}")

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[Fehler] Eingabedatei nicht gefunden: {input_path}")
        sys.exit(1)

    snippets = parse_latex_file(input_path)
    if not snippets:
        print("[Fehler] Keine Snippets gefunden.")
        sys.exit(1)

    print(f"[Info] {len(snippets)} Snippet(s) gefunden.")

    color_rgb  = color_to_rgb_tuple(args.color)
    output_dir = Path(args.output)
    prepare_output_dir(output_dir)

    success_count = 0
    width = len(str(len(snippets)))

    for i, snippet in enumerate(snippets, start=1):
        # Erzeuge SVG zuerst (immer, selbst wenn nur PNG gewünscht ist)
        svg_name  = f"latex_{i:0{width}d}.svg"
        svg_path  = output_dir / svg_name
        png_path  = output_dir / f"latex_{i:0{width}d}.png"
        preview   = snippet[:60].replace("\n", " ")
        print(f"  [{i}/{len(snippets)}] {svg_name}  ← {preview}{'…' if len(snippet) > 60 else ''}")

        ok = False
        png_ok = False
        if backend == "latex+dvisvgm":
            with tempfile.TemporaryDirectory() as tmpdir:
                ok = convert_with_pdflatex_dvisvgm(snippet, svg_path, color_rgb, Path(tmpdir), font_pt)
            if not ok and deps.get("matplotlib"):
                print("    → Fallback auf matplotlib …")
                ok = convert_with_matplotlib(snippet, svg_path, color_rgb, font_pt)
        else:
            ok = convert_with_matplotlib(snippet, svg_path, color_rgb, font_pt)

        if ok:
            print(f"    ✓ SVG gespeichert ({svg_path.stat().st_size:,} Bytes)")
            if args.format == "svg":
                success_count += 1
                continue

            # Konvertiere zu PNG wenn gewünscht
            png_ok = svg_to_png(svg_path, png_path, args.png_dpi)
            if png_ok:
                print(f"    ✓ PNG gespeichert ({png_path.stat().st_size:,} Bytes)")
                success_count += 1
            else:
                print(f"    ✗ PNG-Konvertierung fehlgeschlagen")

            # Keine Zwischen-SVGs behalten, wenn nur PNG gewünscht ist
            if args.format == "png" and png_ok and svg_path.exists():
                svg_path.unlink()

            if args.format == "both" and png_ok:
                # SVG und PNG existieren
                pass
        else:
            print(f"    ✗ FEHLER — Datei konnte nicht erstellt werden.")

    print(f"\n── Ergebnis ──────────────────────────────────────────")
    if args.format == "png":
        print(f"  {success_count}/{len(snippets)} PNGs erfolgreich erstellt")
    elif args.format == "svg":
        print(f"  {success_count}/{len(snippets)} SVGs erfolgreich erstellt")
    else:
        print(f"  {success_count}/{len(snippets)} Dateien erfolgreich erstellt")
    print(f"  Ausgabeordner: {output_dir.resolve()}")
    print("──────────────────────────────────────────────────────")

    if success_count < len(snippets):
        sys.exit(1)


if __name__ == "__main__":
    main()