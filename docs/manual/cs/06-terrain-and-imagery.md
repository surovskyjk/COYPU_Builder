# 6. Terén, letecké snímky a podélný řez terénem

[Obsah](index.md) · [English](../en/06-terrain-and-imagery.md)

Kolem koleje můžete doplnit tyto druhy dat:

- **terén** — výškový povrch území;
- **snímky** — obraz (obvykle letecké ortofoto) položený na terén;
- **budovy**, **vegetace** a **voda** — objekty kolem trati, kreslené ve 3D;
- **modely** — cizí model IFC zobrazený jako kontext ([kapitola 26](26-ifc.md#modely-ifc-jako-kontext));
- **podkladové mapy** — výkres DXF ([kapitola 9](09-file-formats.md#výkresy-dxf-dxf)) nebo katastrální parcely
  ([níže](#katastrální-mapa-a-parcely)) jako čáry a texty.

Každý import se stane jedním **zdrojem** projektu. Zdroj pochází buď z vašich vlastních souborů, nebo
z online služby. Karta **Profile** (podélný řez) pak ukazuje terén pod kolejí se zářezy a násypy.

## Než začnete

- Musí být otevřen projekt a ten už musí obsahovat trasu: trasa dává projektu souřadnicový systém a online
  zdroje se ořezávají na koridor kolem trasy. Bez trasy dialog uvede *The project has no coordinate system
  yet — import an alignment first* (projekt zatím nemá souřadnicový systém — nejprve importujte trasu).
- Backend musí být nastaven se svými doplňky (viz [kapitola 1](01-installation.md#nastavení-krok-za-krokem)).
- Online zdroje vyžadují připojení k internetu.

## Dialog importu

Klikněte na **Import…** ve skupině **Import** (nebo stiskněte **Ctrl+I**). Okno **Import data**
(import dat) vás provede pěti kroky, které jsou uvedeny v jeho horní části:
**1 Source · 2 Inspect · 3 Settings · 4 Import · 5 Result** (zdroj · kontrola · nastavení · import ·
výsledek). Tlačítko **Back** (zpět) vrací na předchozí krok, **Cancel** (zrušit) okno zavře. Je-li hlavní
tlačítko neaktivní, jeho popisek a řádek nad tlačítky uvádějí proč. Importovaná data patří do projektu: není-li
žádný otevřený, první krok nabízí **New project…** (nový projekt).

### Import vlastních souborů

1. Klikněte na **Import…**.
2. Klikněte na **Files…** (soubory) a v dialogu **Choose files to import** (vyberte soubory k importu)
   zvolte soubory. Několik souborů jednoho formátu, například mapové listy jednoho zaměření, tvoří jeden
   zdroj.
3. Volbu **Import as** (importovat jako) ponechte na **Detect from the files** (rozpoznat ze souborů).
   Druh, například **Terrain (heights)** (terén — výšky) nebo **Buildings** (budovy), zvolte, jen když je
   rozpoznání chybné.
4. Klikněte na **Next** (další). Backend soubory přečte a zobrazí zprávu **Inspect** (kontrola).
5. Přečtěte si zprávu a klikněte na **Next**.
6. Zkontrolujte **Settings** (nastavení; viz tabulku níže). Pokud soubory neuvádějí souřadnicový systém,
   zvolte jej v poli **Horizontal CRS** (polohový souřadnicový systém).
7. Klikněte na **Import**.
8. Přečtěte si **Result** (výsledek) a klikněte na **Close** (zavřít).

![Krok 2 Inspect pro soubor GeoTIFF bez souřadnicového systému: formát, počet souborů, druh, rozsah, počty a licence a červený řádek „No coordinate system declared — choose one in Settings“](../img/06-import-inspect.png)

Zpráva **Inspect** uvádí **Format** (formát), **Files** (soubory), **Kind** (druh), **Declared CRS**
(uvedený souřadnicový systém), **Extent** (rozsah), **Counts** (počty — pixely a pásma, body, trojúhelníky …)
a **Licence**, a k tomu poznámky čtecího modulu.

Během importu můžete okno zavřít. Import pokračuje a jeho výsledek se objeví ve stavovém řádku.

### Formáty souborů

| Formát (jak jej dialog nazývá) | Druh | Přípony souborů |
|---|---|---|
| **GeoTIFF raster** | terén | `.tif`, `.tiff` |
| **LAS point cloud** (mračno bodů LAS) | terén, nebo mračno bodů | `.las`, `.laz` |
| **Text file of points** (textový soubor bodů) | mračno bodů | `.xyz`, `.txt`, `.pts`, `.asc`, `.csv` |
| **LandXML surface** (povrch LandXML — trojúhelníková síť, TIN) | terén | `.xml`, `.landxml` |
| **Georeferenced image** (georeferencovaný obraz) | snímky | `.tif`, `.tiff`, `.jpg`, `.jpeg`, `.png`, u obrazu bez vlastní polohy s připojeným souborem world file (`.tfw`, `.jgw`, `.pgw`, `.wld`, …) |
| **ČÚZK orthophoto sheet** (mapový list ortofota ČÚZK) | snímky | `.zip` tak, jak se stáhne z ČÚZK |
| **ČÚZK orthophoto service (.wmts)** (služba ortofota ČÚZK), **ČÚZK cadastral map service (.wms)** (služba katastrální mapy ČÚZK) | snímky | `.wmts`, `.wms` |
| **GeoPackage** | budovy, vegetace, voda | `.gpkg` |
| **GeoJSON** | budovy, vegetace, voda | `.geojson`, `.json` |
| **Shapefile** | budovy, vegetace, voda | `.shp` se svými doprovodnými soubory |
| **OSM XML** (OpenStreetMap) | budovy, vegetace, voda | `.osm` |
| Budovy CityJSON, CityGML a INSPIRE | budovy | `.json`, `.gml`, `.xml` |
| **IFC model** (model IFC) | modely | `.ifc` |
| Výkres DXF | podkladová mapa, nebo terén ze zaměření | `.dxf` |

Soubory terénu i georeferencované obrazy mohou být také zabaleny v archivu `.zip`.

Když všechny názvy souborů začínají kódem mapového listu ČÚZK (například `KRAV82.laz`), dialog navrhne licenci
a uvedení autorství ČÚZK; před importem návrh zkontrolujte.

### Import z online zdroje

1. Klikněte na **Import…**.
2. Klikněte na **Online source** (online zdroj). Objeví se seznam zdrojů.
3. Klikněte na požadovaný zdroj.
4. Klikněte na **Next** a počkejte na zprávu **Inspect** (*Inspecting the online source…*, tj. kontroluje se
   online zdroj). U zdroje, který se stahuje předem, zpráva uvede, kolik dat koridor potřebuje.
5. Klikněte na **Next**, zkontrolujte **Settings** — především **Buffer half-width** (poloviční šířku
   koridoru) a **Download limit** (limit stahování) — a klikněte na **Import**.
6. Přečtěte si **Result** a klikněte na **Close**.

![Krok 1 Source s online zdroji: Copernicus DEM GLO-30, budovy ČÚZK a katastrální mapa ČÚZK, každý s licencí, a pod nimi druh dat k importu (Kind)](../img/06-import-online.png)

| Online zdroj | Druh | Co to je | Licence | Výchozí koridor |
|---|---|---|---|---|
| **Copernicus DEM GLO-30** | terén | Volně dostupné celosvětové výšky v mřížce asi 30 m. Sledují koruny stromů a střechy budov, ne holý terén (jde o *digitální model povrchu*), proto je používejte jen tam, kde chybějí lepší data o terénu. | licence Copernicus WorldDEM-30 | 2000 m |
| **ČÚZK DMR 4G** | terén | Mřížka výšek holého terénu (digitální model reliéfu) s krokem 5 m, stahovaná po jednotlivých mapových listech. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK DMR 5G** | terén | Výškové body holého terénu (digitální model reliéfu) z celostátního leteckého laserového skenování, stahované po jednotlivých mapových listech. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (sheets)** (mapové listy) | snímky | Letecké snímky České republiky stahované po jednotlivých mapových listech pro práci bez připojení. Velký objem dat: nejprve zkontrolujte velikost. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (WMTS)** | snímky | Letecké snímky České republiky streamované po dlaždicích během prohlížení. Nic se nestahuje předem. | CC BY 4.0 | 250 m |
| **ČÚZK DMP 1G** | terén | Digitální model povrchu i s budovami a stromy. Dává výšky budov a korun; výpočty nad holým terénem jej vynechávají. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK buildings (RÚIAN, INSPIRE)** (budovy) | budovy | Obrysy budov z národního registru. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK ZABAGED** | vegetace, voda | Lesy, křoviny, řady stromů, vodní plochy a toky ze základní báze geografických dat. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **OpenStreetMap (Overpass)** | budovy, vegetace, voda | Stejné druhy objektů z OpenStreetMap, celosvětově. Veřejný server sdílejí všichni, proto jej používejte šetrně. | ODbL 1.0 | 250 m |

Dva zdroje katastru jsou popsány [níže](#katastrální-mapa-a-parcely).

**Download limit** zdrojů s mapovými listy je 500 MB pro DMR 4G, DMR 5G a DMP 1G a 200 MB pro mapové listy ortofota;
import, který potřebuje více, se odmítne dřív, než se cokoli stáhne. Stažená data se uchovávají
v mezipaměti ([kapitola 1](01-installation.md#kde-jsou-uložena-nastavení-a-data)), takže druhý import stejného
území je rychlý. Výšky DMR 4G a DMR 5G jsou ve výškovém systému baltském po vyrovnání, Bpv (EPSG:5705);
použijí se tak, jak jsou, nepřevádějí se.

### Nastavení

![Krok 3 Settings: Horizontal CRS EPSG:5514, Vertical CRS, Coordinate order Auto, Linear unit 1 m, Clip None, Display resolution, No data a Kind](../img/06-import-settings.png)

| Nastavení | Význam |
|---|---|
| **Horizontal CRS** (polohový souřadnicový systém) | Povinné. Souřadnicový systém, ve kterém jsou data. Zadejte kód EPSG nebo slova z názvu (například *5514* nebo *krovak*) a vyberte systém v seznamu vedle pole. Data se při importu převedou do systému projektu. |
| **Vertical CRS** (výškový systém) | Pouze se zaznamená — výšky se netransformují. |
| **Coordinate order** (pořadí souřadnic) | **Auto**, **East-North** (východ–sever) nebo **North-East** (sever–východ). **Auto** použije obvyklé pořadí daného formátu (které to je, uvádí poznámka pod polem). |
| **Linear unit** (délková jednotka) | Počet metrů na jednotku souboru: 1 pro metry, 0,3048 pro stopy. |
| **Clip** (ořez) | Část dat, která se importuje. **Corridor** (koridor): pás kolem trasy s nastavením **Buffer half-width** (poloviční šířka koridoru, nejvýše 5000 m) a u projektu s jedinou trasou s volbou **Only part of the alignment** (jen část trasy) s rozsahem staničení. **Bounding box** (ohraničující obdélník): obdélník v souřadnicovém systému projektu (**Min E**, **Min N**, **Max E**, **Max N**). **None** (žádný): vše, co soubor obsahuje; pro online zdroje se nenabízí. |
| **Download limit** (limit stahování) | Online zdroje stahované předem: největší povolený objem stahování v MB. |
| **Point classes** (třídy bodů) | Pouze LAS: třídy bodů, které se mají ponechat, s podílem každé třídy ve vzorku souboru. Ponechá se každá třída, kterou neodškrtnete. |
| **Display resolution** (rozlišení zobrazení) | Pouze rastry: velikost buňky, na kterou zobrazení cílí. |
| **No data** (bez dat) | Pouze rastry: buňky s touto hodnotou nemají výšku. |
| **Kind** (druh) | Terén, nebo snímky, pokud čtecí modul umí obojí. Terén je výškový povrch; snímky jsou obraz na něm položený. |
| **Re-import of** (nový import zdroje) | Zvolte existující zdroj, chcete-li jej obnovit z nových souborů stejného formátu. Zdroj si zachová svou identitu. **— none —** (žádný) vytvoří nový zdroj. |
| **Attribution** (uvedení autorství) | Komu se při zobrazení dat připisuje autorství. Objeví se ve stavovém řádku a v okně **Data sources**. |
| **Licence** | Podmínky, za nichž jsou data poskytována. |
| **Name** (název) | Název zdroje v projektu. |

![Vyhledávání souřadnicového systému: v poli Horizontal CRS je zadán text krovak a pod ním seznam odpovídajících systémů S-JTSK](../img/06-import-crs-search.png)

### Výsledek

![Krok 5 Result: Imported "sample_terrain_5514" s počty Added 1, Changed 0, Unchanged 0, Removed 0, platným souřadnicovým systémem EPSG:5514 a transformací None needed](../img/06-import-result.png)

Výsledek ukazuje, kolik objektů bylo **Added** (přidáno), **Changed** (změněno), **Unchanged** (beze změny)
a **Removed** (odstraněno; poslední tři údaje jsou důležité při novém importu zdroje), dále **Effective CRS**
(platný souřadnicový systém), **Transformation** (transformaci použitou k převodu do systému projektu),
**Licence** a **Attribution**.

## Terén a snímky ve 3D pohledu

![3D pohled s terénem Copernicus GLO-30 a ortofotem ČÚZK kolem trati Kralupy nad Vltavou – Neratovice. Stavový řádek uvádí autorství dat na obrazovce.](../img/06-terrain-imagery.png)

Terén se sestavuje po dlaždicích: blízko kamery podrobněji, v dálce hruběji. Snímky se pokládají na terén.
Terén i snímky se objevují dlaždici po dlaždici po importu a po každém pohybu kamery.

Pokrývá-li stejné území několik zdrojů terénu, použije se jeden z nich. Pořadí (*přednost*) je:

1. nejprve nejjemnější rozlišení;
2. při stejném rozlišení vlastní soubory před online zdrojem;
3. potom zdroj importovaný jako poslední.

Panel **Layers** (vrstvy) uvádí zdroje každé skupiny v tomto pořadí.

## Panel Layers a zdroje

- Kliknutím na oko zdroje jej skryjete nebo zobrazíte. Skrytý zdroj se ničeho neúčastní: ani 3D pohledu, ani
  karty **Profile**, ani uvedení autorství. Jeho místo zaujmou zdroje pod ním. Skrytí zdroje mění projekt,
  který se tím stane neuloženým.
- Klikněte na zdroj pravým tlačítkem myši a zvolte **Remove from project…** (odebrat z projektu), nebo jej
  vyberte a stiskněte **Delete**, nebo klikněte na **Remove from project…** v panelu **Inspector**. Potvrďte
  tlačítkem **Remove** (odebrat) v okně **Remove source** (odebrat zdroj). Data z projektu zmizí; chcete-li je
  zpět, importujte je znovu nebo projektový soubor znovu otevřete bez uložení.

![Potvrzovací okno Remove source: Remove "Synthetic orthophoto" from the project? s tlačítky Cancel a Remove. Zdrojem je syntetický testovací obraz.](../img/06-remove-source.png)

## Laserové skeny a jiná mračna bodů

Sken stanice, koleje nebo tunelu může v projektu ležet vedle návrhu, aby se daly porovnat.

1. Klikněte na **Import…** a zvolte soubor: LAS, LAZ nebo textový soubor s jedním bodem na řádku (`x y z`, potom
   intenzita, nebo červená, zelená a modrá, nebo obojí).
2. V poli **Import as** (importovat jako) zvolte **Point cloud (scan)** (mračno bodů — sken). Bez této volby se ze
   souboru LAS stane terén.
3. Pokračujte jako u každého zdroje: zkontrolujte souřadnicový systém, zvolte ořez a třídy a data importujte.

Všechny body uvnitř ořezu se zachovají. První import velkého skenu chvíli trvá, protože jej program připraví
k zobrazení: 20 milionů bodů zabere asi minutu. Tato příprava zůstává ve vašem počítači, ne v projektu. Počítač kolegy
sken při prvním otevření projektu připraví znovu a stavový řádek ukazuje, jak je daleko.

**Ve 3D pohledu** se blízké body kreslí hustě a vzdálené řídce. Pod stromem panelu **Layers** (vrstvy):

- **Points' colour** (barva bodů) ukáže vlastní barvu bodů, jejich výšku, intenzitu nebo třídu;
- **Points' size** (velikost bodů) body zvětší nebo zmenší;
- **Points drawn** (kreslené body) je nejvyšší počet bodů kreslených najednou. Je-li pohled pomalý, snižte jej.

Skupina **Point clouds** (mračna bodů) má ve stromu oko pro každý sken a pro každou třídu, například pro terén, kolejnice
nebo vegetaci.

**Porovnání skenu s návrhem.** Otevřete příčný řez koleje ([kapitola 22](22-sections-and-earthworks.md)). Přes řez se
vykreslí body ležící nejvýše 0,25 m před ním a za ním. Volba **Scan** (sken) je vypne a hned vedle zvolíte jinou
vzdálenost. Hlava kolejnice ve skenu vedle hlavy kolejnice v návrhu hned ukáže, o kolik se kolej posunula.

**Měření na skenu.** V nástroji pro měření ([kapitola 23](23-measure.md)) zaškrtněte **Points of the scan** (body
skenu). Kliknutí potom vezme bod skenu pod kurzorem s jeho vlastními souřadnicemi a výškou. Kde sken žádný bod nemá,
funguje kliknutí jako obvykle.

## Katastrální mapa a parcely

Katastr nemovitostí dávají dva online zdroje, a to jen pro projekt v EPSG:5514 (S-JTSK / Krovak East North).
Projekt v jiném souřadnicovém systému je odmítnut dříve, než se na cokoli zeptá, a zpráva jmenuje oba systémy.

| Online zdroj | Druh | Co to je | Licence |
|---|---|---|---|
| **ČÚZK cadastral map (WMS)** | imagery | Hranice parcel, parcelní čísla a budovy, kreslené přes snímky pod nimi. Streamuje se při prohlížení, nic se předem nestahuje. | CC BY 4.0 |
| **ČÚZK cadastral parcels (INSPIRE)** | base map | Hranice a číslo každé parcely jako čáry a texty pro podkladovou mapu, výkresové listy a kontroly. Stahuje se jednou pro koridor. | CC BY 4.0 |

- **Vrstvy mapy.** Krok Settings nabízí **Parcel boundaries** (hranice parcel), **Parcel numbers** (parcelní
  čísla) a **Buildings** (budovy). První dvě jsou zaškrtnuté; zaškrtněte vrstvy, které chcete kreslit.
- **Překryv.** Katastrální mapa kreslí čáry na průhledném pozadí, proto se klade přes ortofoto, místo aby je
  nahradila. Ve výchozím stavu se kreslí na 80 %.
- **Průhlednost.** Vyberte zdroj snímků v panelu **Layers** a pod **Terrain opacity** se objeví posuvník
  **Imagery opacity**. Posuňte jej mezi 0 a 100 %; potah se složí znovu, jakmile se posuvník zastaví. Při 0 % se
  mapa nekreslí vůbec. Průhlednost se ukládá s projektem a Ctrl+Z změnu vrátí.
- **Měřítko.** Služba kreslí hranice parcel do 1:5000 a parcelní čísla do 1:2000. Daleko od terénu se na nic
  neptá a stavový řádek řekne, v jakém měřítku se mapa kreslí.
- **Parcely.** Zdroj parcel se ptá na koridor po oknech nejvýše 1 km × 1 km a nejvýše na 20 000 parcel. Koridor
  s více parcelami je odmítnut s jejich počtem; nikdy se nezkrátí. Hranice a čísla leží ve 3D pohledu na terénu.
- **Dotčené parcely.** Zaškrtněte **Parcels** v **Export report…** ([kapitola 24](24-quantities-and-cost.md)) a
  dostanete tabulku každé parcely, kterou protíná půdorys zemních prací návrhu, s jejím číslem, katastrálním
  územím a plochou uvnitř půdorysu, v CSV nebo XLSX. Půdorys je obrys vedený body napojení svahů postaveného
  koridoru. Kontroly dávají týž seznam jako `parcels` v `checks.issues` pro skript nebo agenta.

## Inspektor u zdroje

Klikněte na zdroj v panelu **Layers**.

![Panel Inspector pro zdroj terénu „Synthetic cutting“: Name, Kind, Attribution, Licence, zaškrtávací políčko Surface model, Imported, Details a Remove from project. Zdrojem jsou syntetická testovací data z repozitáře.](../img/06-inspector-source.png)

| Řádek | Význam |
|---|---|
| **Name** (název) | Název zdroje; můžete zadat nový. |
| **Kind** (druh) | Terén, nebo snímky, a formát. |
| **State** (stav) | Zobrazí se jen tehdy, když platí: *Hidden in the view* (skryto v pohledu), nebo *Its files are not in this project file* (jeho soubory nejsou v tomto projektovém souboru — zdroj se otevřel jako nedostupný: jeho data v projektovém souboru nebyla, nebo jeho čtecí modul či online služba při otevírání projektu selhaly). |
| **Attribution**, **Licence** (uvedení autorství, licence) | U vlastních souborů je lze upravit. U online zdroje pocházejí od poskytovatele a poznámka uvádí *Set by the data provider: …* (nastaveno poskytovatelem dat: …). |
| **Heights** (výšky) | Pouze terén: zaškrtávací políčko **Surface model** (model povrchu — koruny stromů a střechy, ne holý terén; výpočet zemních prací jej nebere v úvahu). U vlastních souborů je lze upravit. |
| **Imported** (importováno) | Datum a čas importu (UTC). |
| **Details ▸** (podrobnosti) | Původ dat, uvedený a platný souřadnicový systém, transformace, ořez, rozlišení, počet objektů a další nastavení importu. |

Změna názvu, uvedení autorství, licence nebo označení modelu povrchu změní projekt na neuložený.

## Uvádění autorství a okno Data sources

Kdykoli je na obrazovce terén nebo snímky, pravý konec stavového řádku ukazuje uvedení autorství zdrojů,
které se na pohledu podílejí. Kliknutím na něj nebo klávesami **Ctrl+Shift+D** otevřete okno **Data sources**
(zdroje dat). Uvádí každý zdroj na obrazovce s jeho uvedením autorství, licencí a upozorněními. Uvádí také
varování naposledy otevřeného projektu (**Project warnings** — varování projektu)
a snímků (**Imagery warnings** — varování snímků). Tlačítko **Close** okno zavře.

![Okno Data sources: Terrain · Copernicus GLO-30 s uvedením autorství, licencí a upozorněním na odpovědnost a Imagery · ČÚZK orthophoto s © ČÚZK a CC BY 4.0](../img/06-data-sources.png)

## Hranice zdrojů

Klikněte na **Source boundaries** (hranice zdrojů) ve skupině **View** (nebo stiskněte **B**); každý zdroj
terénu se tónuje vlastní barvou a jeho okraje se vykreslí na snímky. Uvidíte tak, který zdroj kde určuje
terén. Malý barevný čtvereček před položkou terénu v okně **Data sources** ukazuje jeho barvu. Dalším
kliknutím na tlačítko zobrazení vypnete.

## Karta Profile

Karta **Profile** vedle karty **Timeline** (časová osa) ukazuje podélný řez vykreslovanou trasou: výšku
temene kolejnice, linii terénu pod osou koleje a zářezy a násypy.

![Karta Profile se syntetickým terénem: kolejnice a linie terénu od km 12.5 do km 17.5 při desetinásobném zvětšení výškového měřítka, zářez vystínovaný oranžově, šrafovaný úsek bez dat o terénu, kurzor v km 14.827 a údaje vpravo](../img/06-profile.png)

| Ovládací prvek | Možnosti |
|---|---|
| šířka okna (popisek **Window width**) | **1 km**, **5 km** (výchozí), **Whole line** (celá trať) |
| zvětšení výškového měřítka (popisek **Vertical exaggeration**) | **1×**, **5×**, **10×** (výchozí), **Fit** (přizpůsobit) |

Okno je vystředěno na kurzor, který sleduje čelní vozidlo jízdy (bez jízdy stojí na začátku trasy).
Kliknutím do grafu přesunete jízdu do tohoto staničení.

Legenda: **Cut** (zářez; oranžově), **Fill** (násyp; modře), **No ground data** (bez dat o terénu;
šrafováno: pod kolejí v tomto místě není žádný terén, například voda pod mostem).

Údaje vpravo se vztahují ke kurzoru — nebo k ukazateli myši, dokud je nad grafem; pak jsou označeny
*(pointer)* (ukazatel):

| Řádek | Význam |
|---|---|
| *km …* | Staničení. |
| **Rail** (kolejnice) | Výška temene kolejnice v m. |
| **Ground** (terén) | Výška terénu pod osou koleje v m. |
| **Ground − rail** (terén − kolejnice) | Jejich rozdíl; kladný tam, kde je terén výše (zářez). |
| **Cut**, **Fill** (zářez, násyp) | Plocha příčného řezu v zářezu a v násypu v m². |
| **Source** (zdroj) | Zdroj terénu, který v tomto místě určuje terén. |

Jak se zářez a násyp počítají: v každém staničení (každých 10 m) se vede příčný řez kolmo ke koleji. Pláň
železničního spodku široká 6,0 m leží 0,8 m pod temenem kolejnice; její svahy v zářezu stoupají k terénu,
v násypu k němu klesají, se sklonem 1 : 1,5 (svisle : vodorovně). Zářez je plocha, kde terén leží nad tímto
vzorovým příčným řezem, násyp plocha, kde vzorový řez leží nad terénem. Převýšení se nebere v úvahu.

Hlášení v grafu:

| Hlášení | Význam |
|---|---|
| *No terrain covers this alignment — import terrain to see the ground* (trasu nepokrývá žádný terén — importujte terén) | Pod tratí není žádný zdroj terénu. |
| *Only a surface model covers this alignment (…) — import bare-ground terrain for cut and fill* (trasu pokrývá jen model povrchu — pro zářezy a násypy importujte holý terén) | Je k dispozici jen model povrchu (například Copernicus GLO-30); vykreslí se, ale zářezy a násypy vyžadují data holého terénu. |
| *Vertical profile is idealised in this dataset* (výškové řešení je v těchto datech idealizované) | Trasa je označena jako idealizovaná ([kapitola 3](03-projects-and-alignments.md#prohlížení-trasy)): její výšky jsou návrhovým přiblížením. |
| *The ground profile could not be computed* (podélný řez terénem nelze vypočítat) | Klikněte na **Retry** (zkusit znovu). |

---

Předchozí: [Přehrávání jízdy vlaku](05-kinematic-playback.md) · Další:
[Obálka koridoru a mapové listy ČÚZK](07-corridor-envelope.md)
