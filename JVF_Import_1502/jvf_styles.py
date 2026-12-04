# -*- coding: utf-8 -*-
"""
Symbologie podle Katalogu kartografickych symbolu DTM CR 1.5.0.1 (meritko 1:500).

Pravidla jsou v styly_dtm_1501.json (vygenerovano z xlsx katalogu).
Renderer: pravidlovy (QgsRuleBasedRenderer) - kategorie podle hodnot atributu
+ pravidlo ELSE pro ostatni hodnoty. Kompatibilni s QGIS 3.2 (Python 3.6).
"""

import json
import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from qgis.core import (QgsMarkerSymbol, QgsLineSymbol, QgsFillSymbol,
                       QgsSimpleMarkerSymbolLayer, QgsSvgMarkerSymbolLayer,
                       QgsSimpleLineSymbolLayer, QgsMarkerLineSymbolLayer,
                       QgsSimpleFillSymbolLayer, QgsLinePatternFillSymbolLayer,
                       QgsCentroidFillSymbolLayer, QgsRuleBasedRenderer,
                       QgsSingleSymbolRenderer)

_HERE = os.path.dirname(__file__)
GREY = [128, 128, 128]

# Srafy katalogu: N -> seznam car (dash|None, sirka mm, uhel, rozestup mm, offset mm)
HATCH = {
    1: [(None, 0.13, 45, 3.0, 0.0)],
    2: [(None, 0.13, 45, 1.8, 0.0)],
    3: [(None, 0.13, 45, 3.0, 0.0), (None, 0.13, -45, 3.0, 0.0)],
    4: [(None, 0.13, 90, 3.0, 0.0)],
    5: [(None, 0.13, 90, 1.8, 0.0)],
    6: [(None, 0.13, 0, 1.8, 0.0)],
    7: [([0.5, 0.5], 0.13, 90, 1.5, 4.0)],
    8: [([0.4, 0.4], 0.13, 0, 1.8, 0.0)],
    9: [([0.5, 1.3], 0.5, 45, 1.8, 0.0)],
}

_RULES = None


def rules():
    global _RULES
    if _RULES is None:
        with open(os.path.join(_HERE, "styly_dtm_1501.json"), encoding="utf-8") as f:
            _RULES = json.load(f)["pravidla"]
    return _RULES


def rule_for(code_base, code_suffix):
    return rules().get("{}|{}".format(code_base, code_suffix))


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

class SvgIndex(object):
    """Rekurzivni index SVG souboru ve slozce (klic = nazev souboru malymi pismeny)."""

    def __init__(self, folder):
        self.files = {}
        if folder and os.path.isdir(folder):
            for root, _dirs, names in os.walk(folder):
                for n in names:
                    if n.lower().endswith(".svg"):
                        self.files.setdefault(n.lower(), os.path.join(root, n))

    def get(self, name):
        if not name:
            return None
        return self.files.get(os.path.basename(name).lower())

    def __len__(self):
        return len(self.files)


# ---------------------------------------------------------------------------
# Symboly
# ---------------------------------------------------------------------------

def _qc(rgb, default=None):
    rgb = rgb or default or GREY
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _clear(symbol):
    while symbol.symbolLayerCount():
        symbol.deleteSymbolLayer(0)
    return symbol


def _marker_symbol(svg_path, size, color):
    """Bodovy symbol: SVG, nebo kolecko v barve katalogu, kdyz SVG chybi."""
    sym = _clear(QgsMarkerSymbol())
    if svg_path:
        lyr = QgsSvgMarkerSymbolLayer(svg_path, max(size, 0.8), 0)
        lyr.setFillColor(color)        # jen u parametrizovanych SVG
        lyr.setStrokeColor(color)
    else:
        lyr = QgsSimpleMarkerSymbolLayer()
        lyr.setSize(max(min(size, 3.0), 1.2))
        lyr.setColor(color)
        lyr.setStrokeColor(QColor(40, 40, 40))
        lyr.setStrokeWidth(0.1)
    sym.appendSymbolLayer(lyr)
    return sym


def _simple_line(color, width, line):
    lyr = QgsSimpleLineSymbolLayer(color, width)
    dash = (line or {}).get("dash") or []
    if len(dash) >= 2:
        lyr.setUseCustomDashPattern(True)
        lyr.setCustomDashVector([float(x) for x in dash])
        lyr.setPenCapStyle(Qt.FlatCap)
    return lyr


def _marker_line(svg_path, size, color, line):
    """Opakovany SVG symbol podel linie (interval = opakovani z katalogu)."""
    dash = (line or {}).get("dash") or []
    rep = (line or {}).get("repeat")
    if not rep:
        rep = sum(dash) if dash else 20.0
    lyr = QgsMarkerLineSymbolLayer(True, float(rep))
    lyr.setPlacement(QgsMarkerLineSymbolLayer.Interval)
    if len(dash) >= 2:
        # symbol do mezery za prvni carkou
        lyr.setOffsetAlongLine(float(dash[0]) + float(dash[1]) / 2.0)
    else:
        lyr.setOffsetAlongLine(float(rep) / 2.0)
    lyr.setSubSymbol(_marker_symbol(svg_path, size, color))
    return lyr


