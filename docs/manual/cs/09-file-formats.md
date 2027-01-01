# 9. Formáty souborů

[Obsah](index.md) · [English](../en/09-file-formats.md)

Tato kapitola uvádí soubory, které COYPU Builder čte a zapisuje.

## Přehled

| Přípona | Co to je | Kdo ho vytváří | Builder čte přes | Builder zapisuje přes |
|---|---|---|---|---|
| `.coypub` | Projekt COYPU Builder | COYPU Builder | **Otevřít…**, **Nedávné**, `--project` | **Uložit**, **Uložit jako…** |
| `.coypu` | Projekt programu COYPU s trasou a simulovanými jízdami | COYPU | **Otevřít jízdu…**, `--project` | — |
| `.xml` | Trasa LandXML 1.2 | COYPU Feeder, COYPU, jiný návrhový software | **Nový** › **Z LandXML**, `--project`, `inspect`, `envelope`, `cuzk` | příkazy `landxml export` a `export --landxml` ([kapitola 8](08-command-line-tools.md)) |
| `.tif`, `.tiff` | Výšková mřížka GeoTIFF (terén) nebo georeferencovaný obraz (snímky) | zeměměřické úřady, software GIS, ČÚZK DMR 4G | **Importovat…** | — |
| `.las`, `.laz` | Mračno bodů LAS (terén) | laserové skenování, ČÚZK DMR 5G | **Importovat…** | — |
| `.xml`, `.landxml` | Povrch LandXML (terén jako TIN) | návrhový software | **Importovat…** | — |
| `.jpg`, `.jpeg`, `.png` + world file | Georeferencovaný obraz (snímky) | software GIS, ortofoto ČÚZK | **Importovat…** | — |
| `.zip` | Kterýkoli z výše uvedených souborů terénu nebo obrazů, zabalený; mapové listy ČÚZK | ČÚZK, vy | **Importovat…** | `cuzk download` ukládá mapové listy ČÚZK |
| `.wmts` | Popis služby ortofota ČÚZK | COYPU Builder (ve své mezipaměti) | **Importovat…** | online zdroj *ČÚZK ortofoto (WMTS)* |
| `.dxf` | Výkres DXF: podkladová mapa (čáry, body, texty) nebo zaměření (body a zlomové čáry) | CAD software, COYPU Builder | **Importovat…** nebo přetažení do okna | **Exportovat…**, **Model jako DXF…** |
| `.wms`, `.parcels` | Popisy katastrální mapy a parcel ČÚZK | COYPU Builder (ve své mezipaměti) | **Importovat…** | online zdroje stejných názvů |
| `.gpkg` | GeoPackage: budovy, vegetace, voda | software GIS | **Importovat…** | — |
| `.geojson`, `.json`, `.shp` | GeoJSON nebo Shapefile: budovy, vegetace, voda | software GIS | **Importovat…** | — |
| `.osm` | Data OpenStreetMap (OSM XML): budovy, vegetace, voda | OpenStreetMap | **Importovat…** | — |
| `.gml`, `.xml`, `.json` | Budovy CityGML, INSPIRE nebo CityJSON | zeměměřické úřady | **Importovat…** | — |
| `.ifc` | IFC 4.3: trasy, ze kterých lze navrhovat; jakýkoli model jako kontext | software BIM, COYPU Builder | **Importovat trasy IFC…**, **Nový**, **Importovat…** | **Exportovat IFC…** ([kapitola 26](26-ifc.md)) |
| `.gltf`, `.glb`, `.obj` | 3D model jednoho objektu do knihovny | software pro 3D modelování | **Importovat…** na kartě **Model** ([kapitola 18](18-library-and-placement.md#import-modelu)) | scénu zapíše **Exportovat glTF…** na kartě **Model** ([kapitola 26](26-ifc.md#export-gltf)) i příkaz `export --gltf` |
| `.pdf`, `.svg`, `.png` | Výkresové listy; obrázky a snímky videa | COYPU Builder | — | **Exportovat…** na kartě **Výkresy** (Drawings) ([kapitola 25](25-drawings.md#export)), panel **Výstup** (Output) ([kapitola 28](28-presentation-and-output.md)) |
| `.csv` | Body PI a VPI návrhu; výměry a náklady | vy, COYPU Builder | **Z CSV…** ([kapitola 13](13-starting-a-design.md#import-a-export-csv)) | **Do CSV…**, **Exportovat…** |
| `.xlsx` | Výměry a náklady | COYPU Builder | — | **Exportovat…** ([kapitola 24](24-quantities-and-cost.md#export-sestavy)) |
| `.bcf`, `.bcfzip` | Připomínky | software BIM, COYPU Builder | **Importovat BCF…** | **Exportovat BCF…** ([kapitola 27](27-review-topics.md)) |
| `.yaml`, `.yml`; složka nebo `.zip` s nimi | Definice: balíčky pravidel, řezy, rodiny, položky, šablony, ceníky; katalogové balíčky | vy | příkaz pro import daného druhu, **Importovat balíček…** ([kapitola 33](33-catalogue-packs.md)) | — |
| `.geojson`, `.json` | Obálka koridoru | COYPU Builder | `cuzk --envelope` | **Export obálky…**, `envelope` |
| `.shp` (+ `.shx`, `.dbf`, `.prj`, `.cpg`) | Obálka koridoru jako Shapefile | COYPU Builder | `cuzk --envelope` | **Export obálky…**, `envelope` |
| `cuzk_manifest.json` | Seznam stažených mapových listů ČÚZK s kontrolními součty | `cuzk download` | `cuzk download` | `cuzk download` |
| `settings.cfg` | Nastavení klienta | COYPU Builder | při spuštění | při změně nastavení |
| `config.toml` | Konfigurace backendu (nepovinná) | vy | při spuštění backendu | — |
| `backend-<pid>.json` | Záznam o běžícím backendu | backend | klient, spouštěcí skript | backend |

## `.coypub` — projekt COYPU Builder

Jeden soubor je jedna databáze SQLite. Obsahuje:

- souřadnicový systém projektu a základní bod projektu;
- trasy s jejich geometrií, názvy, druhy dopravy a s údajem, zda je výškové řešení idealizované;
- návrhy, výhybky a křížení, mosty a jiné stavební objekty, umístěné objekty, listy a zbytek vaší práce, s
  variantami, etapami a historií;
- definice, které projekt používá, například jeho balíčky pravidel, řezy a rodiny;
- importované jízdy s jejich zastaveními a vlaky. Jízdy vypočtené v Builderu se neukládají; vypočtěte je znovu;
- u každého zdroje importovaného ze souborů: jeho nastavení, jeho původ (názvy souborů, kontrolní součty,
  licenci, uvedení autorství) a kopii samotných importovaných souborů, takže se projekt otevře i na jiném
  počítači. Zdroj připojený odkazem má místo kopie relativní odkaz, nikdy cestu ke složce ve vašem počítači
  ([kapitola 38](38-working-in-a-team.md));
- u každého online zdroje pouze jeho nastavení. Při otevření projektu se data přečtou z mezipaměti, a pokud tam
  už nejsou, stáhnou se znovu;
- viditelnost (oko) každého zdroje.

Soubor se nejprve zapíše do dočasného souboru vedle cílového souboru a ten pak cílový soubor nahradí, takže
přerušené ukládání ponechá starý soubor nedotčený. Soubor zapsaný novější verzí COYPU Builder se odmítne;
soubor ze starší verze se při otevření převede v paměti a na disku se změní, až když projekt uložíte.
V jednom projektovém souboru může být nejvýše 256 zdrojů.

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
| Rastr GeoTIFF | Výšky se čtou z pásma 1; hodnotu, která znamená „bez dat“, lze nastavit při importu. Několik mapových listů tvoří jeden zdroj. |
| Mračno bodů LAS / LAZ | Třídy bodů lze zvolit při importu. Body se triangulují. |
| Povrch LandXML | TIN (`Surface` s body a plochami). |
| Georeferencovaný obraz | 1, 3 nebo 4 pásma. Poloha pochází ze samotného souboru GeoTIFF nebo ze souboru world file (`.tfw`, `.tifw`, `.jgw`, `.jpgw`, `.pgw`, `.pngw`, `.wld`). |
| Mapový list ortofota ČÚZK | Soubor `.zip` tak, jak jej ČÚZK distribuuje (JPEG s jeho souborem world file), rozpoznaný podle kódu mapového listu na začátku názvu. |

Souřadnicový systém souboru musí být buď uveden v souboru, nebo zvolen v dialogu importu. Výšky se nikdy
nepřevádějí.

## Výkresy DXF (`.dxf`)

Soubor DXF se importuje jako jeden ze dvou druhů, který se zvolí v dialogu importu:

- **Podkladová mapa** — čáry, body a texty výkresu se kreslí ve 3D pohledu, po jednotlivých hladinách DXF. Je-li
  v projektu terén a soubor nemá výšky Z, položí se podkladová mapa na terén.
- **Zaměření** — body a zlomové čáry se stanou povrchem terénu. Zaměření potřebuje alespoň tři body. Vrcholy
  zlomových čar se přidají k povrchu, ale čáry samy se jako hrany nevynucují, takže je trojúhelník může křížit;
  import to uvede ve varování.

Volby DXF v dialogu importu jsou:

| Volba | Co dělá |
|---|---|
| **Jednotka výkresu** | Metry na jednotku výkresu. `0` přečte jednotku, kterou soubor deklaruje; soubor, který žádnou neudává, se přečte jako metry, s varováním. |
| **Pořadí souřadnic** | Automaticky, východ–sever nebo sever–východ, jako u ostatních formátů. |
| **Výšky** | *Automaticky* (na terén, je-li v projektu terén a soubor nemá Z), *Podle Z v souboru*, *Položit na terén*, nebo *Vodorovně* v jedné výšce. |
| **Atribut popisu** | Atribut bloku, jehož hodnota popisuje bod. Popisky se zobrazují u 2 000 bodů nejbližších ke kameře, do 300 m. |
| **Atribut výšky** | U zaměření: atribut bloku, který udává výšku bloku. Prázdné pole použije Z bloku. |
| **Vrstvy**, **Ořez** | Jako u ostatních formátů. |

Každá hladina DXF podkladové mapy má v panelu **Vrstvy** (Layers) vlastní ikonu oka. Skrytá hladina zůstane
součástí zdroje a po uložení a novém otevření projektu zůstane skrytá; přepnutí oka lze vrátit jako každou jinou
změnu.

Soubor DXF se odmítne s uvedením důvodu, pokud:

- je to soubor DWG (nejprve ho uložte jako DXF);
- je blok vnořen hlouběji než 16 úrovní, nebo blok obsahuje sám sebe;
- je větší, než limit importu dovoluje, nebo má příliš mnoho prvků.

Poškozený soubor DXF se opraví, pokud jej čtečka opravit dokáže, a import uvede, kolik oprav provedl.

### Připojení výkresu

Přetáhněte soubor `.dxf` do okna, nebo ho zvolte přes **Importovat…**. Krok **Nastavení** ukáže náhled: výkres v
půdorysu s trasami projektu, jeho vzdálenost od nich a jeho hladiny s barvami a počty prvků. Zaškrtněte hladiny,
které se mají načíst. Výkres svůj souřadnicový systém neuvádí, formulář proto nabídne systém projektu. Leží-li
výkres mnoho kilometrů daleko, je špatně souřadnicový systém, pořadí os nebo jednotka výkresu; změňte je a
náhled se přizpůsobí.

![Nastavení importu s náhledem výkresu](../img/09-dxf-preview.png)

Když se soubor na disku změní, jeho řádek v panelu **Vrstvy** ukáže *změněn na disku*. Klikněte na řádek pravým
tlačítkem a zvolte **Obnovit ze souboru**: výkres se znovu načte se stejným nastavením, nebo **Importovat
znovu…** pro jiný soubor. Projekt otevřený ze souboru najde vložený výkres tam, kde byl v tomto
počítači; v jiném počítači použijte **Importovat znovu…**. Připojený výkres se najde podle odkazu
([kapitola 38](38-working-in-a-team.md)).

Výkres na špatném místě lze posunout: klikněte na jeho řádek pravým tlačítkem a zvolte **Posunout podle bodů…**.
Klikněte na bod výkresu, potom na místo, kam patří, a totéž zopakujte pro druhý bod. Výkres se posune, otočí a
změní měřítko; **Zachovat velikost výkresu** měřítko nemění a klávesou `Enter` po první dvojici výkres jen
posunete. Při obnovení ze souboru posun zůstane.

Připojený výkres může ležet pod situací na listu ([kapitola 25](25-drawings.md#katastr-a-parcely-na-situaci)).

### Návrh z nakreslené čáry

Klikněte pravým tlačítkem na řádek výkresu v panelu **Vrstvy** a zvolte **Vytvořit návrh z čáry…**, potom
klikněte na čáru ve 3D pohledu. Dialog vypíše přímé a oblouky, které v ní rozpoznal, a největší vzdálenost mezi
čárou a návrhem, který se kreslí přes ni. Pro čáru kreslenou od ruky zvětšete toleranci. **Vytvořit návrh**
přidá běžný návrh; jedno **Zpět** ho odebere. Přechodnice se rozpozná jako několik oblouků, ne jako přechodnice.

### Model jako DXF

**Model jako DXF…** na kartě **Výkresy** zapíše celou variantu, nebo úsek jedné koleje, ve skutečných
souřadnicích v metrech, jako půdorys nebo s výškami. Dialog vypíše hladiny s názvy a barvami a každou lze
přejmenovat nebo vypnout. Osy jsou úsečky a oblouky, umístěné objekty jsou bloky se svým názvem, typem a
staničením jako atributy. Vrstevnice a trojúhelníky terénu jsou vypnuté, dokud je nezaškrtnete. Souhrn uvede,
kolik prvků se zapsalo a co se vynechalo.

## Obálka koridoru (`.geojson`, `.shp`)

Jeden polygon kolem trasy (tras) s atributy `name`, `buffer_m`, `sta_from`, `sta_to`, `crs_src`, `created`
a `tool` ([kapitola 7](07-corridor-envelope.md#co-soubor-obsahuje)).

| | GeoJSON | Shapefile |
|---|---|---|
| Výchozí souřadnicový systém | EPSG:4326 (WGS 84), jako zeměpisná délka, zeměpisná šířka | systém projektu |
| Jiné systémy | možné s kódem EPSG; soubor pak obsahuje člen `crs`, který je mimo standard GeoJSON (RFC 7946) | popisuje jej soubor `.prj` |
| Soubory | jeden | pět: `.shp`, `.shx`, `.dbf`, `.prj`, `.cpg` (UTF-8) |

## `settings.cfg` — nastavení klienta

Malý textový soubor v konfiguračním formátu Godotu ve složce `%APPDATA%\Godot\app_userdata\COYPU Builder\`.
Uchovává jazyk, motiv, barvu ovládání a barvy grafů, místo a průsvitnost panelů, režim zobrazení, neprůhlednost terénu, volby vyhlazování
hran, přepínač **Hranice zdrojů**, meze diagnostiky a seznam naposledy otevřených projektových souborů (nejvýše
osm). Nikdy není součástí projektu. Jeho smazáním obnovíte výchozí nastavení.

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
