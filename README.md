# JVF Import 1.5.0.2 – QGIS plugin

Plugin pro QGIS, který načte soubory **JVF DTM** (formát Digitální technické mapy ČR) do mapy jako vrstvy, včetně **symbologie podle Katalogu kartografických symbolů DTM ČR 1.5.0.1** (měřítko 1:500).

Podporuje **JVF 1.5.0.2** (aktuální verze) a zpětně i **1.4.3**. Předchozí plugin pro verzi 1.4.3 je v repozitáři [qgis-XML-JVF-import-plugin](https://github.com/jakubsutta/qgis-XML-JVF-import-plugin).

## Funkce

- Načtení jednoho i více souborů JVF najednou (kompletní zápis i změnové věty).
- Každý objektový typ jako samostatná vrstva, vrstvy jednoho souboru ve skupině (body nahoře, linie, plochy dole).
- Zachování výšek (Z), souřadnicový systém S-JTSK (EPSG:5514).
- Uložení do **GeoPackage** vedle souboru JVF, nebo jako dočasné vrstvy.
- Atributy s českými popisky, číselníky volitelně zobrazené názvem hodnoty (kód zůstává v datech).
- Pole `jvf_kontext` (Ins, Upd, RefN, Del…) a `jvf_gml_id` u každého prvku.
- **Styly podle katalogu ČÚZK**: kategorie podle hodnot atributů, čárkování a opakované symboly linií, šrafy, výplně a hranice ploch.
- **SVG symboly** se při prvním použití automaticky stáhnou z webu ČÚZK (balíček *Kartografické symboly – verze 1.5.0.1*) a uloží do profilu QGIS. Lze zadat i vlastní složku.

## Instalace

1. Stáhněte ZIP pluginu ze sekce **Releases**, případně si složku `JVF_Import_1502` zabalte do ZIP sami.
2. V QGIS: *Zásuvné moduly → Spravovat a instalovat zásuvné moduly → Instalovat ze ZIP*.
3. Plugin se objeví v nabídce a na nástrojové liště **JVF DTM → Import JVF 1.5.0.2**.

Požadavky: QGIS 3.x (testováno pro QGIS 3.2 / Python 3.6 a novější), připojení k internetu pro první stažení SVG symbolů.

## Omezení

- Textové popisky z katalogu (např. „žel.př.“) se nezobrazují.
- Několik typů objektů nemá v katalogu ČÚZK definovaný styl (např. ochranné pásmo vodního díla) – načtou se s výchozím stylem.
- U ploch ZPS se načítá 2D plocha, 3D obvod se nenačítá.

## Struktura

| Soubor | Účel |
|---|---|
| `jvf_import_1502.py` | plugin, dialog, tvorba vrstev |
| `jvf_reader.py` | čtení JVF (bez závislosti na QGIS) |
| `jvf_styles.py` | symbologie podle katalogu |
| `jvf_svg_download.py` | automatické stažení SVG symbolů z ČÚZK |
| `jvf_import_model.py` | číselníky a popisky atributů (z XSD JVF 1.5.0.2) |
| `styly_dtm_1501.json` | pravidla stylů vygenerovaná z katalogu ČÚZK (xlsx) |

## Licence

GNU GPL v3 – viz [LICENSE](LICENSE).

Kartografické symboly a katalog jsou dílem ČÚZK; plugin je stahuje z jejich oficiálního webu, v repozitáři nejsou uloženy.
