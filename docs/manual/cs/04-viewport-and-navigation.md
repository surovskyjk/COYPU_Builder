# 4. Okno, kamery a režimy zobrazení

[Obsah](index.md) · [English](../en/04-viewport-and-navigation.md)

Tato kapitola popisuje části okna, tři kamery, režimy zobrazení a okno **Settings** (nastavení).
Snímky obrazovky ukazují výchozí styl rozhraní **Engineering** (inženýrský).

## Části okna

![Hlavní okno: nahoře pás karet, vlevo panel Layers, uprostřed 3D pohled, vpravo panel Inspector, pod 3D pohledem karta Timeline a dole stavový řádek](../img/02-main-window.png)

| Část | Kde | Co dělá |
|---|---|---|
| Pás karet | nahoře | Příkazy na kartách **Home** (domů), **Construct** (návrh), **Review** (kontrola), **Junctions** (výhybky a křížení), **Model**, **Animate** (animace) a **Drawings** (výkresy). Každé tlačítko má popisek s plným názvem a klávesovou zkratkou. |
| **Layers** (vrstvy) | vlevo | Co projekt obsahuje, ve skupinách s ikonou oka pro viditelnost: koleje a silnice, výhybky a křížení, objekty, koridor, terén, snímky a další importovaná data a jména. Pod nimi posuvník **Terrain opacity** (neprůhlednost terénu). |
| 3D pohled | uprostřed | Trať, vlak a vše kolem nich. |
| **Inspector** (inspektor) | vpravo | Vlastnosti toho, co je vybráno v panelu **Layers** nebo v pohledu; když není vybráno nic, vlastnosti projektu. |
| **Timeline** / **Profile** / **History** (časová osa / podélný řez / historie) | pod 3D pohledem | Tři karty: ovládání přehrávání jízdy ([kapitola 5](05-kinematic-playback.md)), podélný řez trasou a terénem ([kapitola 6](06-terrain-and-imagery.md#karta-profile), jeho úpravy popisuje [kapitola 15](15-profile-and-plan-view.md)) a změny projektu ([kapitola 14](14-history-and-variants.md#karta-history)). |
| Stavový řádek | dole | Stav backendu, název projektu, jeho souřadnicový systém, trasy, hlášení a vpravo uvedení autorství terénu a snímků, které jsou na obrazovce. |

Nejmenší velikost okna je 1280 × 680 pixelů.

### Pás karet

Kliknutím na kartu zobrazíte její příkazy. Ve stylu Sandbox jsou karty jedním tlačítkem s nabídkou, které ukazuje
název aktuální karty.

| Karta | K čemu slouží | Popsáno v kapitole |
|---|---|---|
| **Home** | Soubory, import dat, obálka, kamery a nastavení (viz další tabulku) | tato kapitola a kapitoly 3, 6 a 7 |
| **Construct** | Návrhy, varianty, mosty a jiné objekty, koridor a příčný řez | [12](12-editing-an-alignment.md), [13](13-starting-a-design.md), [14](14-history-and-variants.md), [19](19-structures.md), [22](22-sections-and-earthworks.md) |
| **Review** | Kontroly, připomínky k revizi, výměry a měření | [17](17-checks.md), [27](27-review-topics.md), [24](24-quantities-and-cost.md), [23](23-measure.md) |
| **Junctions** | Umístění výhybek a jiných spojení a kontrola sítě | [21](21-junctions.md) |
| **Model** | Knihovna, umísťování objektů, jména, kabely, systémy podle pravidla a IFC | [18](18-library-and-placement.md), [37](37-cables.md), [20](20-systems.md), [26](26-ifc.md) |
| **Animate** | Výpočet jízd, obrázky a video | [5](05-kinematic-playback.md), [28](28-presentation-and-output.md) |
| **Drawings** | Listy a model jako DXF | [25](25-drawings.md), [9](09-file-formats.md#model-jako-dxf) |

Karta **Home**:

| Skupina | Tlačítko | Klávesová zkratka | Popsáno v |
|---|---|---|---|
| **File** | **New** (nový), **Open…** (otevřít), **Save** (uložit), **Save As…** (uložit jako), **Open run…** (otevřít jízdu), **Recent** (naposledy otevřené) | **Ctrl+N**, **Ctrl+O**, **Ctrl+S**, **Ctrl+Shift+S** | [Kapitola 3](03-projects-and-alignments.md#ukládání-a-otevírání-projektů) |
| **File** | **Import pack…** (importovat balíček) | — | [Kapitola 33](33-catalogue-packs.md#import-balíčku) |
| **File** | **Pack project…** (zabalit projekt) | — | [Kapitola 38](38-working-in-a-team.md#zabalení-projektu) |
| **Import** | **Import…** | **Ctrl+I** | [Kapitola 6](06-terrain-and-imagery.md) |
| **Import** | **References** (odkazy) | — | [Kapitola 38](38-working-in-a-team.md#okno-references) |
| **Corridor** | **Export envelope…** (exportovat obálku) | **Ctrl+E** | [Kapitola 7](07-corridor-envelope.md) |
| **View** | **Orbit** (oběžná kamera), **Wayside** (u trati), **Cab** (stanoviště strojvedoucího) | **1**, **2**, **3** | [Kamery](#tři-kamery) |
| **View** | tlačítko režimu (**Realistic ▾**) | **V** přepíná režimy dokola | [Režimy zobrazení](#režimy-zobrazení) |
| **View** | **Source boundaries** (hranice zdrojů) | **B** | [Kapitola 6](06-terrain-and-imagery.md#hranice-zdrojů) |
| **Application** | **Settings…** (nastavení) | **Ctrl+,** | [Nastavení](#nastavení) |

Když je okno na celou skupinu **File** příliš úzké, například při šířce 1280 pixelů, přesunou se její poslední
příkazy do její nabídky **More ▾** (další): nejdřív **Import pack…**, pak **Pack project…**, **Open run…**,
**References** a **Save As…**. Když se okno rozšíří, vrátí se. **Import pack…** je také na kartě **Model** ve skupině **Library**. Karta **Model**
obsahuje knihovnu, přichycení a IFC, karta **Equip** vedle ní kabely a systémy podle pravidel.

Klávesové zkratky nefungují, když píšete do textového pole, když je otevřen dialog nebo nabídka nebo když se
projekt otevírá či ukládá.

### Stavový řádek

Zleva doprava:

- **Backend: ready** (backend: připraven; zeleně), když je backend připojen. Další stavy jsou *spawning*
  (spouští se), *connecting* (připojuje se), *handshaking* (navazuje spojení) a *reconnecting* (znovu se
  připojuje; oranžově) a *disconnected* (odpojen) nebo *failed* (selhal; červeně); viz
  [Řešení problémů](10-troubleshooting.md). Když na údaj najedete ukazatelem myši, zobrazí se verze backendu
  a číslo protokolu.
- **Project:** (projekt) název projektu; popisek ukazuje cestu k souboru nebo *Not saved yet* (zatím
  neuloženo).
- **CRS:** souřadnicový systém projektu, například *EPSG:5514*.
- **Alignment:** (trasa) název a délka trasy (je-li tras více: **Alignments:** jejich počet a celková délka;
  není-li žádná: **Alignments: none**).
- Když se připojený soubor změnil nebo se nenašel: například *1 reference changed* (1 odkaz se změnil). Kliknutím
  zjistíte který ([kapitola 38](38-working-in-a-team.md#co-znamenají-stavy)).
- Pole pro hlášení: *Saved …* (uloženo …), výsledky importu a chybová hlášení.
- Vpravo, jakmile se zobrazuje terén nebo snímky: uvedení autorství dat na obrazovce, případně
  *N data sources* (N zdrojů dat), když zdroje nemají text s uvedením autorství. Kliknutím na něj nebo
  klávesami **Ctrl+Shift+D** otevřete okno **Data sources** (zdroje dat;
  [kapitola 6](06-terrain-and-imagery.md#uvádění-autorství-a-okno-data-sources)).

### Panel Layers

- Kliknutím na oko vedle **Track**, **Terrain** nebo **Imagery** skryjete nebo zobrazíte celou skupinu. Jde
  jen o nastavení pohledu; projekt se tím nemění.
- Kliknutím na řádek trasy nebo zdroje jej vyberete; **Inspector** pak ukáže jeho vlastnosti.
- Kliknutím na nadpis skupiny výběr zrušíte; **Inspector** pak ukáže projekt.
- Tažením posuvníku **Terrain opacity** (0 až 100 %, po krocích 5 %) uděláte terén průhledným.

Řádky zdrojů, jejich oka a místní nabídku (pravé tlačítko myši) popisuje
[kapitola 6](06-terrain-and-imagery.md#panel-layers-a-zdroje).

### Panel Inspector

Když není vybráno nic, ukazuje **Project** (projekt): **Name** (název), **File** (soubor), **CRS**,
**Base point** (základní bod) a **Contents** (obsah — počty tras, jízd a zdrojů). Zobrazení trasy popisuje
[kapitola 3](03-projects-and-alignments.md#prohlížení-trasy), zobrazení zdroje
[kapitola 6](06-terrain-and-imagery.md#inspektor-u-zdroje). **Details ▸** (podrobnosti) otevře další řádky,
například interní identifikátory; **Details ▾** je opět zavře.

## Tři kamery

Kameru zvolíte tlačítky ve skupině **View** nebo klávesami **1**, **2** a **3**. Všechny tři sledují vlak
jízdy; bez jízdy má smysl jen **Orbit**.

### Orbit (1)

Volná kamera. Otáčí se kolem bodu, který s mírným zpožděním sleduje čelní vozidlo vlaku.

| Činnost | Myš |
|---|---|
| Otáčení kolem bodu | tažení levým tlačítkem |
| Přiblížení a oddálení | kolečko myši; každý krok mění vzdálenost o stejný podíl, takže přibližování funguje stejně dobře na 5 m jako na 5 km |
| Posun pohledu do strany | tažení prostředním tlačítkem; posun zůstává zachován, i když bod dál sleduje vlak |

Kamera se drží ve vzdálenosti zhruba 1 m až 20 km od bodu a nikdy neklesne pod vodorovnou rovinu, která
jím prochází.

### Wayside (2)

Pozorovatel, který stojí vedle koleje a dívá se, jak vlak projíždí: 8 m stranou od koleje a 2,5 m nad
temenem kolejnice. Jakmile vlak pozorovatele mine, přesune se pozorovatel na nové místo o 300 m dále podél
trati.

![Kamera Wayside: kolej viděná ze strany, v dálce se blíží vlak](../img/04-wayside.png)

### Cab (3)

Pohled strojvedoucího z čelního vozidla: 1,6 m nad jeho podlahou, blízko jeho předního konce. Pohled se
naklání spolu s vozidlem, takže v obloucích vidíte převýšení.

![Kamera Cab: kolej před vlakem viděná z čelního vozidla](../img/04-cab.png)

## Kruhová nabídka pravého tlačítka

Klikněte **pravým** tlačítkem kamkoli do 3D pohledu nebo do půdorysu. Kolem ukazatele se otevře kruh ikon s tím,
co lze v daném místě udělat. Střed kruhu říká, na co jste klikli, například *Track 1, km 12.345*, a daný prvek se
vybere. Název ikony se ukáže, když na ni najedete.

![Kruhová nabídka na koleji: uprostřed název koleje a staničení, kolem osm kulatých tlačítek a u tlačítka pod ukazatelem název Cross-section here](../img/04-radial-menu.png)

| Klikli jste na | Kruh nabízí |
|---|---|
| kolej nebo její koridor | **Edit alignment** (upravit trasu), u importované koleje **Make an editable design…** (vytvořit upravitelný návrh), **Add ▸** (přidat), **Cross-section here** (příčný řez zde), **Profile here** (podélný profil zde), **Line speed…** (traťová rychlost) |
| umístěný objekt | **Edit its values** (upravit hodnoty), **Move** (přesunout), **Duplicate** (zdvojit), **Array…** (řada), **Delete** (smazat) |
| stavbu nebo výhybku | **Edit**, **Delete**, **Cross-section here**, **Profile here** |
| budovu, strom nebo vodu ze zdroje | **Hide this object** (skrýt objekt), **Override height…** (změnit výšku) |
| terén | **Add ▸**, **Measure from here** (měřit odsud), **View from here** (pohled odsud) |
| cokoli | **View ▸** (zobrazení), **New review topic here…** (nové téma kontroly), **Snapshot** (snímek) |

- **Add ▸** otevře druhý kruh: návěstidlo, stožár, tabuli, nástupiště nebo stavbu ve staničení, na které jste
  klikli, nebo strom na terénu. **From the library…** nabídne vše ostatní. Objekt se přidá jedním kliknutím a
  **Ctrl+Z** ho zase odebere. Návěstidlo, stožár i tabule stojí vpravo od koleje; kliknutím dál než 2 m od osy
  zvolíte místo sami.
- **Move** objekt zvedne: sleduje ukazatel, dokud nekliknete. **Esc** ho nechá na původním místě.
- **View ▸** přiblíží dané místo, ukáže jeho vlastnosti, zkopíruje jeho souřadnice, skryje jeho vrstvu nebo ukáže
  jen tuto vrstvu. Potom je na stejném místě **Show the other layers again** (znovu ukázat ostatní vrstvy).
- **Snapshot** hned zapíše obrázek pohledu, žádné okno se nevyplňuje. Uloží se do složky výsledků panelu
  **Output**, nebo do vašich obrázků, dokud žádnou složku nezvolíte. Stavový řádek ukáže jeho cestu.
- Ztlumenou ikonu v daném místě použít nelze. Její název říká proč.

Kliknutí na střed vás vrátí z druhého kruhu. Kruh zavře kliknutí mimo něj, druhé kliknutí pravým tlačítkem nebo
**Esc**. Pravé tlačítko můžete také podržet, táhnout směrem k ikoně a pustit. **Tažení** pravým tlačítkem nic
neotevře, a když kreslíte, umisťujete nebo měříte, patří pravé tlačítko danému nástroji. Klávesy jsou
v [kapitole 11](11-keyboard.md#kruhová-nabídka).

## Režimy zobrazení

Tlačítko režimu ve skupině **View** ukazuje aktuální režim (**Realistic ▾**). Kliknutím na něj otevřete
nabídku, klávesou **V** přepnete na další režim. Režim mění jen 3D pohled; panely zůstávají stejné.

![Nabídka režimů zobrazení otevřená pod tlačítkem režimu: režimy Realistic, Wireframe, X-ray, Diagnostics a Checks, pod nimi Curvature, Cant a Gradient, pak Ramp a Limits a nakonec vzhled](../img/04-view-mode-menu.png)

| Režim | Co vidíte |
|---|---|
| **Realistic** (realistický) | Běžný obraz. |
| **Wireframe** (drátový model) | Místo vyplněných ploch hrany všech ploch. |
| **X-ray** (rentgen) | Terén se v kruhu kolem bodu, na který se kamera dívá, stane průhledným, takže je vidět kolej i tam, kde vede v zářezu nebo v tunelu. Kruh roste se vzdáleností kamery (60 % této vzdálenosti, v rozmezí 40 m až 1500 m). |
| **Diagnostics** (diagnostika) | Kolej je obarvena podle křivosti, převýšení nebo sklonu a vykreslena nad vším ostatním; terén zešedne. V levém dolním rohu 3D pohledu se objeví legenda. |
| **Checks** (kontroly) | Scéna ztmavne a ukazuje jen značku u každého nálezu kontrol ([kapitola 17](17-checks.md#kontroly-v-pohledu-a-v-pásech)). |

Druhá část nabídky volí, co **Diagnostics** ukazuje: **Curvature** (křivost), **Cant** (převýšení) nebo
**Gradient** (sklon). Třetí část volí způsob obarvení. Poslední část, **Look** (vzhled),
popisuje [kapitola 28](28-presentation-and-output.md#prezentační-vzhled). Způsoby obarvení režimu **Diagnostics**:

- **Ramp** (plynulá stupnice) — spojitá barevná stupnice přes vlastní rozsah hodnot trati. Křivost: červená
  pro levý oblouk, modrá pro pravý oblouk, bílá pro přímou kolej; legenda uvádí i nejostřejší oblouk
  (*tightest curve R = … m*, tj. nejostřejší oblouk R = … m). Převýšení: od světlé (bez převýšení) po tmavou
  (největší převýšení trati). Sklon: zelená pro klesání, hnědá pro stoupání.
- **Limits** (meze) — tři pásma vůči mezím nastaveným v okně **Settings**: šedá *within 80 %* (do 80 %),
  jantarová *80–100 %*, červená *over the limit* (nad mezí). U křivosti je mezí nejmenší poloměr: kolej je
  červená tam, kde je poloměr menší.

![Diagnostics s volbami Curvature a Ramp: kolej v obloucích obarvená červeně a modře a legenda se stupnicí od −0.0033 do +0.0028 1/m](../img/04-diagnostics-curvature.png)

![Diagnostics s volbami Gradient a Limits: legenda ukazuje tři pásma a mez 12,5 ‰](../img/04-diagnostics-limits.png)

Pokud trať zvolenou veličinu vůbec nemá (například nemá žádné převýšení), legenda uvede *This line has no
cant.* (tato trať nemá převýšení). Hodnoty pocházejí z dat trasy; klient je jen obarvuje.

Režim, veličina i způsob obarvení se pamatují pro příští spuštění.

## Rastr země a pozadí

Kde pod místem, na které se díváte, neleží terén, kreslí technický vzhled vodorovný rastr: čáru každých 10 m
a výraznější každých 100 m, v celých hodnotách mapových souřadnic projektu. Se vzdáleností slábne a čáry, které
by splynuly, vynechá.

![Kolej bez terénu na rastru země s kilometrickými popisky nad ní](../img/04-ground-grid.png)

- Rastr leží ve výšce projektu, nebo o násobek 5 m nad ní či pod ní, těsně pod tím, na co kamera míří. Je to
  pomůcka pro oko, ne plocha: vše ostatní se kreslí před ním a nic se na něm nedá měřit.
- **Show ground grid** (zobrazit rastr země), poslední položka nabídky režimů pohledu, ho vypíná a zapíná. Volba
  se pamatuje.
- Snímek nebo video rastr obsahuje, jen když je zapnutý. Prezentační vzhled, VR ani exporty ho neobsahují nikdy.

Pozadí je klidný barevný přechod, ve stylu rozhraní **Engineering** světlejší než ve stylu **Sandbox**.

## Jména ve 3D pohledu

3D pohled pojmenovává to, co je kolem vás, na malých štítcích, které stojí na svých místech: koleje s kilometráží,
stavby, výhybky, nástupiště a přejezdy a pojmenované vody a budovy z vašich zdrojů. Můžete přidat i vlastní jména.

![3D pohled se štítky nad kolejí: stanice, vesnice, most, přejezd, potok a kilometry](../img/04-place-labels.png)

- Štítky se nikdy nepřekrývají. Zůstává ten důležitější a bližší, další se objeví, když se přiblížíte. Štítek zmizí,
  když jeho místo zakryje terén.
- V panelu **Layers** skryje oko u **Labels** (štítky) všechny, oko u řádku pod ním jeden druh, například
  **Kilometres** (kilometry).
- Kliknutím na štítek vyberete to, co pojmenovává. Dvojklikem k němu přesunete pohled.

Vlastní jméno přidáte na kartě **Model**: klikněte na **Label** (štítek) a potom na místo. Napište jméno,
zvolte, co to je, a stiskněte **Enter**; **Esc** nástroj ukončí. Na koleji se štítek připojí k návrhu v daném staničení
a sleduje jeho úpravy. Se stisknutou klávesou **Alt** zůstane na terénu.

Vybraný štítek změníte v panelu **Inspector**: text a druhý řádek, kategorii, **Seen from** (z jaké dálky je vidět),
výšku nad místem a barvu. **Delete label** (smazat štítek) ho odstraní. Každou změnu lze vrátit zpět.
Štítek, jehož návrh byl smazán, v pohledu není: panel Layers ho uvádí pod **Labels** (štítky) s výstražnou značkou.

## Nastavení

Klikněte na **Settings…** ve skupině **Application** (nebo stiskněte **Ctrl+,**). Změny se uplatní
okamžitě, kromě jazyka; tlačítko **Close** (zavřít) okno zavře.

![Okno Settings: styl rozhraní, průsvitnost panelů, volby vykreslování a cesty k programům Blender a FFmpeg; níže následuje slunce a meze pro Diagnostics](../img/04-settings.png)

| Nastavení | Možnosti | Výchozí hodnota |
|---|---|---|
| **Language** (jazyk) | **As the system** (podle systému), **English**, **Čeština**. Změna se projeví, až COYPU Builder zavřete a znovu spustíte; okno to připomene. Texty, které posílá backend, například chybová hlášení a názvy kroků v historii, zůstávají anglické. | **As the system** |
| **Interface style** (styl rozhraní) | **Engineering**: světlý motiv s pásem karet a ukotvenými panely kolem 3D pohledu. **Sandbox**: 3D pohled vyplní celé okno a panely se nad ním vznášejí jako průsvitné karty. | **Engineering** |
| **Panel translucency** (průsvitnost panelů) | Neprůhlednost 40 % až 100 %; platí pro plovoucí panely stylu **Sandbox**. | 72 % pro **Sandbox** |
| **Anti-aliasing** (vyhlazování hran) | **Off** (vypnuto), **MSAA 2×**, **MSAA 4×**, **MSAA 8×**. Vyhlazuje zubaté hrany ve 3D pohledu; vyšší stupně spotřebují více grafické paměti. | **MSAA 4×** |
| **Temporal anti-aliasing** (časové vyhlazování hran) | zapnuto nebo vypnuto. Dále vyhlazuje mihotající se hrany; pohyb může rozmazat. | vypnuto |
| **Date for rules** (datum pro pravidla) | datum, například `2027-01-01`, nebo prázdné pro dnešek: den, ke kterému kontroly čtou meze balíčků ([kapitola 17](17-checks.md)) | prázdné |
| **Diagnostics limits** (meze diagnostiky) | **Max cant (mm)** (největší převýšení), **Min radius (m)** (nejmenší poloměr) a **Max gradient (‰)** (největší sklon) pro každý druh dopravy: **Heavy rail** (železnice), **Tram** (tramvaj), **Trolleybus** (trolejbus), **Service road** (obslužná komunikace). 0 znamená bez omezení. Hodnota se uloží, když stisknete **Enter** nebo pole opustíte. | viz níže |

Výchozí meze jsou zástupné hodnoty, nikoli hodnoty převzaté z normy; nastavte si vlastní:

| Druh dopravy | Max cant (mm) | Min radius (m) | Max gradient (‰) |
|---|---|---|---|
| **Heavy rail** | 160 | 150 | 40 |
| **Tram** | 150 | 20 | 80 |
| **Trolleybus** | 0 | 15 | 80 |
| **Service road** | 0 | 15 | 120 |

Tyto meze jen obarvují pohled. Meze, podle kterých se návrh kontroluje, pocházejí z balíčku pravidel
([kapitola 17](17-checks.md)).

V okně se nastavuje také čas pro **Sun** (slunce; [kapitola 28](28-presentation-and-output.md#slunce)), programy
**Blender** a **FFmpeg** ([kapitola 29](29-offline-rendering.md)) a **OpenStreetMap server**, kterého se ptají online
importy.

Řádek druhu dopravy vykreslované trasy je vytištěn tučně a označen *(in use)* (používá se). Druh dopravy
trasy ukazuje **Inspector** ([kapitola 3](03-projects-and-alignments.md#prohlížení-trasy)).

Všechna nastavení kromě volby kamery se ukládají do souboru nastavení klienta (viz
[kapitola 1](01-installation.md#kde-jsou-uložena-nastavení-a-data)), ne do projektu. **Date for rules** a čas
slunce patří projektu: ukládají se do něj a lze je vrátit zpět.

### Styl Sandbox

Ve stylu **Sandbox** se pás karet změní v jednu plovoucí lištu nahoře s ikonami a krátkými popisky
(**Import**, **Envelope** — obálka, **Sources** — zdroje, **Settings** — nastavení, …); příkazy skupiny
**File** ukazují jen ikony, jejich názvy jsou v popiscích. Panely se vznášejí nad 3D pohledem.
**References** (odkazy) tam tlačítko nemají: otevřete je z okna **Data sources** nebo z nabídky zdroje v panelu
Layers. **Pack project…** je v jejich okně.

![Styl Sandbox: nahoře plovoucí lišta příkazů, nad 3D pohledem s terénem a leteckými snímky průsvitné karty Layers a Inspector, dole časová osa jako plovoucí lišta. Uvedení autorství na pravém konci stavového řádku.](../img/04-sandbox.png)

---

Předchozí: [Projekty, trasy a základní bod projektu](03-projects-and-alignments.md) · Další:
[Přehrávání jízdy vlaku](05-kinematic-playback.md)
