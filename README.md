<div align="center">

<br/>

<table border="0" cellspacing="0" cellpadding="0">
  <tr>
    <td valign="middle" align="center">
      <img src="logo.svg" width="72" height="108" alt="RTF Fox Logo" />
    </td>
    <td width="16"></td>
    <td valign="middle" align="left">
      <strong>Team 20092: RTF &mdash; Robotic Tech Frox</strong><br/>
      <sub>P&nbsp;R&nbsp;E&nbsp;S&nbsp;E&nbsp;N&nbsp;T&nbsp;S&nbsp;.&nbsp;.&nbsp;.</sub>
    </td>
  </tr>
</table>

<br/>

<img src="https://readme-typing-svg.demolab.com?font=Manrope&weight=800&size=52&pause=999999&color=FFFFFF&center=true&vCenter=true&width=600&height=80&lines=FroxTex" alt="FroxTex" />

<img width="60" src="https://raw.githubusercontent.com/andreasbm/readme/master/assets/lines/colored.png" alt="divider"/>

<br/>

</div>

# FroxTex

Konvertiert LaTeX-Snippets in **transparente, unendlich skalierbare SVG-Dateien**.

## Installation (Windows)

### Schritt 1 — Python
Falls noch nicht installiert: https://www.python.org/downloads/  
Bei der Installation **„Add Python to PATH"** aktivieren.

### Schritt 2 — LaTeX (empfohlen, für volles Backend)

**MiKTeX** installieren → https://miktex.org/download  
`dvisvgm` ist bei MiKTeX bereits enthalten. Nach der Installation **Windows neu starten**,
damit `latex` und `dvisvgm` im PATH verfügbar sind.

Danach prüfen (in `cmd` oder PowerShell):
```cmd
latex --version
dvisvgm --version
```

### Schritt 3 — Python-Pakete

```cmd
pip install matplotlib
```

> `matplotlib` wird als automatischer Fallback genutzt, falls LaTeX nicht verfügbar ist.

### Schnelltest

```cmd
python froxtex.py --list-deps
```

Gibt an, welche Backends erkannt wurden und welches verwendet wird.

---

## Verwendung

```cmd
:: Standard (liest input.tex, schreibt nach output_svgs/)
python froxtex.py

:: Mit eigener Farbe
python froxtex.py --color "#e63946"
python froxtex.py --color "blue"
python froxtex.py --color "rgb(100, 200, 50)"

:: Eigene Dateipfade (Windows-Pfade funktionieren direkt)
python froxtex.py --input meine_formeln.tex --output meine_svgs\
python froxtex.py --input C:\Users\Du\formeln.tex --output C:\Users\Du\svgs\

:: Verfügbare Backends prüfen
python froxtex.py --list-deps

:: Bestimmtes Backend erzwingen
python froxtex.py --backend matplotlib
python froxtex.py --backend latex
```

## Eingabedatei-Format (`input.tex`)

LaTeX-Snippets werden durch ein einzelnes `$` auf einer eigenen Zeile getrennt:

```tex
E = mc^2
$
\frac{-b \pm \sqrt{b^2 - 4ac}}{2a}
$
\begin{pmatrix} a & b \\ c & d \end{pmatrix}
$
\sum_{n=1}^{\infty} \frac{1}{n^2} = \frac{\pi^2}{6}
```

Jedes Snippet wird zu einer eigenen SVG-Datei:
```
output_svgs/
├── latex_1.svg
├── latex_2.svg
├── latex_3.svg
└── latex_4.svg
```

> ⚠️ Der Ausgabeordner wird bei **jedem** Aufruf vollständig geleert!

## Unterstützte Farben

| Format      | Beispiel                  |
|-------------|---------------------------|
| Name        | `black`, `red`, `blue`, … |
| Hex         | `#ff0000`, `#f00`         |
| RGB         | `rgb(255, 0, 0)`          |
| RGBA        | `rgba(255, 0, 0, 1.0)`    |

## Backends (automatisch gewählt)

| Backend         | Qualität | LaTeX-Support | Anforderungen               |
|-----------------|----------|---------------|-----------------------------|
| `latex+dvisvgm` | ★★★★★   | Vollständig   | TeX Live / MiKTeX + dvisvgm |
| `matplotlib`    | ★★★☆☆   | Math-Mode     | `pip install matplotlib`    |

Das Tool wählt automatisch das beste verfügbare Backend und fällt bei Fehlern auf das nächste zurück.

## Optionen

```
--input   PATH    Eingabedatei        (Standard: input.tex)
--output  DIR     Ausgabeordner       (Standard: output_svgs/)
--color   COLOR   Textfarbe           (Standard: black)
--dpi     INT     Auflösung           (Standard: 300)
--backend         auto / latex / matplotlib
--list-deps       Abhängigkeiten prüfen
```