# -*- coding: utf-8 -*-
"""
Cteni souboru JVF DTM (1.5.0.2 i 1.4.3) do jednoduchych datovych struktur.

Nezavisi na QGIS. Kompatibilni s Pythonem 3.6 (QGIS 3.2).

read_jvf(path) -> dict(version, typ_zapisu, blocks=[...])
  block = dict(element, nazev, code_base, code_suffix, cast, kategorie, ns, records=[...])
  record = dict(ctx, attrs (OrderedDict nazev -> text | None), geom | None, gml_id)
  geom = dict(type="Point"|"LineString"|"Polygon"|"MultiLineString", dim=2|3, coords=...)
"""

import xml.etree.ElementTree as ET
from collections import OrderedDict

NS_GML = "http://www.opengis.net/gml/3.2"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"


def _ln(tag):
    return tag.split("}", 1)[1] if tag.startswith("{") else tag.split(":")[-1]


def _ns(tag):
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


def _kids(e):
    return list(e)


def _find(e, name):
    for c in e:
        if _ln(c.tag) == name:
            return c
    return None


def _coords(text, dim):
    nums = [float(x) for x in (text or "").split()]
    if dim not in (2, 3) or len(nums) % dim:
        # nesoulad srsDimension s poctem cisel - zkusime druhou variantu
        alt = 3 if dim == 2 else 2
        if nums and len(nums) % alt == 0:
            dim = alt
    out = []
    for i in range(0, len(nums) - dim + 1, dim):
        out.append(tuple(nums[i:i + dim]) if dim == 3 else (nums[i], nums[i + 1]))
    return out, dim


def _dim_of(el, default=3):
    v = el.get("srsDimension")
    try:
        return int(v) if v else default
    except ValueError:
        return default


def _gml_id(el):
    return el.get("{%s}id" % NS_GML) or el.get("gml:id") or ""


def _parse_geometry(go):
    """Z elementu GeometrieObjektu vybere geometrii. Polygon ma prednost
    (ZPS plocha = Plocha2D + Obvod3D), pak linie, pak bod."""
    polys, lines, points = [], [], []
    for el in go.iter():
        if _ns(el.tag) != NS_GML:
            continue
        n = _ln(el.tag)
        if n == "Polygon":
            polys.append(el)
        elif n == "LineString":
            lines.append(el)
        elif n == "Point":
            points.append(el)
    if polys:
        el = polys[0]
        dim = _dim_of(el)
        rings, rdim = [], dim
        for b in el:
            if _ln(b.tag) not in ("exterior", "interior"):
                continue
            lr = b.find("{%s}LinearRing" % NS_GML)
            if lr is None:
                continue
            pl = lr.find("{%s}posList" % NS_GML)
            if pl is not None:
                pts, rdim = _coords(pl.text, _dim_of(pl, dim))
            else:
                pts = []
                for p in lr.findall("{%s}pos" % NS_GML):
                    c, rdim = _coords(p.text, _dim_of(p, dim))
                    pts.extend(c)
            if pts:
                rings.append(pts)
        if rings:
            return {"type": "Polygon", "dim": rdim, "coords": rings}, _gml_id(el)
        return None, _gml_id(el)
    if lines:
        parts, ldim = [], 3
        for el in lines:
            pl = el.find("{%s}posList" % NS_GML)
            if pl is None:
                pts = []
                for p in el.findall("{%s}pos" % NS_GML):
                    c, ldim = _coords(p.text, _dim_of(p, _dim_of(el)))
                    pts.extend(c)
            else:
                pts, ldim = _coords(pl.text, _dim_of(pl, _dim_of(el)))
            if len(pts) >= 2:
                parts.append(pts)
        if not parts:
            return None, _gml_id(lines[0])
        if len(parts) == 1:
            return {"type": "LineString", "dim": ldim, "coords": parts[0]}, _gml_id(lines[0])
        return {"type": "MultiLineString", "dim": ldim, "coords": parts}, _gml_id(lines[0])
    if points:
        el = points[0]
        p = el.find("{%s}pos" % NS_GML)
        if p is not None:
            pts, pdim = _coords(p.text, _dim_of(p, _dim_of(el)))
            if pts:
                return {"type": "Point", "dim": pdim, "coords": pts[0]}, _gml_id(el)
        return None, _gml_id(el)
    return None, ""


