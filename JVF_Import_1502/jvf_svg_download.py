# -*- coding: utf-8 -*-
"""
Automaticke stazeni sady SVG symbolu DTM CR (DTM_CR_1501_SVG) z webu CUZK.

Postup: nacte stranku znackoveho klice CUZK, najde odkaz na archiv se SVG,
stahne ho a rozbali do slozky profilu QGIS (jvf_dtm_svg). Stahuje se jen
jednou, dalsi importy pouziji ulozenou kopii.

Sit: primarne QgsNetworkAccessManager (respektuje nastaveni proxy v QGIS),
nahradne urllib. Kompatibilni s QGIS 3.2 (Python 3.6).
"""

import io
import os
import re
import shutil
import tempfile
import zipfile

try:                                    # Python 3
    from urllib.parse import urljoin
    from urllib.request import Request, urlopen
except ImportError:                     # pragma: no cover
    from urlparse import urljoin
    from urllib2 import Request, urlopen

# Stranka "Znackovy klic" se seznamem souboru ke stazeni (vsechny verze)
PAGE_URL = "https://cuzk.gov.cz/DMVS/Podklady-IS-DTM/Znackovy-klic.aspx"
# Primy odkaz "Kartograficke symboly - kompletni balicek (verze 1.5.0.1)" (ZIP)
DIRECT_URLS = [
    "https://cuzk.gov.cz/DMVS/Podklady-IS-DTM/Znackovy-klic/Kartograficke-symboly-verze-DTM_CR_1501.aspx",
]
DIR_NAME = "jvf_dtm_svg"
UA = "Mozilla/5.0 (QGIS plugin JVF Import 1.5.0.2)"
TIMEOUT_S = 120


class DownloadError(Exception):
    pass


# ---------------------------------------------------------------------------
# Umisteni
# ---------------------------------------------------------------------------

def cache_dir():
    """Slozka v profilu QGIS (preziva preinstalaci pluginu)."""
    base = None
    try:
        from qgis.core import QgsApplication
        base = QgsApplication.qgisSettingsDirPath()
    except Exception:
        base = None
    if not base:
        base = os.path.dirname(__file__)
    return os.path.join(base, DIR_NAME)


def count_svgs(folder):
    n = 0
    if folder and os.path.isdir(folder):
        for _root, _dirs, names in os.walk(folder):
            n += sum(1 for x in names if x.lower().endswith(".svg"))
    return n


def cached():
    d = cache_dir()
    return d if count_svgs(d) else None


# ---------------------------------------------------------------------------
# Sit
# ---------------------------------------------------------------------------

def _get_qgis(url, progress=None):
    from qgis.PyQt.QtCore import QUrl, QEventLoop, QTimer
    from qgis.PyQt.QtNetwork import QNetworkRequest, QNetworkReply
    from qgis.core import QgsNetworkAccessManager

    nam = QgsNetworkAccessManager.instance()
    for _hop in range(6):                               # rucni sledovani presmerovani
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", UA.encode("ascii"))
        reply = nam.get(req)
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        reply.finished.connect(loop.quit)
        if progress is not None:
            reply.downloadProgress.connect(progress)
        timer.start(TIMEOUT_S * 1000)
        loop.exec_()
        if not reply.isFinished():
            reply.abort()
            raise DownloadError("vypršel časový limit ({} s)".format(TIMEOUT_S))
        target = reply.attribute(QNetworkRequest.RedirectionTargetAttribute)
        if target is not None and hasattr(target, "isEmpty") and not target.isEmpty():
            url = QUrl(url).resolved(target).toString()
            reply.deleteLater()
            continue
        if reply.error() != QNetworkReply.NoError:
            msg = reply.errorString()
            reply.deleteLater()
            raise DownloadError(msg)
        data = bytes(reply.readAll())
        reply.deleteLater()
        return data, url
    raise DownloadError("příliš mnoho přesměrování")


def _get_urllib(url, progress=None):
    r = urlopen(Request(url, headers={"User-Agent": UA}), timeout=TIMEOUT_S)
    total = int(r.headers.get("Content-Length") or 0)
    buf = io.BytesIO()
    while True:
        chunk = r.read(65536)
        if not chunk:
            break
        buf.write(chunk)
        if progress is not None:
            progress(buf.tell(), total)
    return buf.getvalue(), r.geturl()


def http_get(url, progress=None):
    """Vrati (data, konecna_url). Nejdriv sit QGIS, pri jeji nedostupnosti urllib."""
    try:
        import qgis.core
        has_nam = hasattr(qgis.core, "QgsNetworkAccessManager")
    except Exception:
        has_nam = False
    if has_nam:
        try:
            return _get_qgis(url, progress)
        except DownloadError:
            raise
        except Exception:
            pass                                        # napr. chybi QtNetwork - zkusime urllib
    try:
        return _get_urllib(url, progress)
    except Exception as ex:
        raise DownloadError(str(ex))


# ---------------------------------------------------------------------------
# Hledani odkazu
# ---------------------------------------------------------------------------

_A = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_TAG = re.compile(r"<[^>]+>")


