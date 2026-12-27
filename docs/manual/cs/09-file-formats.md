# 9. Formáty souborů

[Obsah](index.md) · [English](../en/09-file-formats.md)

Tato kapitola uvádí soubory, které COYPU Builder čte a zapisuje.

## Přehled

| Přípona | Co to je | Kdo jej vytváří | Builder čte přes | Builder zapisuje přes |
|---|---|---|---|---|
| `.coypub` | Projekt COYPU Builder | COYPU Builder | **Open…** (otevřít), **Recent** (naposledy otevřené), `--project` | **Save** (uložit), **Save As…** (uložit jako) |
| `.coypu` | Projekt programu COYPU s trasou a simulovanými jízdami | COYPU | **Open run…** (otevřít jízdu), `--project` | — |
| `.xml` | Trasa LandXML 1.2 | COYPU Feeder, COYPU, jiný návrhový software | **New** › **From LandXML**, `--project`, `inspect`, `envelope`, `cuzk` | příkazy `landxml export` a `export --landxml` ([kapitola 8](08-command-line-tools.md)) |
| `.tif`, `.tiff` | Výšková mřížka GeoTIFF (terén) nebo georeferencovaný obraz (snímky) | zeměměřické úřady, software GIS, ČÚZK DMR 4G | **Import…** | — |
| `.las`, `.laz` | Mračno bodů LAS (terén) | laserové skenování, ČÚZK DMR 5G | **Import…** | — |
| `.xml`, `.landxml` | Povrch LandXML (terén jako TIN) | návrhový software | **Import…** | — |
| `.jpg`, `.jpeg`, `.png` + world file | Georeferencovaný obraz (snímky) | software GIS, ortofoto ČÚZK | **Import…** | — |
| `.zip` | Kterýkoli z výše uvedených souborů terénu nebo obrazů, zabalený; mapové listy ČÚZK | ČÚZK, vy | **Import…** | `cuzk download` ukládá mapové listy ČÚZK |
| `.wmts` | Popis služby ortofota ČÚZK | COYPU Builder (ve své mezipaměti) | **Import…** | online zdroj **ČÚZK ortofoto (WMTS)** |
| `.dxf` | Výkres DXF: podkladová mapa (čáry, body, texty) nebo zaměření (body a zlomové čáry) | CAD software, COYPU Builder | **Import…** nebo přetažení do okna | **Export…** (listy), **Model as DXF…** |
| `.wms`, `.parcels` | Popisy katastrální mapy a parcel ČÚZK | COYPU Builder (ve své mezipaměti) | **Import…** | online zdroje stejných názvů |
| `.gpkg` | GeoPackage: budovy, vegetace, voda | software GIS | **Import…** | — |
| `.geojson`, `.json`, `.shp` | GeoJSON nebo Shapefile: budovy, vegetace, voda | software GIS | **Import…** | — |
| `.osm` | Data OpenStreetMap (OSM XML): budovy, vegetace, voda | OpenStreetMap | **Import…** | — |
| `.gml`, `.xml`, `.json` | Budovy CityGML, INSPIRE nebo CityJSON | zeměměřické úřady | **Import…** | — |
| `.ifc` | IFC 4.3: trasy, ze kterých lze navrhovat; jakýkoli model jako kontext | software BIM, COYPU Builder | **Import IFC alignments…**, **New**, **Import…** | **Export IFC…** ([kapitola 26](26-ifc.md)) |
| `.gltf`, `.glb`, `.obj` | 3D model jednoho objektu do knihovny | software pro 3D modelování | **Import…** na kartě **Model** ([kapitola 18](18-library-and-placement.md#import-modelu)) | scénu zapíše **Export glTF…** na kartě **Model** ([kapitola 26](26-ifc.md#export-gltf)) i příkaz `export --gltf` |
| `.pdf`, `.svg`, `.png` | Výkresové listy; obrázky a snímky videa | COYPU Builder | — | **Export…** na kartě **Drawings** ([kapitola 25](25-drawings.md#export)), režim **Output** ([kapitola 28](28-presentation-and-output.md)) |
| `.csv` | Body PI a VPI návrhu; výměry a náklady | vy, COYPU Builder | **Import CSV…** ([kapitola 13](13-starting-a-design.md#import-a-export-csv)) | **Export CSV…**, **Export report…** |
| `.xlsx` | Výměry a náklady | COYPU Builder | — | **Export report…** ([kapitola 24](24-quantities-and-cost.md#export-sestavy)) |
| `.bcf`, `.bcfzip` | Připomínky k revizi | software BIM, COYPU Builder | **Import BCF…** | **Export BCF…** ([kapitola 27](27-review-topics.md)) |
| `.yaml`, `.yml`; složka nebo `.zip` s nimi | Definice: balíčky pravidel, řezy, rodiny, prvky, šablony, ceníky; katalogové balíčky | vy | příkaz pro import daného druhu, **Import pack…** ([kapitola 33](33-catalogue-packs.md)) | — |
| `.geojson`, `.json` | Obálka koridoru | COYPU Builder | `cuzk --envelope` | **Export envelope…** (exportovat obálku), `envelope` |
| `.shp` (+ `.shx`, `.dbf`, `.prj`, `.cpg`) | Obálka koridoru jako Shapefile | COYPU Builder | `cuzk --envelope` | **Export envelope…**, `envelope` |
| `cuzk_manifest.json` | Seznam stažených mapových listů ČÚZK s kontrolními součty | `cuzk download` | `cuzk download` | `cuzk download` |
| `settings.cfg` | Nastavení klienta | COYPU Builder | při spuštění | při změně nastavení |
| `config.toml` | Konfigurace backendu (nepovinná) | vy | při spuštění backendu | — |
| `backend-<pid>.json` | Záznam o běžícím backendu | backend | klient, spouštěcí skript | backend |

## `.coypub` — projekt COYPU Builder

Jeden soubor je jedna databáze SQLite. Obsahuje:

- souřadnicový systém projektu a základní bod projektu;
- trasy s jejich geometrií, názvy, druhy dopravy a označením idealizovaného výškového řešení;
- návrhy, výhybky a křížení, mosty a jiné objekty, umístěné prvky, listy a zbytek vaší práce, s variantami, etapami
  a historií;
- definice, které projekt používá, například jeho balíčky pravidel, řezy a rodiny;
- importované jízdy s jejich zastaveními a vlaky. Jízdy vypočtené v Builderu se neukládají; vypočtěte je znovu;
- u každého zdroje importovaného ze souborů: jeho nastavení, jeho původ (názvy souborů, kontrolní součty,
  licenci, uvedení autorství) a kopii samotných importovaných souborů, takže se projekt otevře i na jiném
  počítači. Zdroj připojený odkazem má místo kopie relativní odkaz, nikdy cestu ke složce ve vašem počítači
  ([kapitola 38](38-working-in-a-team.md));
- u každého online zdroje pouze jeho nastavení. Při otevření projektu se přečtou tytéž soubory
  z mezipaměti, nebo se data stáhnou znovu, pokud tam už nejsou;
- viditelnost (oko) každého zdroje.

Soubor se nejprve zapíše do dočasného souboru vedle cílového souboru a ten pak cílový soubor nahradí, takže
přerušené ukládání ponechá starý soubor nedotčený. Soubor zapsaný novější verzí COYPU Builder se odmítne;
soubor ze starší verze se při otevření převede v kopii a soubor na disku se změní, až když projekt uložíte.
Jeden projektový soubor pojme nejvýše 256 zdrojů.

## `.coypu` — projekt programu COYPU

Archiv ZIP zapsaný programem COYPU (verze formátu 1 a 2). Builder z něj čte tři druhy položek: data projektu
(`project.json`), položku datové sady `karto/dataset.json`, pokud je přítomna, a vloženou trasu LandXML
(`assets/*.xml`). Z nich převezme trasu (optimalizovanou, pokud ji COYPU optimalizoval a data projdou
kontrolami konzistence), simulované jízdy (čas, staničení a rychlost), zastavení s dobami pobytu, vozidla
a nastavení, se kterým se jízda počítá. Builder soubory `.coypu` nikdy nezapisuje a otevřený soubor nemění.

## Trasa LandXML (`.xml`)

Builder čte a zapisuje LandXML 1.2 s prvky `Alignment`, `CoordGeom` (`Line`, `Curve`, `Spiral`), `Profile` / `ProfAlign` a `Cant`.
Pravidla pro souřadnice, staničení, převýšení a souřadnicový systém uvádí
[kapitola 3](03-projects-and-alignments.md#co-builder-z-landxml-čte).

## Soubory terénu a snímků

| Formát | Poznámky |
|---|---|
| Rastr GeoTIFF | Výšky se čtou z pásma 1; hodnotu „bez dat“ lze nastavit při importu. Několik mapových listů tvoří jeden zdroj. |
| Mračno bodů LAS / LAZ | Třídy bodů lze zvolit při importu. Body se triangulují. |
| Povrch LandXML | TIN (`Surface` s body a plochami). |
| Georeferencovaný obraz | 1, 3 nebo 4 pásma. Poloha pochází ze samotného souboru GeoTIFF nebo ze souboru world file (`.tfw`, `.tifw`, `.jgw`, `.jpgw`, `.pgw`, `.pngw`, `.wld`). |
| Mapový list ortofota ČÚZK | Soubor `.zip` tak, jak jej ČÚZK distribuuje (JPEG s jeho souborem world file), rozpoznaný podle kódu mapového listu na začátku názvu. |

Souřadnicový systém souboru musí být buď uveden v souboru, nebo zvolen v dialogu importu. Výšky se nikdy
nepřevádějí.

## Výkresy DXF (`.dxf`)

Soubor DXF se importuje jako jeden ze dvou druhů, který se zvolí v dialogu importu:

- **Podkladová mapa** — čáry, body a texty výkresu se kreslí nad pohledem, po jednotlivých vrstvách DXF. Podkladová
  mapa se zobrazí na terénu, je-li v projektu terén a soubor nemá výšky Z.
- **Zaměření** — body a zlomové čáry se stanou povrchem terénu. Zaměření potřebuje alespoň tři body. Zlomové čáry
  přidají své vrcholy k povrchu; nevynucují se jako omezení, takže trojúhelník může některou z nich překřížit, a import
  to uvede ve varování.

Volby DXF v dialogu importu jsou:

| Volba | Co dělá |
|---|---|
| Jednotka výkresu | Metry na jednotku výkresu. `0` přečte jednotku, kterou soubor deklaruje; soubor, který žádnou neudává, se přečte jako metry, s varováním. |
| Pořadí souřadnic | Automaticky, východ–sever nebo sever–východ, jako u ostatních formátů. |
| Výšky | *Automaticky* (převzetí na terén, je-li v projektu terén a soubor nemá Z), *Z ze souboru*, *Převzetí na terén*, nebo *Plochý* s jednou výškou. |
| Atribut popisku | Atribut bloku, jehož hodnota popisuje bod. Popisky se zobrazují u 2 000 nejbližších k kameře, do 300 m. |
| Atribut výšky | U zaměření: atribut bloku, který udává výšku bloku. Prázdné pole použije Z bloku. |
| Vrstvy, výřez | Jako u ostatních formátů. |

Každá vrstva DXF podkladové mapy má v panelu Vrstvy vlastní oko. Skrytá vrstva zůstane u zdroje a po uložení
a znovuotevření projektu zůstane skrytá; oko se vrací zpět jako každá jiná změna.

Soubor DXF se odmítne s uvedením důvodu, pokud:

- je to soubor DWG (nejprve jej uložte jako DXF);
- je blok vnořen hlouběji než 16 úrovní, nebo blok obsahuje sám sebe;
- je větší než limit importu, nebo má více primitiv, než limit dovoluje.

Poškozený soubor DXF se opraví, pokud jej čtečka opravit dokáže, a import uvede, kolik oprav provedl.

### Připojení výkresu

Přetáhněte soubor `.dxf` do okna, nebo jej zvolte přes **Import…**. Nastavení ukáže náhled: výkres v půdorysu
s osami projektu, jak daleko od nich leží, a jeho vrstvy s barvami a počty. Zaškrtněte vrstvy, které se mají
načíst. Výkres souřadnicový systém neudává, formulář proto začíná systémem projektu. Vzdálenost mnoha kilometrů
znamená špatný souřadnicový systém, pořadí os nebo jednotku výkresu; změňte je a náhled se přizpůsobí.

![Nastavení importu s náhledem výkresu](../img/09-dxf-preview.png)

Když se soubor na disku změní, jeho řádek v panelu Vrstvy ukáže *changed on disk* (změněno na disku). Klepněte na
řádek pravým tlačítkem a zvolte **Refresh from the file** (obnovit ze souboru), které jej znovu načte se stejným
nastavením, nebo **Re-import…** pro jiný soubor. Projekt otevřený ze souboru najde vložený výkres tam, kde byl
v tomto počítači; v jiném počítači použijte **Re-import…**. Připojený výkres se najde podle odkazu
([kapitola 38](38-working-in-a-team.md)).

Výkres na špatném místě lze posunout: klepněte na jeho řádek pravým tlačítkem a zvolte **Move by points…**
(posunout podle bodů). Klepněte na bod výkresu, potom na místo, kam patří, a totéž zopakujte pro druhý bod. Výkres
se posune, otočí a změní měřítko; **Keep the drawing's size** (zachovat velikost výkresu) měřítko nemění a Enter po
první dvojici výkres jen posune. Obnovení posun zachová.

Připojený výkres může ležet pod půdorysem na listu
([kapitola 25](25-drawings.md#katastr-a-parcely-na-půdorysu)).

### Návrh z nakreslené čáry

Klepněte pravým tlačítkem na řádek výkresu v panelu Vrstvy a zvolte **Make a design from a line…** (vytvořit návrh
z čáry), potom klepněte na čáru ve 3D pohledu. Dialog vypíše přímé a oblouky, jak byla přečtena, a největší vzdálenost mezi čárou a návrhem,
který se kreslí přes ni. Pro čáru kreslenou od ruky zvětšete toleranci. **Make design** (vytvořit návrh) přidá běžný
návrh, který odstraní jeden krok zpět. Přechodnice se čte jako oblouky, ne jako přechodnice.

### Model jako DXF

**Model as DXF…** na kartě **Drawings** zapíše celou variantu, nebo úsek jedné koleje, ve skutečných souřadnicích
v metrech, jako půdorys nebo s výškami. Dialog vypíše vrstvy s názvy a barvami a každou lze přejmenovat nebo
vypnout. Osy jsou úsečky a oblouky, prvky jsou bloky se svým názvem, typem a staničením jako atributy. Vrstevnice
a trojúhelníky terénu jsou vypnuté, dokud je nezaškrtnete. Zpráva spočítá, co se zapsalo, a jmenuje, co se
vynechalo.

## Obálka koridoru (`.geojson`, `.shp`)

Jeden polygon kolem trasy (tras) s atributy `name`, `buffer_m`, `sta_from`, `sta_to`, `crs_src`, `created`
a `tool` ([kapitola 7](07-corridor-envelope.md#co-soubor-obsahuje)).

| | GeoJSON | Shapefile |
|---|---|---|
| Výchozí souřadnicový systém | EPSG:4326 (WGS 84), jako zeměpisná délka, zeměpisná šířka | systém projektu |
| Jiné systémy | možné s kódem EPSG; soubor pak obsahuje člen `crs`, který je mimo standard GeoJSON (RFC 7946) | popisuje jej soubor `.prj` |
| Soubory | jeden | pět: `.shp`, `.shx`, `.dbf`, `.prj`, `.cpg` (UTF-8) |

## `settings.cfg` — nastavení klienta

Malý textový soubor v konfiguračním formátu Godotu ve složce
`%APPDATA%\Godot\app_userdata\COYPU Builder\`. Uchovává jazyk, styl rozhraní, průsvitnost panelů, režim zobrazení,
neprůhlednost terénu, volby vyhlazování hran, přepínač **Source boundaries** (hranice zdrojů), meze
diagnostiky a seznam naposledy otevřených projektových souborů (nejvýše osm). Nikdy není součástí projektu.
Jeho smazáním obnovíte výchozí nastavení.

## `config.toml` — konfigurace backendu

Nepovinný soubor ve složce `%APPDATA%\COYPU Builder\`. Pouze se čte, nikdy nezapisuje, a uvádí zásuvné moduly
pro čtení souborů a pro poskytovatele dat, které backend smí načíst. Bez tohoto souboru se žádné zásuvné
moduly nenačtou.

## Záznam o běžícím backendu

`%LOCALAPPDATA%\COYPU Builder\runtime\backend-<pid>.json` obsahuje port, číslo procesu a token relace běžícího
backendu a může jej číst jen váš uživatelský účet. Backend jej při ukončení odstraní; klient a spouštěcí
skript jej čtou, aby se k backendu připojily. Tento soubor nikomu nepředávejte.

---

Předchozí: [Nástroje backendu pro příkazový řádek](08-command-line-tools.md) · Další:
[Řešení problémů](10-troubleshooting.md)