def _flatten_attrs(ao, out):
    for c in ao:
        if len(c):
            _flatten_attrs(c, out)
        else:
            name = _ln(c.tag)
            if c.get("{%s}nil" % NS_XSI) == "true":
                out[name] = None
            else:
                t = (c.text or "").strip()
                out[name] = t if t != "" else None


def read_jvf(path):
    tree = ET.parse(path)
    root = tree.getroot()
    if _ln(root.tag) != "JVFDTM":
        raise ValueError("Soubor není JVF DTM (kořenový element {}).".format(_ln(root.tag)))
    dj = _find(root, "DataJVFDTM")
    if dj is None:
        raise ValueError("Soubor neobsahuje element DataJVFDTM.")
    ver = _find(dj, "VerzeJVFDTM")
    typ = _find(dj, "TypZapisu")
    data = _find(dj, "Data")
    result = {"version": (ver.text or "").strip() if ver is not None else "",
              "typ_zapisu": (typ.text or "").strip() if typ is not None else "",
              "blocks": []}
    if data is None:
        return result
    for blk in data:
        b = {"element": _ln(blk.tag), "ns": "", "nazev": _ln(blk.tag), "code_base": "", "code_suffix": "",
             "cast": "", "kategorie": "", "records": []}
        zaznamy = None
        for c in blk:
            n = _ln(c.tag)
            if n == "ObjektovyTypNazev":
                b["nazev"] = (c.text or "").strip() or b["nazev"]
                b["code_base"] = c.get("code_base", "")
                b["code_suffix"] = c.get("code_suffix", "")
                b["ns"] = _ns(c.tag)
            elif n == "ObsahovaCast":
                b["cast"] = (c.text or "").strip()
            elif n == "KategorieObjektu":
                b["kategorie"] = (c.text or "").strip()
            elif n == "ZaznamyObjektu":
                zaznamy = c
        if zaznamy is not None:
            for z in zaznamy:
                zn = _ln(z.tag)
                if not zn.startswith("ZaznamObjektu"):
                    continue
                ctx = zn[len("ZaznamObjektu"):]
                attrs = OrderedDict()
                geom, gid = None, ""
                for c in z:
                    n = _ln(c.tag)
                    if n == "ZapisObjektu":                 # JVF 1.4.3
                        ctx = (c.text or "").strip()
                    elif n == "AtributyObjektu":
                        _flatten_attrs(c, attrs)
                    elif n == "GeometrieObjektu":
                        geom, gid = _parse_geometry(c)
                b["records"].append({"ctx": ctx, "attrs": attrs, "geom": geom, "gml_id": gid})
        result["blocks"].append(b)
    return result


# ---------------------------------------------------------------------------
# WKT
# ---------------------------------------------------------------------------

def _pt(c, z):
    if z:
        return "%r %r %r" % (c[0], c[1], c[2] if len(c) > 2 else 0.0)
    return "%r %r" % (c[0], c[1])


def to_wkt(geom, z):
    """WKT geometrie; z=True -> se souradnici Z (u 2D dat 0)."""
    if geom is None:
        return None
    t, c = geom["type"], geom["coords"]
    suf = " Z" if z else ""
    if t == "Point":
        return "Point{} ({})".format(suf, _pt(c, z))
    if t == "LineString":
        return "LineString{} ({})".format(suf, ", ".join(_pt(p, z) for p in c))
    if t == "MultiLineString":
        return "MultiLineString{} ({})".format(suf, ", ".join("(" + ", ".join(_pt(p, z) for p in part) + ")" for part in c))
    if t == "Polygon":
        return "Polygon{} ({})".format(suf, ", ".join("(" + ", ".join(_pt(p, z) for p in r) + ")" for r in c))
    return None


def block_geometry(block):
    """(typ geometrie vrstvy, ma Z) podle zaznamu bloku. MultiLineString ma prednost pred LineString."""
    types = set()
    z = False
    for r in block["records"]:
        g = r["geom"]
        if g:
            types.add(g["type"])
            z = z or g["dim"] == 3
    if "Polygon" in types:
        return "Polygon", z
    if "MultiLineString" in types:
        return "MultiLineString", z
    if "LineString" in types:
        return "LineString", z
    if "Point" in types:
        return "Point", z
    return None, False