_VER = re.compile(r"(?<!\d)(\d)[.\-_ ]?(\d)[.\-_ ]?(\d)(?:[.\-_ ]?(\d))?(?!\d)")


def _version(text):
    """Nejvyssi cislo verze v textu (napr. 1.5.0.1 / 1501 -> (1,5,0,1)), jinak ()."""
    best = ()
    for m in _VER.finditer(text):
        v = tuple(int(x) for x in m.groups() if x is not None)
        if v and v[0] == 1 and v > best:
            best = v
    return best


def find_svg_links(html, base_url):
    """Odkazy, ktere podle adresy nebo textu vedou na balicek se SVG (nejpravdepodobnejsi prvni).
    Poradi: skore podle textu odkazu, pri shode vyssi verze katalogu."""
    out = []
    seen = set()
    for href, text in _A.findall(html):
        href = href.strip().replace("&amp;", "&")
        if href.startswith("~/"):
            href = href[1:]
        low = href.lower()
        if not href or low.startswith(("javascript:", "mailto:", "#")):
            continue
        label = re.sub(r"\s+", " ", _TAG.sub(" ", text)).strip()
        hay = (href + " " + label).lower()
        score = 0
        if re.search(r"bal[ií][čc]ek", hay):
            score += 6
        if "kompletn" in hay:
            score += 2
        if "svg" in hay:
            score += 3
        if ".zip" in low:
            score += 3
        if "dtm_cr" in hay:
            score += 2
        if re.search(r"seznam|zpr[aá]va|legend|katalog|zm[eě]n|\.xlsx?\b|\.pdf\b|\.stylx", hay):
            score -= 6                                  # seznam zmen, zprava, legenda, katalog
        if score <= 0:
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        out.append((score, _version(hay), url))
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [u for _s, _v, u in out]


# ---------------------------------------------------------------------------
# Rozbaleni
# ---------------------------------------------------------------------------

def _safe_extract_svgs(zf, dest, depth=0):
    """Rozbali jen .svg (a vnorene .zip) bez moznosti zapisu mimo cil. Vrati pocet SVG."""
    n = 0
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        low = name.lower()
        if low.endswith("/"):
            continue
        if low.endswith(".zip") and depth < 3:
            try:
                inner = zipfile.ZipFile(io.BytesIO(zf.read(info)))
                n += _safe_extract_svgs(inner, dest, depth + 1)
            except zipfile.BadZipfile:
                pass
            continue
        if not low.endswith(".svg"):
            continue
        parts = [p for p in name.split("/") if p not in ("", ".", "..") and ":" not in p]
        if not parts:
            continue
        target = os.path.join(dest, *parts)
        if not os.path.abspath(target).startswith(os.path.abspath(dest) + os.sep):
            continue
        d = os.path.dirname(target)
        if not os.path.isdir(d):
            os.makedirs(d)
        with open(target, "wb") as f:
            f.write(zf.read(info))
        n += 1
    return n


def install_from_zip_bytes(data, dest=None):
    """Rozbali archiv se SVG do cilove slozky (puvodni obsah nahradi). Vrati (slozka, pocet)."""
    dest = dest or cache_dir()
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipfile:
        raise DownloadError("stažený soubor není ZIP")
    parent = os.path.dirname(dest)
    if not os.path.isdir(parent):
        os.makedirs(parent)
    tmp = tempfile.mkdtemp(prefix="jvf_svg_", dir=parent)
    try:
        n = _safe_extract_svgs(zf, tmp)
        if not n:
            raise DownloadError("archiv neobsahuje žádné SVG")
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.rename(tmp, dest)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return dest, n


def _as_text(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1250", "replace")


def download(progress=None, page_url=None, direct_urls=None):
    """Stahne sadu SVG z CUZK. Vrati (slozka, pocet SVG) nebo vyhodi DownloadError.
    1) primy odkaz na kompletni balicek, 2) odkazy nalezene na strance Znackovy klic."""
    page_url = page_url or PAGE_URL
    queue = list(DIRECT_URLS if direct_urls is None else direct_urls)
    errors, tried, page_done = [], set(), False
    while True:
        if not queue:
            if page_done:
                break
            page_done = True
            try:
                html, final = http_get(page_url)
                queue = [u for u in find_svg_links(_as_text(html), final) if u not in tried][:6]
                if not queue:
                    errors.append("na stránce {} nebyl nalezen odkaz na balíček symbolů".format(page_url))
                    break
            except DownloadError as ex:
                errors.append("{}: {}".format(page_url, ex))
                break
            continue
        url = queue.pop(0)
        if len(tried) >= 12:
            break
        if url in tried:
            continue
        tried.add(url)
        try:
            data, final = http_get(url, progress)
            if zipfile.is_zipfile(io.BytesIO(data)):
                return install_from_zip_bytes(data)
            # misto souboru prisla stranka - zkusime odkazy na ni
            more = [u for u in find_svg_links(_as_text(data), final) if u not in tried]
            if more:
                queue = more[:3] + queue
            else:
                errors.append("{}: nevrátil ZIP".format(url))
        except DownloadError as ex:
            errors.append("{}: {}".format(url, ex))
    raise DownloadError("; ".join(errors) or "balíček symbolů nebyl nalezen")
