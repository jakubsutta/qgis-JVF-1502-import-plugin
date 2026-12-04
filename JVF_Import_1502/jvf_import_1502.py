# -*- coding: utf-8 -*-
"""
JVF Import 1.5.0.2 - nacteni souboru JVF DTM (1.5.0.2, umi i 1.4.3) do QGIS
se symbologii podle Katalogu kartografickych symbolu DTM CR 1.5.0.1.

Kompatibilni s QGIS 3.2 (Python 3.6).
"""

import os

from qgis.PyQt.QtCore import Qt, QSettings, QVariant
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (QAction, QDialog, QDialogButtonBox, QFileDialog, QMessageBox,
                                 QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
                                 QPushButton, QCheckBox, QRadioButton, QGroupBox, QListWidget,
                                 QApplication, QProgressDialog)
from qgis.core import (QgsProject, QgsVectorLayer, QgsField, QgsFeature, QgsGeometry,
                       QgsVectorFileWriter, QgsCoordinateReferenceSystem, QgsEditorWidgetSetup)

from . import jvf_reader as R
from . import jvf_styles as S
from . import jvf_svg_download as D
from .jvf_import_model import ATTRS

TITLE = "JVF Import 1.5.0.2"
PREFIX = "JVFImport1502/"
GEOM_ORDER = {"Point": 0, "LineString": 1, "MultiLineString": 1, "Polygon": 2, None: 3}
GEOM_CZ = {"Point": "bod", "LineString": "linie", "MultiLineString": "linie", "Polygon": "plocha", None: "bez geometrie"}


def settings():
    return QSettings()


def _sv(key, default=""):
    v = settings().value(PREFIX + key, default)
    return v if v is not None else default


def _sb(key, default):
    v = settings().value(PREFIX + key, default)
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("true", "1")


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

class ImportDialog(QDialog):

    def __init__(self, parent=None):
        QDialog.__init__(self, parent)
        self.setWindowTitle(TITLE)
        self.resize(620, 460)
        lay = QVBoxLayout(self)

        # soubory
        gb = QGroupBox("Soubory JVF DTM")
        g = QVBoxLayout(gb)
        self.files = QListWidget()
        g.addWidget(self.files)
        h = QHBoxLayout()
        b_add = QPushButton("Přidat soubory…")
        b_del = QPushButton("Odebrat vybrané")
        b_add.clicked.connect(self._add)
        b_del.clicked.connect(self._remove)
        h.addWidget(b_add)
        h.addWidget(b_del)
        h.addStretch(1)
        g.addLayout(h)
        lay.addWidget(gb)

        # styly
        gb = QGroupBox("Symbologie")
        g = QGridLayout(gb)
        self.use_styles = QCheckBox("Použít styly z Katalogu kartografických symbolů DTM ČR (1:500)")
        self.use_styles.setChecked(_sb("styly", True))
        g.addWidget(self.use_styles, 0, 0, 1, 3)
        g.addWidget(QLabel("SVG symboly ČÚZK:"), 1, 0)
        self.svg_status = QLabel()
        g.addWidget(self.svg_status, 1, 1)
        b = QPushButton("Stáhnout znovu")
        b.setToolTip("Znovu stáhne sadu DTM_CR_1501_SVG z webu ČÚZK (např. po vydání nové verze).")
        b.clicked.connect(self._redownload)
        g.addWidget(b, 1, 2)
        g.addWidget(QLabel("Vlastní složka SVG (nepovinné):"), 2, 0)
        self.svg_dir = QLineEdit(_sv("svg_slozka"))
        self.svg_dir.setPlaceholderText("nevyplněno = automaticky ze ČÚZK")
        g.addWidget(self.svg_dir, 2, 1)
        b = QPushButton("…")
        b.setMaximumWidth(30)
        b.clicked.connect(self._pick_svg)
        g.addWidget(b, 2, 2)
        self.value_map = QCheckBox("Číselníkové atributy zobrazovat názvem hodnoty (kód zůstává v datech)")
        self.value_map.setChecked(_sb("value_map", True))
        g.addWidget(self.value_map, 3, 0, 1, 3)
        self._update_svg_status()
        lay.addWidget(gb)

        # ulozeni
        gb = QGroupBox("Uložení dat")
        g = QVBoxLayout(gb)
        self.r_mem = QRadioButton("Dočasné vrstvy (po zavření projektu se neuloží)")
        self.r_gpkg = QRadioButton("GeoPackage – soubor .gpkg vedle souboru JVF (přepíše se)")
        (self.r_gpkg if _sb("gpkg", True) else self.r_mem).setChecked(True)
        g.addWidget(self.r_gpkg)
        g.addWidget(self.r_mem)
        lay.addWidget(gb)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Načíst")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _add(self):
        fns, _f = QFileDialog.getOpenFileNames(self, "Vyberte soubory JVF DTM", _sv("slozka"),
                                               "JVF DTM (*.xml *.jvf);;Všechny soubory (*)")
        have = set(self.paths())
        for fn in fns:
            if fn not in have:
                self.files.addItem(fn)
        if fns:
            settings().setValue(PREFIX + "slozka", os.path.dirname(fns[0]))

    def _remove(self):
        for it in self.files.selectedItems():
            self.files.takeItem(self.files.row(it))

    def _pick_svg(self):
        d = QFileDialog.getExistingDirectory(self, "Složka se SVG symboly DTM", self.svg_dir.text())
        if d:
            self.svg_dir.setText(d)

    def _update_svg_status(self):
        n = D.count_svgs(D.cache_dir())
        self.svg_status.setText("staženo ({} symbolů)".format(n) if n else
                                "stáhnou se automaticky při prvním načtení")

    def _redownload(self):
        folder, msg = fetch_svgs(self, force=True)
        self._update_svg_status()
        if folder:
            QMessageBox.information(self, TITLE, msg)
        else:
            QMessageBox.warning(self, TITLE, msg)

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def _ok(self):
        if not self.paths():
            QMessageBox.warning(self, TITLE, "Přidejte alespoň jeden soubor JVF.")
            return
        d = self.svg_dir.text().strip()
        if self.use_styles.isChecked() and d and not os.path.isdir(d):
            QMessageBox.warning(self, TITLE, "Složka se SVG neexistuje:\n{}".format(d))
            return
        s = settings()
        s.setValue(PREFIX + "styly", self.use_styles.isChecked())
        s.setValue(PREFIX + "svg_slozka", d)
        s.setValue(PREFIX + "value_map", self.value_map.isChecked())
        s.setValue(PREFIX + "gpkg", self.r_gpkg.isChecked())
        self.accept()