def _hatch_layers(n, color):
    out = []
    for dash, width, angle, dist, offset in HATCH.get(n, []):
        lyr = QgsLinePatternFillSymbolLayer()
        lyr.setLineAngle(angle)
        lyr.setDistance(dist)
        lyr.setLineWidth(width)
        lyr.setColor(color)
        if offset:
            lyr.setOffset(offset)
        sub = _clear(QgsLineSymbol())
        sub.appendSymbolLayer(_simple_line(color, width, {"dash": dash} if dash else None))
        lyr.setSubSymbol(sub)
        out.append(lyr)
    return out


def build_symbol(sym, geom_kind, svgs):
    """sym = slovnik z JSON; geom_kind = 'bod' | 'linie' | 'plocha'."""
    svg_path = svgs.get(sym.get("svg")) if svgs is not None else None
    color = _qc(sym.get("color") or sym.get("border"))
    width = float(sym.get("width") or 0.25)
    size = float(sym.get("size") or 2.0)

    if geom_kind == "bod":
        return _marker_symbol(svg_path, size, color)

    if geom_kind == "linie":
        s = _clear(QgsLineSymbol())
        s.appendSymbolLayer(_simple_line(color, width, sym.get("line")))
        if svg_path:
            s.appendSymbolLayer(_marker_line(svg_path, size, color, sym.get("line")))
        return s

    # plocha
    s = _clear(QgsFillSymbol())
    border = _qc(sym.get("border") or sym.get("color"))
    bline = sym.get("border_line") or {}
    custom_outline = len(bline.get("dash") or []) >= 2

    fill = QgsSimpleFillSymbolLayer()
    if sym.get("fill") and not sym.get("hatch"):
        fill.setColor(_qc(sym["fill"]))
        fill.setBrushStyle(Qt.SolidPattern)
    else:
        fill.setBrushStyle(Qt.NoBrush)
    if custom_outline:
        fill.setStrokeStyle(Qt.NoPen)
    else:
        fill.setStrokeColor(border)
        fill.setStrokeWidth(width)
        fill.setStrokeStyle(Qt.SolidLine)
    s.appendSymbolLayer(fill)

    if sym.get("hatch"):
        for lyr in _hatch_layers(int(sym["hatch"]), _qc(sym.get("color") or sym.get("border"))):
            s.appendSymbolLayer(lyr)
    if custom_outline:
        s.appendSymbolLayer(_simple_line(border, width, bline))

    if svg_path:
        scol = _qc(sym.get("symbol_color") or sym.get("border") or sym.get("color"))
        if bline.get("repeat"):
            # symbol opakovany po hranici (napr. ochranna pasma)
            s.appendSymbolLayer(_marker_line(svg_path, size, scol, bline))
        else:
            # znacka uprostred plochy
            c = QgsCentroidFillSymbolLayer()
            c.setPointOnSurface(True)
            c.setSubSymbol(_marker_symbol(svg_path, max(size, 3.0), scol))
            s.appendSymbolLayer(c)
    return s


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

def _q(v):
    return "'" + str(v).replace("'", "''") + "'"


def _filter(attrs, value):
    if not isinstance(attrs, list):
        attrs, value = [attrs], [value]
    parts = []
    for a, v in zip(attrs, value):
        if v is None:
            parts.append('"{}" IS NULL'.format(a))
        else:
            parts.append('"{}" = {}'.format(a, _q(v)))
    return " AND ".join(parts)


def geom_kind_of(qgis_geometry_type):
    return {0: "bod", 1: "linie", 2: "plocha"}.get(int(qgis_geometry_type))


def build_renderer(rule, geom_kind, svgs, field_names):
    """Vrati (renderer, info) nebo (None, duvod)."""
    if rule is None:
        return None, "typ objektu není v katalogu"
    attrs = rule.get("attr")
    cats = rule.get("cats") or []
    default = rule.get("default")
    alist = attrs if isinstance(attrs, list) else ([attrs] if attrs else [])
    missing = [a for a in alist if a not in field_names]

    if not cats or missing:
        sym = default or (cats[0]["sym"] if cats else None)
        if sym is None:
            return None, "katalog nemá symbol"
        return QgsSingleSymbolRenderer(build_symbol(sym, geom_kind, svgs)), "jednotný symbol"

    root = QgsRuleBasedRenderer.Rule(None)
    for c in cats:
        val = c["value"]
        if val is None or (isinstance(val, list) and len(val) != len(alist)):
            continue
        r = QgsRuleBasedRenderer.Rule(build_symbol(c["sym"], geom_kind, svgs), 0, 0,
                                      _filter(attrs, val), c.get("label") or str(val))
        root.appendChild(r)
    else_sym = default or cats[0]["sym"]
    e = QgsRuleBasedRenderer.Rule(build_symbol(else_sym, geom_kind, svgs), 0, 0, "ELSE",
                                  "ostatní hodnoty" if default is None else (rule.get("nazev") or "ostatní"))
    root.appendChild(e)
    return QgsRuleBasedRenderer(root), "{} kategorií".format(len(cats))
