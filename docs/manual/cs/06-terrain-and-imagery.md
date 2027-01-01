# 6. Terén, letecké snímky a podélný řez terénem

[Obsah](index.md) · [English](../en/06-terrain-and-imagery.md)

Kolem koleje můžete doplnit tyto druhy dat:

- **terén** — výškový povrch území;
- **snímky** — obraz (obvykle letecké ortofoto) položený na terén;
- **budovy**, **vegetace** a **voda** — objekty kolem trati, kreslené ve 3D;
- **modely** — cizí model IFC zobrazený jako kontext ([kapitola 26](26-ifc.md#modely-ifc-jako-okolí));
- **podkladové mapy** — výkres DXF ([kapitola 9](09-file-formats.md#výkresy-dxf-dxf)) nebo katastrální parcely
  ([níže](#katastrální-mapa-a-parcely)) jako čáry a texty.

Z každého importu vznikne v projektu jeden **zdroj**. Zdroj pochází buď z vašich vlastních souborů, nebo
z online služby. Karta **Podélný profil** (Profile) pak ukazuje terén pod kolejí se zářezy a násypy.

## Než začnete

- Musí být otevřen projekt a ten už musí obsahovat trasu: trasa určuje souřadnicový systém projektu a online
  zdroje se ořezávají na koridor kolem trasy. Bez trasy dialog hlásí *Projekt zatím nemá souřadnicový systém –
  nejdřív importujte trasu*.
- Backend musí mít nainstalované doplňky (viz [kapitola 1](01-installation.md#nastavení-krok-za-krokem)).
- Online zdroje vyžadují připojení k internetu.

## Dialog importu

Klikněte na **Importovat…** na kartě **Projekt** (nebo stiskněte `Ctrl+I`). Okno **Import dat** vás provede
pěti kroky, které jsou uvedeny v jeho horní části: **1 Zdroj · 2 Kontrola · 3 Nastavení · 4 Import · 5
Výsledek**. Tlačítko **Zpět** vrací na předchozí krok, **Zrušit** okno zavře. Je-li hlavní tlačítko neaktivní,
důvod uvádí jeho nápověda a řádek nad tlačítky. Importovaná data patří do projektu: není-li žádný otevřený,
první krok nabízí **Nový projekt…**.

### Import vlastních souborů

1. Klikněte na **Importovat…**.
2. Klikněte na **Soubory…** a v dialogu **Zvolte soubory k importu** zvolte soubory. Několik souborů jednoho
   formátu, například mapové listy jednoho zaměření, tvoří jeden zdroj.
3. Volbu **Importovat jako** ponechte na **Rozpoznat ze souborů**. Druh, například **Terén (výšky)** nebo
   **Budovy**, zvolte sami, jen když je rozpoznání chybné.
4. Klikněte na **Další**. Backend soubory přečte a zobrazí zprávu **Kontrola**.
5. Přečtěte si zprávu a klikněte na **Další**.
6. Zkontrolujte **Nastavení**. Pokud soubory neuvádějí souřadnicový systém, zvolte jej v poli **Polohový
   souřadnicový systém**.
7. Klikněte na **Importovat**.
8. Přečtěte si **Výsledek** a klikněte na **Zavřít**.

![Krok 2 Kontrola pro soubor GeoTIFF bez souřadnicového systému: formát, počet souborů, druh, rozsah, počty a licence a červený řádek „Není uveden souřadnicový systém – zvolte ho na kroku Nastavení“](../img/06-import-inspect.png)

Zpráva **Kontrola** uvádí **Formát**, **Soubory**, **Druh**, **Uvedený souřadnicový systém**, **Rozsah**, **Počty**
a **Licence**, a poznámky modulu, který soubor čte.

Během importu můžete okno zavřít. Import pokračuje a jeho výsledek se objeví ve stavovém řádku.

### Formáty souborů

| Formát (jak jej dialog nazývá) | Druh | Přípony souborů |
|---|---|---|
| **Rastr GeoTIFF** | terén | `.tif`, `.tiff` |
| **Mračno bodů LAS** | terén, nebo mračno bodů | `.las`, `.laz` |
| **Textový soubor bodů** | mračno bodů | `.xyz`, `.txt`, `.pts`, `.asc`, `.csv` |
| **Fotogrammetrický model (OBJ)** | fotogrammetrický model | `.obj`, vedle něj jeho `.mtl` a obrázky |
| **Fotogrammetrický model (GLB)** | fotogrammetrický model | `.glb` |
| **Povrch LandXML** | terén | `.xml`, `.landxml` |
| **Georeferencovaný obraz** | snímky | `.tif`, `.tiff`, `.jpg`, `.jpeg`, `.png`, u obrazu bez vlastní polohy s připojeným souborem world file (`.tfw`, `.jgw`, `.pgw`, `.wld`, …) |
| **Mapový list ortofota ČÚZK** | snímky | `.zip` tak, jak se stáhne z ČÚZK |
| **Služba ortofota ČÚZK (.wmts)**, **Služba katastrální mapy ČÚZK (.wms)** | snímky | `.wmts`, `.wms` |
| **GeoPackage** | budovy, vegetace, voda | `.gpkg` |
| **GeoJSON** | budovy, vegetace, voda | `.geojson`, `.json` |
| **Shapefile** | budovy, vegetace, voda | `.shp` se svými doprovodnými soubory |
| **OSM XML** | budovy, vegetace, voda | `.osm` |
| Budovy CityJSON, CityGML a INSPIRE | budovy | `.json`, `.gml`, `.xml` |
| **Model IFC** | modely | `.ifc` |
| Výkres DXF | podkladová mapa, nebo terén ze zaměření | `.dxf` |

Soubory terénu i georeferencované obrazy mohou být také zabaleny v archivu `.zip`.

Když všechny názvy souborů začínají kódem mapového listu ČÚZK (například `KRAV82.laz`), dialog navrhne licenci
a uvedení autorství ČÚZK; před importem návrh zkontrolujte.

### Import z online zdroje

1. Klikněte na **Importovat…**.
2. Klikněte na **Online zdroj**. Objeví se seznam zdrojů.
3. Klikněte na požadovaný zdroj.
4. Klikněte na **Další** a počkejte na zprávu **Kontrola** (*Prohlíží se online zdroj…*). U zdroje, který se
   stahuje předem, zpráva uvede, kolik dat koridor potřebuje.
5. Klikněte na **Další**, zkontrolujte **Nastavení** — především **Poloviční šířka koridoru** a **Limit
   stahování** — a klikněte na **Importovat**.
6. Přečtěte si **Výsledek** a klikněte na **Zavřít**.

![Krok 1 Zdroj s online zdroji: Copernicus DEM GLO-30, budovy ČÚZK a katastrální mapa ČÚZK, každý s licencí, a pod nimi druh dat k importu (Druh)](../img/06-import-online.png)

| Online zdroj | Druh | Co to je | Licence | Výchozí poloviční šířka koridoru |
|---|---|---|---|---|
| **Copernicus DEM GLO-30** | terén | Volně dostupné celosvětové výšky v mřížce asi 30 m. Zahrnují koruny stromů a střechy budov, ne holý terén (jde o *digitální model povrchu*), proto je používejte jen tam, kde chybějí lepší data o terénu. | licence Copernicus WorldDEM-30 | 2000 m |
| **ČÚZK DMR 4G** | terén | Mřížka výšek holého terénu (digitální model reliéfu) s krokem 5 m, stahovaná po jednotlivých mapových listech. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK DMR 5G** | terén | Výškové body holého terénu (digitální model reliéfu) z celostátního leteckého laserového skenování, stahované po jednotlivých mapových listech. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (sheets)** (mapové listy) | snímky | Letecké snímky České republiky stahované po jednotlivých mapových listech pro práci bez připojení. Velký objem dat: nejprve zkontrolujte velikost. | CC BY 4.0 | 250 m |
| **ČÚZK ortofoto (WMTS)** | snímky | Letecké snímky České republiky, které se načítají po dlaždicích během prohlížení. Nic se nestahuje předem. | CC BY 4.0 | 250 m |
| **ČÚZK DMP 1G** | terén | Digitální model povrchu i s budovami a stromy. Dává výšky budov a korun; výpočty, které potřebují holý terén, jej vynechávají. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK buildings (RÚIAN, INSPIRE)** | budovy | Obrysy budov z národního registru. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **ČÚZK ZABAGED** | vegetace, voda | Lesy, křoviny, řady stromů, vodní plochy a toky ze základní báze geografických dat. Pouze Česká republika. | CC BY 4.0 | 250 m |
| **OpenStreetMap (Overpass)** | budovy, vegetace, voda | Stejné druhy objektů z OpenStreetMap, celosvětově. Veřejný server sdílejí všichni, proto jej používejte šetrně. | ODbL 1.0 | 250 m |

Dva zdroje katastru jsou popsány [níže](#katastrální-mapa-a-parcely).

**Limit stahování** zdrojů s mapovými listy je 500 MB pro DMR 4G, DMR 5G a DMP 1G a 200 MB pro mapové listy ortofota;
import, který potřebuje více, se odmítne dřív, než se cokoli stáhne. Stažená data se uchovávají
v mezipaměti ([kapitola 1](01-installation.md#kde-jsou-uložena-nastavení-a-data)), takže druhý import stejného
území je rychlý. Výšky DMR 4G a DMR 5G jsou ve výškovém systému baltském po vyrovnání, Bpv (EPSG:5705);
použijí se tak, jak jsou, nepřevádějí se.

### Nastavení

![Krok 3 Nastavení: Polohový souřadnicový systém EPSG:5514, Výškový systém, Pořadí souřadnic Automaticky, Délková jednotka 1 m, Ořez Žádný, Rozlišení zobrazení, Bez dat a Druh](../img/06-import-settings.png)

| Nastavení | Význam |
|---|---|
| **Polohový souřadnicový systém** | Povinné. Souřadnicový systém, ve kterém jsou data. Zadejte kód EPSG nebo slova z názvu (například *5514* nebo *krovak*) a vyberte systém v seznamu vedle pole. Data se při importu převedou do systému projektu. |
| **Výškový systém** | Pouze se zaznamená — výšky se netransformují. |
| **Pořadí souřadnic** | **Automaticky**, **Východ–sever** nebo **Sever–východ**. **Automaticky** použije obvyklé pořadí daného formátu (které to je, uvádí poznámka pod polem). |
| **Délková jednotka** | Počet metrů v jednotce souboru: 1 pro metry, 0,3048 pro stopy. |
| **Ořez** | Část dat, která se importuje. **Koridor**: pás kolem trasy s nastavením **Poloviční šířka koridoru** (nejvýše 5000 m) a u projektu s jedinou trasou i s volbou **Jen část trasy** a rozsahem staničení. **Ohraničující obdélník**: obdélník v souřadnicovém systému projektu (**Min. E**, **Min. N**, **Max. E**, **Max. N**). **Žádný**: vše, co soubor obsahuje; pro online zdroje se nenabízí. |
| **Limit stahování** | Online zdroje stahované předem: největší povolený objem stahování v MB. |
| **Třídy bodů** | Pouze LAS: třídy bodů, které se mají ponechat, s podílem každé třídy ve vzorku souboru. Ponechá se každá třída, kterou neodškrtnete. |
| **Rozlišení zobrazení** | Pouze rastry: velikost buňky, o kterou se zobrazení snaží. |
| **Bez dat** | Pouze rastry: buňky s touto hodnotou nemají výšku. |
| **Druh** | Terén, nebo snímky, pokud soubor může být obojí. Terén je výškový povrch; snímky jsou obraz na něm položený. |
| **Nový import zdroje** | Zvolte existující zdroj, chcete-li jej obnovit z nových souborů stejného formátu. Zdroj si zachová své označení i nastavení v projektu. **– žádný –** vytvoří nový zdroj. |
| **Uvedení autorství** | Komu se při zobrazení dat připisuje autorství. Objeví se ve stavovém řádku a v okně **Zdroje dat**. |
| **Licence** | Podmínky, za nichž jsou data poskytována. |
| **Název** | Název zdroje v projektu. |
| **Uložení dat** | Jen pro soubory: **Vložit do souboru projektu**, nebo **Připojit odkazem**, s velikostí a doporučenou volbou. U odkazu uvádí, kde soubor leží a kdo další jej uvidí, a nabídne zkopírovat soubor odjinud vedle projektu ([kapitola 38](38-working-in-a-team.md)). |

![Vyhledávání souřadnicového systému: v poli Polohový souřadnicový systém je zadán text krovak a pod ním seznam odpovídajících systémů S-JTSK](../img/06-import-crs-search.png)

### Výsledek

![Krok 5 Výsledek pro import „sample_terrain_5514“ s počty Přidáno 1, Změněno 0, Beze změny 0, Odebráno 0, platným souřadnicovým systémem EPSG:5514 a transformací Není potřeba](../img/06-import-result.png)

Výsledek ukazuje, kolik objektů bylo **Přidáno**, **Změněno**, **Beze změny** a **Odebráno** (poslední tři údaje
jsou důležité při novém importu zdroje), dále **Platný souřadnicový systém**, **Transformace** (použitá k
převodu do systému projektu), **Licence** a **Uvedení autorství**.

## Terén a snímky ve 3D pohledu

![3D pohled s terénem Copernicus GLO-30 a ortofotem ČÚZK kolem trati Kralupy nad Vltavou – Neratovice. Stavový řádek uvádí autorství dat na obrazovce.](../img/06-terrain-imagery.png)

Terén se skládá z dlaždic: blízko kamery podrobněji, v dálce hruběji. Snímky se pokládají na terén.
Po importu a po každém pohybu kamery se terén i snímky objevují postupně, dlaždice po dlaždici.

Pokrývá-li stejné území několik zdrojů terénu, použije se jeden z nich. Pořadí (*přednost*) je:

1. nejprve nejjemnější rozlišení;
2. při stejném rozlišení vlastní soubory před online zdrojem;
3. potom zdroj importovaný jako poslední.

Panel **Vrstvy** (Layers) uvádí zdroje každé skupiny v tomto pořadí.

## Panel Vrstvy a zdroje

- Kliknutím na oko zdroje jej skryjete nebo zobrazíte. Skrytý zdroj se nepoužije nikde: ani ve 3D pohledu, ani
  na kartě **Podélný profil**, ani v uvedení autorství. Místo něj se použijí zdroje pod ním. Skrytí zdroje je
  změnou projektu, kterou je třeba uložit.
- Klikněte na zdroj pravým tlačítkem myši a zvolte **Odebrat z projektu…**, nebo jej
  vyberte a stiskněte `Delete`, nebo klikněte na **Odebrat z projektu…** v panelu **Inspektor** (Inspector). Potvrďte
  tlačítkem **Odebrat** v okně **Odebrat zdroj**. Data z projektu zmizí; chcete-li je
  zpět, importujte je znovu nebo projektový soubor znovu otevřete bez uložení.

![Potvrzovací okno Odebrat zdroj s dotazem, zda odebrat z projektu „Synthetic orthophoto“, a s tlačítky Zrušit a Odebrat. Zdrojem je syntetický testovací obraz.](../img/06-remove-source.png)

## Laserové skeny a jiná mračna bodů

Sken stanice, koleje nebo tunelu může v projektu ležet vedle návrhu, aby se daly porovnat.

1. Klikněte na **Importovat…** a zvolte soubor: LAS, LAZ nebo textový soubor s jedním bodem na řádku (`x y z`,
   potom intenzita, nebo červená, zelená a modrá, nebo obojí).
2. V poli **Importovat jako** zvolte **Mračno bodů (sken)**. Bez této volby se ze souboru LAS stane terén.
3. Pokračujte jako u každého zdroje: zkontrolujte souřadnicový systém, zvolte ořez a třídy a data importujte.

V textovém souboru mohou sloupce oddělovat tabulátory, mezery, čárky nebo středníky. Desetinné čárky program přečte
tehdy, když sloupce oddělují středníky, nebo když má desetinnou čárku každé číslo na prvních řádcích. Soubor, který
oba zápisy míchá, by šlo přečíst dvěma způsoby, proto jej import odmítne a zpráva uvede číslo řádku: zapište jej s
desetinnými tečkami.

Všechny body uvnitř ořezu se zachovají. První import velkého skenu chvíli trvá, protože Builder připravuje
body k zobrazení: u 20 milionů bodů asi minutu. Připravená data zůstávají ve vašem počítači, ne v projektu. V
počítači kolegy se proto připraví znovu, až projekt poprvé otevře; postup ukazuje stavový řádek.

Kreslí-li se sken špatně, přestože je jeho soubor v pořádku, vyberte jej v okně **Odkazy**
([kapitola 38](38-working-in-a-team.md)) a klikněte na **Načíst znovu**: sken připojený odkazem se znovu přečte a připraví.
Stejně to funguje i u fotogrammetrického modelu.

**Ve 3D pohledu** se blízké body kreslí hustě a vzdálené řídce. Pod stromem panelu **Vrstvy** jsou volby:

- **Barva bodů** ukáže vlastní barvu bodů, jejich výšku, intenzitu nebo třídu;
- **Velikost bodů** body zvětší nebo zmenší;
- **Kreslené body** je nejvyšší počet bodů kreslených najednou. Je-li pohled pomalý, snižte ho.

Skupina **Mračna bodů** má ve stromu oko pro každý sken a pro každou třídu, například pro terén, kolejnice
nebo vegetaci.

**Porovnání skenu s návrhem.** Otevřete příčný řez koleje ([kapitola 22](22-sections-and-earthworks.md)). Přes
řez se vykreslí body ležící nejvýše 0,25 m před ním a za ním. Volbou **Sken** je vypnete a hned vedle zvolíte
jinou vzdálenost. Z polohy hlavy kolejnice ve skenu a v návrhu hned vidíte, o kolik se kolej posunula.

**Měření na skenu.** V nástroji pro měření ([kapitola 23](23-measure.md)) zaškrtněte **Skeny a modely**. Kliknutí
potom vezme bod skenu pod kurzorem s jeho vlastními souřadnicemi a výškou. Kde sken žádný bod nemá, funguje
kliknutí jako obvykle.

## Fotogrammetrické modely

Programy, které z fotografií skládají 3D model, zapisují ulici nebo stanici jako síť trojúhelníků potaženou obrázky.
Takový model může v projektu tvořit okolí návrhu.

1. Klikněte na **Import…** a zvolte soubor `.obj` nebo `.glb`. U souboru `.obj` nechte soubor `.mtl` i obrázky ve stejné
   složce.
2. Krok s nastavením importu uvádí, kde bude model stát. Program hledá jeho polohu v tomto pořadí:
   - soubor s posunem vedle modelu, se stejným názvem a příponou `.txt` nebo `.xyz`, v němž jsou souřadnice východ
     a sever a výška počátku modelu, nebo soubor `metadata.xml` z fotogrammetrického programu. Soubor
     `metadata.xml` v místním systému tohoto programu se nepoužije a import na to upozorní;
   - vlastní souřadnice modelu, pokud jsou mapové;
   - jinak se dialog zeptá na **Bod vložení** a **Otočení**.
3. Zkontrolujte souřadnicový systém. Leží-li model na boku, změňte **Osu vzhůru**. U modelu v milimetrech nastavte
   délkovou jednotku 0,001. Zobrazená poloha se mění s každým z těchto nastavení: před importem porovnejte její
   souřadnice a výšku se svým projektem. Uvádí-li soubor s posunem jiný souřadnicový systém, nelze import spustit a
   zpráva uvede, který systém zvolit.
4. Klikněte na **Importovat**. Model s 5 miliony trojúhelníků trvá napoprvé asi minutu. Tato příprava zůstává ve vašem
   počítači, ne v projektu; počítač kolegy ji provede, když projekt poprvé otevře.

![Smyšlená ulice s domy jako fotogrammetrický model, kterým prochází návrh koleje](../img/06-photogrammetric-mesh.png)

Blízko vás má model všechny trojúhelníky i obrázky, dál je hrubší. **Podrobnost modelů** pod stromem panelu
**Vrstvy** určuje, kolik se kreslí: je-li pohled pomalý, zvolte **Nízká**, s výkonnou grafickou kartou **Vysoká**.

- Skupina **Fotogrammetrické modely** má oko pro každý model.
- **Neprůhlednost modelu**: vyberte model ve stromu a posuňte posuvník, který se pod ním objeví. Uvidíte
  návrh uvnitř domů nebo pod povrchem.
- **Měření**: v nástroji pro měření zaškrtněte **Skeny a modely** a kliknutí vezme bod na povrchu modelu.

Model ukazuje fotografie tak, jak byly pořízeny, i se stíny toho dne, a slunce scény jej proto mění jen málo. Je to obraz
okolí: kubatury, terén ani kontroly jej nepoužívají.

## Katastrální mapa a parcely

Data katastru nemovitostí poskytují dva online zdroje, a to jen pro projekt v EPSG:5514 (S-JTSK / Krovak East North).
Projekt v jiném souřadnicovém systému je odmítnut dříve, než se k nim cokoli odešle, a zpráva uvede oba systémy.

| Online zdroj | Druh | Co to je | Licence |
|---|---|---|---|
| **ČÚZK cadastral map (WMS)** | snímky | Hranice parcel, parcelní čísla a budovy, kreslené přes snímky pod nimi. Načítají se při prohlížení, nic se nestahuje předem. | CC BY 4.0 |
| **ČÚZK cadastral parcels (INSPIRE)** | podkladová mapa | Hranice a číslo každé parcely jako čáry a texty pro podkladovou mapu, výkresové listy a kontroly. Stahuje se jednou pro koridor. | CC BY 4.0 |

- **Vrstvy mapy.** Krok **Nastavení** nabízí **Hranice parcel**, **Parcelní čísla** a **Budovy**. První dvě jsou
  zaškrtnuté; zaškrtněte vrstvy, které chcete kreslit.
- **Překryv.** Katastrální mapa kreslí čáry na průhledném pozadí, proto se klade přes ortofoto a nenahrazuje je.
  Ve výchozím stavu se kreslí na 80 %.
- **Průhlednost.** Vyberte zdroj snímků v panelu **Vrstvy** a pod **Neprůhlednost terénu** se objeví posuvník
  **Neprůhlednost snímků**. Posuňte jej mezi 0 a 100 %; snímky se složí znovu, jakmile se posuvník zastaví. Při 0 % se
  mapa nekreslí vůbec. Průhlednost se ukládá s projektem a `Ctrl+Z` změnu vrátí.
- **Měřítko.** Služba kreslí hranice parcel do 1:5000 a parcelní čísla do 1:2000. Při větší vzdálenosti od
  terénu se mapa nenačítá a stavový řádek uvede, od jakého měřítka se kreslí.
- **Parcely.** Parcely se stahují pro koridor po oknech nejvýše 1 km × 1 km, celkem nejvýše 20 000 parcel.
  Koridor s více parcelami je odmítnut a zpráva uvede jejich počet; koridor se nikdy nezkrátí. Hranice a čísla
  leží ve 3D pohledu na terénu.
- **Dotčené parcely.** Zaškrtněte **Parcely** v dialogu příkazu **Exportovat…** v nabídce **Výměry ▾** ([kapitola
  24](24-quantities-and-cost.md)) a dostanete tabulku všech parcel, do kterých zasahují zemní práce návrhu, s
  číslem parcely, katastrálním územím a plochou záboru, v CSV nebo XLSX. Zábor ohraničují paty a horní hrany
  svahů sestaveného koridoru. Týž seznam dávají kontroly skriptům a asistentům jako `parcels` v
  `checks.issues`.

## Inspektor u zdroje

Klikněte na zdroj v panelu **Vrstvy**.

![Panel Inspektor pro zdroj terénu „Synthetic cutting“: Název, Druh, Uvedení autorství, Licence, zaškrtávací políčko Model povrchu, Importováno, Podrobnosti a Odebrat z projektu. Zdrojem jsou syntetická testovací data z repozitáře.](../img/06-inspector-source.png)

| Řádek | Význam |
|---|---|
| **Název** | Název zdroje; můžete zadat nový. |
| **Druh** | Terén, nebo snímky, a formát. |
| **Stav** | Zobrazí se jen tehdy, když platí: *Skryto v pohledu*, nebo *Jeho soubory v tomto projektu nejsou* (zdroj se otevřel jako nedostupný: jeho data v projektovém souboru nebyla, nebo se při otevírání projektu nepodařilo soubor či online službu přečíst). |
| **Uvedení autorství**, **Licence** | U vlastních souborů je lze upravit. U online zdroje pocházejí od poskytovatele a poznámka uvádí *Určuje poskytovatel dat: …*. |
| **Výšky** | Pouze terén: zaškrtávací políčko **Model povrchu** (koruny stromů a střechy, ne holý terén; výpočet zemních prací takový zdroj nebere v úvahu). U vlastních souborů je lze upravit. |
| **Importováno** | Datum a čas importu (UTC). |
| **Uložení** | Vloženo, odkaz, nebo online, s velikostí a stavem připojeného souboru. **Odkazy…** otevře [okno Odkazy](38-working-in-a-team.md#okno-odkazy). |
| **Další vlastnosti** | Původ dat, uvedený a platný souřadnicový systém, transformace, ořez, rozlišení, počet objektů a další nastavení importu. |

Změna názvu, uvedení autorství, licence nebo označení modelu povrchu je změnou projektu, kterou je třeba uložit.

## Uvádění autorství a okno Zdroje dat

Kdykoli je na obrazovce terén nebo snímky, stavový řádek vpravo ukazuje uvedení autorství zdrojů, které
se na pohledu podílejí. Kliknutím na něj nebo klávesami `Ctrl+Shift+D` otevřete okno **Zdroje dat**. Uvádí každý
zdroj na obrazovce s jeho uvedením autorství, licencí a upozorněními. Uvádí také varování naposledy otevřeného
projektu (**Varování projektu**) a snímků (**Varování snímků**). Tlačítko **Odkazy…** otevře okno se všemi
zdroji projektu a jejich soubory ([kapitola 38](38-working-in-a-team.md)). Tlačítko **Zavřít** okno zavře.

![Okno Zdroje dat: Terén · Copernicus GLO-30 s uvedením autorství, licencí a upozorněním na odpovědnost a Snímky · ČÚZK orthophoto s © ČÚZK a CC BY 4.0](../img/06-data-sources.png)

## Hranice zdrojů

Klikněte na **Hranice zdrojů** v nabídce **Zobrazení ▾** nad 3D pohledem (nebo stiskněte `B`); každý zdroj terénu se
zabarví vlastní barvou a jeho okraje se vykreslí na snímky. Uvidíte tak, který zdroj kde určuje terén. Malý
barevný čtvereček před položkou terénu v okně **Zdroje dat** ukazuje jeho barvu. Dalším kliknutím na tlačítko je
vypnete.

## Karta Podélný profil

Karta **Podélný profil** vedle karty **Jízda** (Ride) ukazuje podélný profil vykreslované trasy: výšku
temene kolejnice, terén pod osou koleje a zářezy a násypy.

![Karta Podélný profil: vlevo názvy a hodnoty v místě kurzoru, vpravo řada směrových poměrů s pravými oblouky nad čárou, pod ní modrá kolejnice a čárkovaný terén s šedým zářezem a světle modrým násypem, šrafovaný úsek bez dat o terénu a svislý kurzor](../img/06-profile.png)

Ovládací prvky karty stojí vpravo v řádku karet:

| Ovládací prvek | Možnosti |
|---|---|
| šířka okna (nápověda **Šířka okna**) | **1 km**, **5 km** (výchozí), **Celá trať** |
| zvětšení výškového měřítka (nápověda **Převýšení měřítka výšek**) | **1×**, **5×**, **10×**, **Přizpůsobit** (výchozí). Tlačítko ukazuje zvětšení, které právě platí, například *≈ 70×*. |
| **Pásma ▾** | Řady grafu. Dokud si nevyberete, jsou nad profilem jen **Směrové poměry**; ostatní popisuje [kapitola 15](15-profile-and-plan-view.md#pásy). |

Okno je vystředěno na kurzor, který sleduje čelní vozidlo jízdy (bez jízdy stojí na začátku trasy).
Kliknutím do grafu přesunete jízdu do tohoto staničení.

Levý sloupec pojmenovává řady grafu a ukazuje jejich hodnoty v místě kurzoru, nebo pod ukazatelem myši, dokud je
nad grafem; staničení je pak označeno *ukazatel*. Čára nebo plocha před názvem je ta, kterou je hodnota nakreslena.
Hodnota, která neexistuje, je pomlčka.

| Řádek | Význam |
|---|---|
| **Směrové poměry** | *R* oblouku a jeho strana, *A* přechodnice, nebo **Přímá**. Pravé oblouky jsou nad čárou, levé pod ní. |
| **Kolejnice** | Výška temene kolejnice v m n. m. |
| **Terén** | Výška terénu pod osou koleje v m n. m. Nápověda řádku má i rozdíl terénu a kolejnice, kladný v zářezu, a zdroj terénu. |
| *s* | Sklon v ‰, ve směru staničení. |
| **Výkop**, **Násyp** | Plocha příčného řezu v zářezu a v násypu v m². |
| **Staničení** | Kilometrická poloha. |

Šrafovaný úsek nemá data o terénu, například nad vodou pod mostem.

Jak se zářez a násyp počítají: každých 10 m se vede příčný řez kolmo ke koleji. Pláň široká 6,0 m leží 0,8 m pod
temenem kolejnice; svahy od ní v zářezu stoupají k terénu, v násypu k němu klesají, ve sklonu 1 : 1,5 (svisle :
vodorovně). Zářez je plocha, kde terén leží nad tímto vzorovým řezem, násyp plocha, kde leží vzorový řez nad
terénem. Převýšení se nebere v úvahu.

Hlášení v grafu a pod ním:

| Hlášení | Význam |
|---|---|
| *Tuto trasu nepokrývá žádný terén – importujte terén, aby byl vidět* | Pod tratí není žádný zdroj terénu. |
| *Tuto trasu pokrývá jen model povrchu (…) – pro výkop a násyp importujte terén bez staveb a porostu* | Je k dispozici jen model povrchu (například Copernicus GLO-30); vykreslí se, ale zářezy a násypy vyžadují data holého terénu. |
| *Výškové řešení je v těchto datech idealizované* | Trasa je označena jako idealizovaná ([kapitola 3](03-projects-and-alignments.md#prohlížení-trasy)): její výšky jsou návrhovým přiblížením. |
| *Podélný řez terénem se nepodařilo vypočítat* | Klikněte na **Zkusit znovu**. |

---

Předchozí: [Přehrávání jízdy vlaku](05-kinematic-playback.md) · Další:
[Obálka koridoru a mapové listy ČÚZK](07-corridor-envelope.md)