# ---------------------------------------------------------------------------
# SVG ze CUZK
# ---------------------------------------------------------------------------

def fetch_svgs(parent, force=False):
    """Vrati (slozka, zprava). Pouzije ulozenou kopii, jinak stahne z CUZK s prubehem."""
    if not force:
        c = D.cached()
        if c:
            return c, ""
    prog = QProgressDialog("Stahuji sadu SVG symbolů DTM ze ČÚZK…", None, 0, 0, parent)
    prog.setWindowTitle(TITLE)
    prog.setWindowModality(Qt.WindowModal)
    prog.setMinimumDuration(0)
    prog.show()
    QApplication.processEvents()

    def on_progress(done, total):
        if total and total > 0:
            prog.setMaximum(100)
            prog.setValue(int(done * 100 / total))
        prog.setLabelText("Stahuji sadu SVG symbolů DTM ze ČÚZK… {:.1f} MB".format(done / 1048576.0))
        QApplication.processEvents()

    try:
        folder, n = D.download(on_progress)
        return folder, "Staženo {} SVG symbolů do:\n{}".format(n, folder)
    except D.DownloadError as ex:
        return None, str(ex)
    except Exception as ex:                       # napr. chyba zapisu
        return None, "neočekávaná chyba: {}".format(ex)
    finally:
        prog.close()


# ---------------------------------------------------------------------------
# Tvorba vrstev
# ---------------------------------------------------------------------------

def _field_type(name, values):
    """Typ pole: cela/desetinna cisla jen kdyz to atribut dovoluje a vsechny hodnoty jdou prevest."""
    a = ATTRS.get(name) or {}
    if a.get("enum"):
        return QVariant.String
    b = a.get("b")
    conv = {"int": int, "dec": float}.get(b)
    if conv is None:
        return QVariant.String
    try:
        for v in values:
            if v is not None:
                conv(v)
    except ValueError:
        return QVariant.String
    return QVariant.Int if b == "int" else QVariant.Double


def _convert(v, t):
    if v is None:
        return None
    if t == QVariant.Int:
        return int(v)
    if t == QVariant.Double:
        return float(v)
    return v


def _as_multi(geom):
    if geom and geom["type"] == "LineString":
        return {"type": "MultiLineString", "dim": geom["dim"], "coords": [geom["coords"]]}
    return geom


def build_memory_layer(block, name):
    gtype, has_z = R.block_geometry(block)
    names = []
    for r in block["records"]:
        for a in r["attrs"]:
            if a not in names:
                names.append(a)
    fields = [("jvf_kontext", QVariant.String), ("jvf_gml_id", QVariant.String)]
    for a in names:
        fields.append((a, _field_type(a, [r["attrs"].get(a) for r in block["records"]])))

    uri = "{}{}?crs=EPSG:5514".format(gtype or "None", "Z" if (gtype and has_z) else "")
    lyr = QgsVectorLayer(uri, name, "memory")
    pr = lyr.dataProvider()
    pr.addAttributes([QgsField(n, t) for n, t in fields])
    lyr.updateFields()

    feats, bad = [], 0
    qf = lyr.fields()
    for r in block["records"]:
        f = QgsFeature(qf)
        f.setAttributes([r["ctx"], r["gml_id"]] +
                        [_convert(r["attrs"].get(n), t) for n, t in fields[2:]])
        if gtype:
            g = _as_multi(r["geom"]) if gtype == "MultiLineString" else r["geom"]
            wkt = R.to_wkt(g, has_z)
            geom = QgsGeometry.fromWkt(wkt) if wkt else None
            if geom is None or geom.isNull():
                bad += 1
            else:
                f.setGeometry(geom)
        feats.append(f)
    pr.addFeatures(feats)
    lyr.updateExtents()
    return lyr, gtype, bad


def save_to_gpkg(mem_layer, gpkg_path, layer_name, first):
    """Zapise vrstvu do GeoPackage a vrati ji nactenou z disku (nebo None)."""
    opt = QgsVectorFileWriter.SaveVectorOptions()
    opt.driverName = "GPKG"
    opt.fileEncoding = "UTF-8"
    opt.layerName = layer_name
    opt.actionOnExistingFile = (QgsVectorFileWriter.CreateOrOverwriteFile if first
                                else QgsVectorFileWriter.CreateOrOverwriteLayer)
    res = QgsVectorFileWriter.writeAsVectorFormat(mem_layer, gpkg_path, opt)
    err = res[0] if isinstance(res, tuple) else res
    if err != QgsVectorFileWriter.NoError:
        return None, (res[1] if isinstance(res, tuple) and len(res) > 1 else "chyba {}".format(err))
    lyr = QgsVectorLayer("{}|layername={}".format(gpkg_path, layer_name), mem_layer.name(), "ogr")
    if not lyr.isValid():
        return None, "vrstvu nelze z GeoPackage načíst"
    return lyr, ""


def decorate_fields(lyr, value_map):
    for i, fld in enumerate(lyr.fields()):
        a = ATTRS.get(fld.name())
        if not a:
            continue
        try:
            lyr.setFieldAlias(i, a.get("label") or fld.name())
            if value_map and a.get("enum"):
                m = [{"{} – {}".format(code, label): code} for code, label in a["enum"]]
                lyr.setEditorWidgetSetup(i, QgsEditorWidgetSetup("ValueMap", {"map": m}))
        except Exception:                       # jen kosmetika, import nesmi spadnout
            pass


# ---------------------------------------------------------------------------
# Plugin
# ---------------------------------------------------------------------------

class JVFImport1502(object):

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None

    def initGui(self):
        self.action = QAction(QIcon(os.path.join(self.plugin_dir, "icon.png")),
                              "Import JVF 1.5.0.2", self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&JVF DTM", self.action)

    def unload(self):
        self.iface.removePluginMenu("&JVF DTM", self.action)
        self.iface.removeToolBarIcon(self.action)

    def run(self):
        win = self.iface.mainWindow()
        dlg = ImportDialog(win)
        if dlg.exec_() != QDialog.Accepted:
            return
        use_styles = dlg.use_styles.isChecked()
        report = []
        svgs = None
        if use_styles:
            folder = dlg.svg_dir.text().strip()
            if not folder:
                folder, msg = fetch_svgs(win)
                if not folder:
                    report.append("Pozn.: SVG symboly se nepodařilo stáhnout ({}). Body jsou zobrazeny "
                                  "barevnými značkami podle katalogu; stažení zkuste znovu tlačítkem "
                                  "„Stáhnout znovu“, případně zadejte vlastní složku.".format(msg))
            svgs = S.SvgIndex(folder)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for path in dlg.paths():
                report.append(self.import_file(path, use_styles, svgs, dlg.value_map.isChecked(),
                                               dlg.r_gpkg.isChecked()))
        finally:
            QApplication.restoreOverrideCursor()
        if use_styles and svgs is not None and not len(svgs) and dlg.svg_dir.text().strip():
            report.append("Pozn.: ve vlastní složce nejsou žádné SVG – body jsou zobrazeny barevnými značkami.")
        QMessageBox.information(win, TITLE, "\n\n".join(report))

    def import_file(self, path, use_styles, svgs, value_map, gpkg):
        base = os.path.basename(path)
        try:
            data = R.read_jvf(path)
        except Exception as ex:
            return "{}: soubor nelze načíst – {}".format(base, ex)
        blocks = [b for b in data["blocks"] if b["records"]]
        if not blocks:
            return "{}: neobsahuje žádné záznamy objektů.".format(base)

        stem = base
        for suf in (".xml", ".jvf"):
            if stem.lower().endswith(suf):
                stem = stem[:-len(suf)]
        gpkg_path = os.path.join(os.path.dirname(path), stem + ".gpkg") if gpkg else None

        built = []
        for b in blocks:
            gtype, _z = R.block_geometry(b)
            name = "{} – {}".format(b["nazev"], GEOM_CZ.get(gtype, ""))
            mem, gtype, bad = build_memory_layer(b, name)
            built.append((GEOM_ORDER.get(gtype, 3), b, mem, gtype, bad))
        built.sort(key=lambda x: x[0])

        notes, unstyled, first, used = [], [], True, set()
        project = QgsProject.instance()
        root = project.layerTreeRoot()
        grp = root.insertGroup(0, "{} (JVF {})".format(stem, data["version"] or "?"))
        for _o, b, mem, gtype, bad in built:
            lyr = mem
            if gpkg_path:
                lname = "{}_{}".format(b["element"], b["code_suffix"] or "x")
                k = 2
                while lname in used:
                    lname = "{}_{}_{}".format(b["element"], b["code_suffix"] or "x", k)
                    k += 1
                used.add(lname)
                saved, err = save_to_gpkg(mem, gpkg_path, lname, first)
                if saved is not None:
                    lyr, first = saved, False
                else:
                    notes.append("{}: GeoPackage se nepodařilo zapsat ({}), vrstva je dočasná.".format(b["nazev"], err))
            decorate_fields(lyr, value_map)
            if use_styles and gtype:
                kind = S.geom_kind_of(lyr.geometryType())
                try:
                    rnd, info = S.build_renderer(S.rule_for(b["code_base"], b["code_suffix"]), kind, svgs,
                                                 [f.name() for f in lyr.fields()])
                except Exception as ex:
                    rnd, info = None, "chyba stylu: {}".format(ex)
                if rnd is not None:
                    lyr.setRenderer(rnd)
                else:
                    unstyled.append("{} ({})".format(b["nazev"], info))
            if bad:
                notes.append("{}: {} záznamů bez geometrie (např. výmaz) – načteny jen atributy.".format(b["nazev"], bad))
            project.addMapLayer(lyr, False)
            grp.addLayer(lyr)

        n = sum(len(b["records"]) for b in blocks)
        msg = "{} – JVF {}, {}: {} vrstev, {} záznamů".format(base, data["version"] or "?", data["typ_zapisu"],
                                                             len(blocks), n)
        if gpkg_path and not first:
            msg += "\nUloženo do: {}".format(gpkg_path)
        if unstyled:
            msg += "\nBez stylu z katalogu: " + "; ".join(unstyled)
        if notes:
            msg += "\n" + "\n".join(notes)
        return msg
