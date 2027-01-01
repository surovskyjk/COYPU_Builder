# 4. Okno, kamery a režimy zobrazení

[Obsah](index.md) · [English](../en/04-viewport-and-navigation.md)

Tato kapitola popisuje části okna, čtyři kamery, režimy zobrazení a okno **Nastavení**.
Snímky obrazovky ukazují světlý motiv s panely vedle 3D pohledu, se kterým COYPU Builder začíná.

## Části okna

![Hlavní okno: nahoře pás karet, vlevo panel Vrstvy, uprostřed 3D pohled, vpravo panel Inspektor, pod 3D pohledem karta Jízda a dole stavový řádek](../img/02-main-window.png)

| Část | Kde | Co dělá |
|---|---|---|
| Pás karet | nahoře | Příkazy na kartách **Projekt** (Project), **Osa a výhybky** (Track and junctions), **Model**, **Kontrola** (Review), **Jízda** (Run) a **Výkresy** (Drawings). Nad nimi je název projektu, **Zpět** a **Znovu**. Každé tlačítko má nápovědu s plným názvem a klávesovou zkratkou. |
| **Vrstvy** (Layers) | vlevo | Co projekt obsahuje, ve skupinách s ikonou oka pro viditelnost: koleje a komunikace, výhybky, stavby, zařízení, koridor, terén, snímky, další importovaná data a popisky. Pod nimi je posuvník **Neprůhlednost terénu**. |
| 3D pohled | uprostřed | Trať, vlak a vše kolem nich. |
| **Inspektor** (Inspector) | vpravo | Vlastnosti toho, co je vybráno v panelu **Vrstvy** nebo v pohledu; když není vybráno nic, vlastnosti projektu. |
| **Jízda** (Ride) / **Podélný profil** (Profile) / **Historie** (History) | pod 3D pohledem | Karty; ty, které se nevejdou, jsou v nabídce **Další ▾**. První tři: jízda a její přehrávání ([kapitola 5](05-kinematic-playback.md)), podélný profil trasy a terénu ([kapitola 6](06-terrain-and-imagery.md#karta-podélný-profil); jeho úpravy popisuje [kapitola 15](15-profile-and-plan-view.md)) a změny projektu ([kapitola 14](14-history-and-variants.md#karta-historie)). |
| Stavový řádek | dole | Zda je projekt uložen, jeho souřadnicový systém, varianta, vlak, hlášení a vpravo uvedení autorství terénu a snímků, které jsou na obrazovce, a počet otevřených nálezů. |

Nejmenší velikost okna je 1280 × 680 pixelů.

### Pás karet

Kliknutím na kartu zobrazíte její příkazy. Šipka **▾** v názvu otevře nabídku a šipka vedle tlačítka obsahuje příkazy, které
k němu patří. S panely přes 3D pohled jsou karty jedním tlačítkem s nabídkou, které ukazuje název aktuální karty.

| Karta | K čemu slouží | Popsáno v kapitole |
|---|---|---|
| **Projekt** | Soubory, import a export, varianty a nastavení (viz další tabulku) | tato kapitola a kapitoly 3, 6, 7 a 14 |
| **Osa a výhybky** | Návrhy, výhybky a jiná spojení, koridor a příčný řez | [12](12-editing-an-alignment.md), [13](13-starting-a-design.md), [21](21-junctions.md), [22](22-sections-and-earthworks.md) |
| **Model** | Knihovna, umísťování objektů, popisky, stavební objekty, systémy podle pravidla, kabely, odvodnění a IFC | [18](18-library-and-placement.md), [19](19-structures.md), [20](20-systems.md), [37](37-cables.md), [42](42-drainage.md), [26](26-ifc.md) |
| **Kontrola** | Kontroly, připomínky k revizi, výměry a měření | [17](17-checks.md), [27](27-review-topics.md), [24](24-quantities-and-cost.md), [23](23-measure.md) |
| **Jízda** | Výpočet jízd, nátěr vlaku, obrázky a video | [5](05-kinematic-playback.md), [28](28-presentation-and-output.md) |
| **Výkresy** | Listy a model jako DXF | [25](25-drawings.md), [9](09-file-formats.md#model-jako-dxf) |

**Vstoupit do VR…** ([kapitola 30](30-vr-review.md)) je na pravém konci každé karty. Kamery a nabídka **Zobrazení ▾** jsou nad
3D pohledem, ať je otevřená kterákoli karta.

Karta **Projekt**:

| Tlačítko | Vedle něj nebo v jeho nabídce | Klávesová zkratka | Popsáno v |
|---|---|---|---|
| **Nový** | — | `Ctrl+N` | [Kapitola 3](03-projects-and-alignments.md#ukládání-a-otevírání-projektů) |
| **Otevřít…** | **Nedávné**, **Otevřít jízdu…** | `Ctrl+O` | [Kapitola 3](03-projects-and-alignments.md#ukládání-a-otevírání-projektů) |
| **Uložit** | **Uložit jako…**, **Zabalit…** | `Ctrl+S`, `Ctrl+Shift+S` | [Kapitola 3](03-projects-and-alignments.md#ukládání-a-otevírání-projektů), [kapitola 38](38-working-in-a-team.md#zabalení-projektu) |
| **Importovat…** | **Importovat balíček…**, **Importovat trasy IFC…** | `Ctrl+I` | [Kapitola 6](06-terrain-and-imagery.md), [kapitola 33](33-catalogue-packs.md#import-balíčku), [kapitola 26](26-ifc.md) |
| **Odkazy** | — | — | [Kapitola 38](38-working-in-a-team.md#okno-odkazy) |
| **Export ▾** | obálka (`Ctrl+E`), IFC, glTF, DXF, vytyčovací tabulka, listy, výměry a připomínky | — | [Kapitola 7](07-corridor-envelope.md) a kapitola každého z nich |
| **Varianty ▾** | varianty projektu, **Varianty…**, **Etapy…** | — | [Kapitola 14](14-history-and-variants.md#varianty) |
| **Nastavení…** | — | `Ctrl+,` | [Nastavení](#nastavení) |
| **Nápověda ▾** | **Najít příkaz…** (`Ctrl+K`), průvodce, příručka, **Připojit brýle…** | — | [Kapitola 41](41-walkthrough.md) |

Když je okno na některou kartu příliš úzké, přesunou se poslední příkazy její řady do nabídky **Další ▾**. Když se okno rozšíří,
vrátí se.

**Vybrat** na kartě **Model** je zapnuté, dokud není zapnutý žádný nástroj. Kliknutím na něj nástroj ukončíte, stejně jako klávesou
`Esc`.

Klávesové zkratky nefungují, když píšete do textového pole, když je otevřen dialog nebo nabídka nebo když se
projekt otevírá či ukládá.

### Pole příkazů

Pole **Příkaz, objekt nebo km** na pravém konci záhlaví hledá podle názvu. Klikněte na něj, nebo stiskněte `Ctrl+K`, i když právě
píšete do jiného pole, a napište část názvu, s diakritikou i bez ní. S panely přes 3D pohled záhlaví chybí a pole otevře `Ctrl+K`
nebo **Najít příkaz…** v nabídce **Nápověda**.

| Co najde | Co udělá `Enter` nebo kliknutí |
|---|---|
| Staničení, například *km 6,363* nebo *6,363* | Ukáže místo na vybrané koleji, jinak na té, kterou ukazuje pohled |
| Příkazy | Totéž co tlačítko příkazu. Vpravo je karta a nabídka, kde příkaz najdete. |
| Objekty | Vybere objekt jako v panelu **Vrstvy** a ukáže, kde je. Importovaná data jen vybere. |
| Zastavení přehrávané jízdy | Ukáže místo. Vlak ani čas se neposunou. |

Šipkami nahoru a dolů zvolíte jiný výsledek. `Esc` smaže text a druhé `Esc` pole zavře. Příkaz, který teď nelze použít, je šedý
a řádek pod seznamem říká proč.

### Stavový řádek

Zleva doprava ukazuje:

- **Uloženo** (zeleně), **Neuloženo** (šedě), když má projekt změny, které nejsou v jeho souboru, nebo **Připraveno**
  (zeleně) bez projektu nebo s projektem, který ještě nebyl uložen. Dokud backend není připojen, je tu **Výpočetní část:**
  a stav *spouští se*, *připojuje se* nebo *obnovuje spojení* (oranžově), *odpojena* nebo *selhala* (červeně); viz [Řešení
  problémů](10-troubleshooting.md). Když na údaj najedete ukazatelem myši, zobrazí se verze backendu a číslo
  protokolu.
- Souřadnicový systém projektu, například *EPSG:5514*.
- **Varianta:** a varianta, ve které pracujete. Kliknutím otevřete dialog **Varianty**.
- **Vlak:** a jízda, která se přehrává. Kliknutím zvolíte jinou.
- Když se připojený soubor změnil nebo ho nelze najít, oznámení o tom. Kliknutím zjistíte, který to je
  ([kapitola 38](38-working-in-a-team.md#co-znamenají-stavy)).
- Hlášení: *Uloženo: …*, výsledky importu a chybová hlášení.
- Vpravo, jakmile se zobrazuje terén nebo snímky, uvedení autorství dat na obrazovce, případně *N zdrojů dat*,
  když zdroje nemají text s uvedením autorství. Kliknutím na něj nebo klávesami `Ctrl+Shift+D` otevřete okno
  **Zdroje dat** ([kapitola 6](06-terrain-and-imagery.md#uvádění-autorství-a-okno-zdroje-dat)).
- Na pravém konci, když proběhly kontroly: počet otevřených nálezů, například *4 nálezy*, a slovo *neaktuální*, když se projekt
  od té doby změnil. Kliknutím otevřete jejich seznam ([kapitola 17](17-checks.md)).

Název projektu je v záhlaví, s panely přes 3D pohled vlevo ve stavovém řádku. Jeho nápověda ukazuje cestu k souboru, nebo *Zatím neuloženo*, a trasy s jejich délkou.

### Panel Vrstvy

- Když ukážete na řádek skupiny, zdroje nebo druhu objektů, objeví se u něj oko; kliknutím na ně řádek skryjete nebo zobrazíte. Oko vedle **Koleje**, **Terén**
  nebo **Snímky** skryje nebo zobrazí celou skupinu. U skrytých položek je oko vidět pořád. Skrytí skupiny je jen nastavení pohledu;
  projekt se tím nemění.
- Kliknutím na řádek jej vyberete, například trasu, most, nástupiště nebo zdroj; **Inspektor** pak ukáže jeho vlastnosti.
- Výstražná značka u řádku znamená, že u něj kontroly něco našly. Co to je, ukáže nápověda u značky, a kliknutím na značku
  otevřete seznam nálezů tohoto objektu ([kapitola 17](17-checks.md)).
- Skupinu sbalíte nebo rozbalíte šipkou vpravo od jejího nadpisu. V nízkém okně jsou terén, snímky a popisky
  na začátku sbalené.
- Kliknutím na nadpis skupiny výběr zrušíte; **Inspektor** pak ukáže projekt.
- Tažením posuvníku **Neprůhlednost terénu** (0 až 100 %, po krocích 5 %) uděláte terén průhledným.

Řádky zdrojů, jejich oka a místní nabídku (pravé tlačítko myši) popisuje [kapitola
6](06-terrain-and-imagery.md#panel-vrstvy-a-zdroje).

### Panel Inspektor

V záhlaví stojí, co je vybráno: druh a název. Když není vybráno nic, ukazuje **Projekt**: **Název**, **Soubor**, **Souř. systém**, **Základní bod** a
**Obsah**. Co ukazuje u trasy, popisuje [kapitola 3](03-projects-and-alignments.md#prohlížení-trasy), co u
zdroje, [kapitola 6](06-terrain-and-imagery.md#inspektor-u-zdroje). **Další vlastnosti** otevře další řádky,
například interní identifikátory, třídu IFC nebo zařazení do WBS; **Méně vlastností** je opět zavře.

Každý řádek má název, hodnotu a jednotku. Hodnotu v rámečku můžete změnit, hodnota na šedém podkladu je jen informace.

Pod vlastnostmi ukazuje **Kontrola** nejvýš tři otevřené nálezy, nejdřív ty vybraného objektu. Kliknutím na kilometr pod nálezem
přejdete na jeho místo, **Všechny nálezy** otevřou celý seznam ([kapitola 17](17-checks.md)).

## Čtyři kamery

Kameru zvolíte tlačítky vlevo nahoře ve 3D pohledu nebo klávesami `1`, `2`, `3` a `4`. Všechny čtyři sledují vlak
jízdy; bez jízdy má smysl jen **Volně**.

### Volně (1)

Volná kamera. Otáčí se kolem bodu, který s mírným zpožděním sleduje čelní vozidlo vlaku.

| Činnost | Myš |
|---|---|
| Otáčení kolem bodu | tažení levým tlačítkem |
| Přiblížení a oddálení | kolečko myši; každý krok mění vzdálenost o stejný podíl, takže přibližování funguje stejně dobře na 5 m jako na 5 km |
| Posun pohledu do strany | tažení prostředním tlačítkem; posun zůstává zachován, i když bod dál sleduje vlak |

Kamera se drží ve vzdálenosti zhruba 1 m až 20 km od bodu a nikdy neklesne pod vodorovnou rovinu, která
jím prochází.

### Od trati (2)

Pozorovatel, který stojí vedle koleje a dívá se, jak vlak projíždí: 8 m stranou od koleje a 2,5 m nad
temenem kolejnice. Jakmile vlak pozorovatele mine, přesune se pozorovatel na nové místo o 300 m dále podél
trati.

![Kamera Od trati: kolej viděná ze strany, v dálce se blíží vlak](../img/04-wayside.png)

### Z kabiny (3)

Sedíte na místě řidiče čelního vozidla. Vlaky, lokomotivy, tramvaje, trolejbusy, autobusy a služební automobily mají
každý svou kabinu s čelním sklem, pultem, sedadlem a bočními okny. Pohled se naklání spolu s vozidlem, takže je
v obloucích vidět převýšení. Čelní vozidlo bez kabiny, například osobní nebo nákladní vůz, místo řidiče nemá:
z jeho čela pak vidíte trať bez vlaku. Tažením levým tlačítkem se rozhlížíte. Kolečkem myši se nakloníte k tomu, co je
uprostřed pohledu, abyste přečetli displej; `F` vás vrátí zpět a pohled dopředu. Ve stylu Sandbox, kde se časová osa vznáší nad pohledem,
se díváte o něco víc dolů, aby klávesy na pultu zůstaly nad ní.

![Kabina: kolej za čelním sklem, pult s ukazateli, displej řidiče, seznam zastávek a pět kláves](../img/04-cab.png)

**Displej řidiče** ukazuje hodnoty jízdy v místě vlaku:

- rychlost na ciferníku, s dovolenou rychlostí vyznačenou na jeho okraji;
- vzdálenost k tomu, co přijde: k nižší dovolené rychlosti, nebo k další zastávce;
- pás příštích 4 km se sklony, se změnami dovolené rychlosti a se zastávkami;
- staničení, sklon a čas jízdy, nebo čas plánu, když se přehrává provozní plán.

Když změníte kolej, platí sklony hned pro kolej, jaká je teď, stejně jako na [kartě s mapou](#mapa-a-údaje-o-trati). Rychlost,
zastávky a čas jsou dál z načtené jízdy a nad ciferníkem je nápis **Zastaralá jízda**.

Dovolená rychlost je rychlost koleje: ta, která je pro kolej spočítaná ([kapitola 5](05-kinematic-playback.md#pás-rychlosti-v-profilu)) pro stupeň
nedostatku převýšení, se kterým je jízda vedena, a nikdy není vyšší než traťová rychlost návrhu. Neznamená to,
že se s ní jízda počítala: jízda načtená odjinud může být rychlejší. Ciferník
proto označí příliš vysokou rychlost oranžově jen u jízdy, kterou Builder spočítal pro návrh v jeho současné podobě. Neaktuální jízda dovolenou rychlost nemá
a nemá ji ani jízda, pro jejíž stupeň nejsou rychlosti spočítané; displej to pak napíše. Ukazatele měří tažnou a brzdnou
sílu, pokud ji jízda má, a zrychlení. Displej je ilustrace toho, co řidič vidí. Není to certifikovaný displej
a nedokládá, co by ukázal skutečný.

**Klávesy na pultu** ovládáte kliknutím. Když na klávesu najedete, ukáže se její název a poloha; každé kliknutí ji
posune o jednu polohu:

| Klávesa | Polohy |
|---|---|
| **Reflektory** | vypnuto, tlumené, plné |
| **Světlo** | vypnuto, zapnuto |
| **Stěrače** | vypnuto, pomalu, rychle |
| **Roleta** | vytažená, mírně stažená, napůl stažená |
| **Displej** | tři stupně jasu |

Builder přehrává už vypočtenou jízdu. Páka tahu a brzdy se proto pohybuje podle jízdy a rukou s ní pohnout nelze.
Nouzová brzda, přepínač směru, pedál a radiostanice jsou tu jen na pohled. Reflektory
osvětlí trať večer; ve dne ze sedadla rozdíl neuvidíte. Silniční vozidlo má volant, displej řidiče a klávesy, ale ne
ukazatele, radiostanici ani seznam zastávek.

### Čelo (4)

Pohled z místa 1,5 m před vlakem, 1,6 m nad jeho podlahou. Z vlaku není v obraze nic. Tažením se rozhlížíte; `F` vrátí
pohled dopředu.

![Kamera Čelo: kolej bez čehokoli ve výhledu](../img/04-front.png)

## Kruhová nabídka pravého tlačítka

Klikněte **pravým** tlačítkem kamkoli do 3D pohledu nebo do půdorysu. Kolem ukazatele se otevře kruh ikon s tím,
co lze v daném místě udělat. Střed kruhu říká, na co jste klikli, například *Track 1, km 12,345*, a daný prvek
se vybere. Název ikony se ukáže, když na ni najedete.

![Kruhová nabídka na koleji: uprostřed název koleje a staničení, kolem osm kulatých tlačítek a u tlačítka pod ukazatelem název Příčný řez zde](../img/04-radial-menu.png)

| Klikli jste na | Kruh nabízí |
|---|---|
| kolej nebo její koridor | **Upravit trasu**, u importované koleje **Vytvořit upravitelný návrh…**, **Přidat ▸**, **Příčný řez zde**, **Podélný profil zde**, **Traťová rychlost…** |
| umístěný objekt | **Upravit hodnoty**, **Posunout**, **Zdvojit**, **Řada…**, **Smazat** |
| stavební objekt nebo výhybku | **Upravit**, **Smazat**, **Příčný řez zde**, **Podélný profil zde** |
| budovu, strom nebo vodu ze zdroje | **Skrýt tento objekt**, **Změnit výšku…** |
| terén | **Přidat ▸**, **Měřit odsud**, **Pohled odsud** |
| cokoli | **Zobrazení ▸**, **Nová připomínka zde…**, **Snímek** |

- **Přidat ▸** otevře druhý kruh: návěstidlo, stožár, tabuli, nástupiště nebo stavební objekt ve staničení, na
  které jste klikli, nebo strom na terénu. **Z knihovny…** nabídne vše ostatní. Objekt se přidá jedním kliknutím
  a `Ctrl+Z` ho zase odebere. Návěstidlo, stožár i tabule stojí vpravo od koleje; kliknutím dál než 2 m od osy
  zvolíte místo sami.
- **Posunout** objekt zvedne: sleduje ukazatel, dokud nekliknete. `Esc` ho nechá na původním místě.
- **Zobrazení ▸** přiblíží dané místo, ukáže jeho vlastnosti, zkopíruje jeho souřadnice, skryje jeho vrstvu nebo ukáže
  jen tuto vrstvu. Potom je na stejném místě **Znovu ukázat ostatní vrstvy**.
- **Snímek** hned zapíše obrázek pohledu, bez dalšího okna. Uloží ho do složky výsledků panelu **Výstup**
  (Output), nebo do vaší složky s obrázky, dokud žádnou složku nezvolíte. Stavový řádek ukáže jeho cestu.
- Zašedlou ikonu v daném místě použít nelze. Její název říká proč.

Z druhého kruhu se vrátíte kliknutím na střed. Kruh zavře kliknutí mimo něj, druhé kliknutí pravým tlačítkem nebo
`Esc`. Pravé tlačítko můžete také podržet, táhnout směrem k ikoně a pustit. **Tažení** pravým tlačítkem nic
neotevře, a když kreslíte, umisťujete nebo měříte, patří pravé tlačítko danému nástroji. Klávesy jsou
v [kapitole 11](11-keyboard.md#kruhová-nabídka).

## Režimy zobrazení

Nabídka **Zobrazení ▾** vedle kamer uvádí aktuální režim, například **Zobrazení: Rentgen ▾**; u realistického režimu
jeho název nestojí. Kliknutím ji otevřete, klávesou `V` přepnete na další režim. Režim mění jen 3D pohled; panely zůstávají stejné.

![Nabídka režimů zobrazení otevřená pod tlačítkem režimu: režimy Realistický, Drátový model, Rentgen, Diagnostika a Kontroly, pod nimi Křivost, Převýšení a Sklon, pak Plynulá stupnice a Meze a nakonec vzhled](../img/04-view-mode-menu.png)

| Režim | Co vidíte |
|---|---|
| **Realistický** | Běžný obraz. |
| **Drátový model** | Místo vyplněných ploch jen jejich hrany. |
| **Rentgen** | Terén se v kruhu kolem bodu, na který se kamera dívá, stane průhledným, takže je vidět kolej i tam, kde vede v zářezu nebo v tunelu. Kruh roste se vzdáleností kamery (60 % této vzdálenosti, v rozmezí 40 m až 1500 m). |
| **Diagnostika** | Kolej je obarvena podle křivosti, převýšení nebo sklonu a vykreslena nad vším ostatním; terén zešedne. Vlevo dole ve 3D pohledu se objeví legenda. |
| **Kontroly** | Scéna ztmavne a ukazuje jen značku u každého nálezu kontrol ([kapitola 17](17-checks.md#kontroly-v-pohledu-a-v-pásech)). |

Druhá část nabídky volí, co **Diagnostika** ukazuje: **Křivost**, **Převýšení** nebo **Sklon**. Třetí část volí
způsob obarvení. Poslední část, **Vzhled**, popisuje [kapitola
28](28-presentation-and-output.md#prezentační-vzhled). Způsoby obarvení režimu **Diagnostika**:

- **Plynulá stupnice** — spojitá barevná stupnice od nejmenší po největší hodnotu na trati. Křivost: červená
  pro levý oblouk, modrá pro pravý oblouk, bílá pro přímou kolej; legenda uvádí i nejmenší poloměr (*nejmenší
  poloměr R = … m*). Převýšení: od světlé (bez převýšení) po tmavou (největší převýšení trati). Sklon: zelená
  pro klesání, hnědá pro stoupání.
- **Meze** — tři pásma vůči mezím nastaveným v okně **Nastavení**: šedá *do 80 %*, jantarová *80–100 %*,
  červená *nad mezí (…)*. U křivosti je mezí nejmenší poloměr: kolej je červená tam, kde je poloměr menší.

![Diagnostika s volbami Křivost a Plynulá stupnice: kolej v obloucích obarvená červeně a modře a legenda se stupnicí od −0.0033 do +0.0028 1/m](../img/04-diagnostics-curvature.png)

![Diagnostika s volbami Sklon a Meze: legenda ukazuje tři pásma a mez 12,5 ‰](../img/04-diagnostics-limits.png)

Pokud trať zvolenou veličinu vůbec nemá (například nemá žádné převýšení), legenda uvede *Trasa nemá
převýšení.* Hodnoty pocházejí z dat trasy; klient podle nich jen obarvuje.

Režim, veličina i způsob obarvení se pamatují pro příští spuštění.

## Rastr země a pozadí

Tam, kde pod místem, na které se díváte, není terén, kreslí technický vzhled vodorovný rastr: čáru každých 10 m
a výraznější každých 100 m, v celých hodnotách mapových souřadnic projektu. Se vzdáleností slábne a čáry, které
by splynuly, vynechá.

![Kolej bez terénu na rastru země s kilometrickými popisky nad ní](../img/04-ground-grid.png)

- Rastr leží ve výšce projektu, nebo o násobek 5 m nad ní či pod ní, těsně pod tím, na co kamera míří. Je to
  pomůcka pro oko, ne plocha: vše ostatní se kreslí před ním a nic se na něm nedá měřit.
- **Zobrazit rastr země**, poslední položka nabídky režimů zobrazení, ho vypíná a zapíná. Volba
  se pamatuje.
- Snímek nebo video rastr obsahuje, jen když je zapnutý. V prezentačním vzhledu, ve VR ani v exportech není nikdy.

Pozadí je klidný barevný přechod, v motivu **Tmavý** tmavší než v ostatních.

## Jména ve 3D pohledu

3D pohled pojmenovává to, co je kolem vás, malými popisky vedle příslušných míst: koleje s kilometráží, vlak
právě přehrávané jízdy se staničením, stavební objekty, výhybky, nástupiště a přejezdy a pojmenované vody a budovy
z vašich zdrojů. Od popisku vede čára k jeho místu. Můžete přidat i vlastní jména.

![3D pohled s popisky nad kolejí: stanice, vesnice, most, přejezd, potok a kilometry](../img/04-place-labels.png)

- Popisky se nikdy nepřekrývají. Zůstane ten důležitější a bližší, další se objeví, když se přiblížíte. Popisek
  zmizí, když jeho místo zakryje terén. V kabině žádný popisek neleží přes pult ani přes stěny.
- V panelu **Vrstvy** skryje oko u **Popisky** všechny, oko u řádku pod ním jeden druh, například
  **Kilometry** nebo **Vlak**.
- Kliknutím na popisek vyberete to, co pojmenovává. Dvojklikem pohled přesunete k danému místu.

Vlastní jméno přidáte na kartě **Model**: klikněte na **Popisek** a potom na místo. Napište jméno,
zvolte, co to je, a stiskněte `Enter`; `Esc` nástroj ukončí. Na koleji se popisek připojí k návrhu v daném staničení
a sleduje jeho úpravy. Se stisknutou klávesou `Alt` zůstane na terénu.

Vybraný popisek změníte v panelu **Inspektor**: text a druhý řádek, kategorii, **Vidět z**,
výšku nad místem a barvu. **Smazat popisek** ho odstraní. Každou změnu lze vrátit zpět.
Popisek, jehož návrh byl smazán, v pohledu není: panel **Vrstvy** ho uvádí pod **Popisky** s výstražnou značkou.

## Mapa a údaje o trati

Malá mapa v pravém dolním rohu 3D pohledu ukazuje, kde jste, a vaše staničení. Objeví se s první kolejí projektu. Když na ni
najedete ukazatelem nebo na ni přejdete klávesou `F6`, otevře se karta **Mapa a jízda**: větší mapa a pod ní údaje o koleji v místě,
kde právě jste. Jakmile ji opustíte, zase se sbalí.

Tlačítkem se špendlíkem necháte kartu otevřenou: **Nechat otevřenou zde** v rohu, **Připnout do pravého panelu** pod Inspektor, nebo
**Připnout pod vrstvy**. Volba **Sbalit po odjetí myši** vrátí malou mapu. Výběr zůstane uložený i pro příští spuštění.

Klávesou `N` mapu skryjete a znovu zobrazíte; když je skrytá nebo když se do pohledu nevejde, zůstane v rohu jen její tlačítko.
V příliš malém pohledu tlačítko otevře výběr údajů, protože méně údajů zabere méně místa. Když v pohledu kreslíte, umisťujete nebo
měříte, mapa v rohu se složí do svého tlačítka; vrátí se, až nástroj skončí. Složí se také, když se karta
výuky jinam nevejde.

V [kabině](#z-kabiny-3) stojí mapa v pravém horním rohu, nad pultem a stranou od středu pohledu. Karta, kterou necháváte otevřenou v rohu,
se tam otevře jen tehdy, když se nad pult vejde; v menším okně, například 1280 × 800, zůstane malá mapa a kartu otevřete ukazatelem
nebo klávesou `F6`. Mimo kabinu je karta zase taková, jakou jste ji tam nechali.

![Mapa s vlakem, směrem pohledu a zastávkami a pod ní údaje o trati](../img/04-map.png)

Na mapě jsou koleje a silnice, zastávky jízdy, mosty a další stavební objekty, oranžově vlak a modře vy, se šipkou
a výsečí ve směru, kterým se díváte. Modrá šipka na okraji mapy znamená, že vaše oko je mimo ni, a to tím směrem.
Sever je nahoře; když se mapa otáčí s pohledem, ukazuje k severu červený hrot. Úsečka nahoře je měřítko. Pokud
má projekt letecké snímky, jsou pod čarami a jejich původ je uveden
dole na kartě.

| Činnost | Jak |
|---|---|
| Přesun pohledu na místo | klikněte na ně; poblíž koleje se dostanete na kolej a v kabině tam přejede vlak |
| Přiblížení a oddálení | kolečko myši nebo tlačítka plus a minus |
| Prohlížení mapy | táhněte ji; tlačítko s kroužkem ji vrátí na vaše místo |
| Otáčení mapy s pohledem, nebo sever nahoře | tlačítko se třemi tečkami, **Otáčet mapu s pohledem** |
| Název a staničení zastávky nebo koleje | nechte na nich chvíli ukazatel |
| Ovládání mapy z klávesnice | klávesou `F6` mapu otevřete a přejdete na ni: šipky mapu posouvají, `+` a `-` ji přibližují a oddalují, `Enter` přesune pohled do středu mapy a `Home` ji vrátí na vaše místo |

Údaje jsou staničení, rychlost, dovolená rychlost, sklon, oblouk, převýšení, nedostatek nebo přebytek převýšení a
příští zastávka se vzdáleností a časem. Tlačítkem se třemi tečkami vyberete, které se zobrazují; přidat lze i zrychlení, výšku a
souřadnice. Vzdálenosti od 100 m se zaokrouhlují na desítky metrů, stejně jako na displeji řidiče. Výběr zůstane uložený a platí i [ve VR](30-vr-review.md#panel).

Ve stejné nabídce určíte, čí údaje to jsou. **Automaticky** ukazuje údaje vlaku, dokud pohled jede s vlakem nebo ho
sleduje, a údaje nejbližšího místa na koleji, když se díváte jinam. **Vlak** a **Mé místo** zůstanou u jednoho z nich.

- Sklon u vlaku je kladný do stoupání ve směru jízdy a vlevo a vpravo je z pohledu strojvedoucího. U místa
  platí obojí ve směru rostoucího staničení.
- Nedostatek převýšení počítá pro jízdu výpočetní jádro Builderu podle rychlosti vlaku a převýšení dané koleje.
  Přebytek převýšení je tak i nadepsaný. V některých souborech kolej žádné převýšení nemá. Pro takovou kolej Builder použije
  převýšení navržené pro rychlostní stupeň jízdy, pokud jsou rychlosti [spočítané](05-kinematic-playback.md#pás-rychlosti-v-profilu)
  a aktuální: převýšení je pak nadepsané **Navržené převýšení** a vedle hodnoty stojí stupeň, u nedostatku je uvedeno
  **(návrh I150)**. Když takový návrh není, je u nedostatku uvedeno **(bez převýšení)** a hodnota odpovídá jízdě po koleji bez převýšení.
- Když změníte kolej, platí oblouk, převýšení, sklon, výška a souřadnice hned pro kolej, jaká je teď. Rychlost, zrychlení
  a zastávky jsou dál z načtené jízdy, proto je v nadpisu **Vlak (zastaralá jízda)**. Po změně oblouků nebo převýšení je u nedostatku
  převýšení pomlčka, dokud jízdu znovu nenačtete: vyberte jinou jízdu a pak zase tuto, nebo jízdy znovu vypočítejte.
- Na konci jízdy vlak dál stojí ve své poslední zastávce a karta to uvádí.
- Dovolená rychlost je ta, která je pro kolej spočítaná ([kapitola 5](05-kinematic-playback.md#pás-rychlosti-v-profilu)), a nikdy není vyšší
  než traťová rychlost návrhu. U vlaku platí pro stupeň jeho jízdy, stejně jako na displeji řidiče, a neznamená to, že se s ní jízda počítala.
  U místa platí pro stupeň I100, ať se přehrává kterákoli jízda.
- Pomlčka (–) znamená, že hodnota neexistuje: místo nemá rychlost a kolej bez spočítaných rychlostí nemá
  dovolenou rychlost, stejně jako neaktuální jízda a jízda, pro jejíž stupeň rychlosti spočítané nejsou.
- Staničení je vzdálenost podél koleje od její počáteční hodnoty. Kde se kilometráž trati mění skokem, výkresy skok
  respektují, tento údaj ne.

## Nastavení

Klikněte na **Nastavení…** na kartě **Projekt** (nebo stiskněte `Ctrl+,`). Vlevo je seznam stránek; stránku vyberete
kliknutím nebo šipkami. Změny se uplatní okamžitě, kromě jazyka, a řádek dole říká, kam se ukládají. Okno zavře
**Zavřít**, `Esc` nebo kliknutí vedle. **Datum pro pravidla** a čas slunce platí až po stisku **Nastavit** nebo `Enter`;
ostatní hodnoty i tehdy, když okno zavřete. Příště se otevře na stránce, kterou jste opustili.

![Okno Nastavení: vlevo seznam osmi stránek, vpravo stránka Vzhled s jazykem, motivem, barvami, panely a ukázkou](../img/04-settings.png)

| Stránka | Co se na ní nastavuje |
|---|---|
| **Vzhled** | Jazyk, motiv, barvy a umístění panelů, stejné volby jako v nabídce [**Vzhled ▾**](#vzhled), a ukázka, na které je vidíte pohromadě. |
| **3D pohled** | **Vyhlazování hran** (**Vypnuto**, **MSAA 2×**, **MSAA 4×**, **MSAA 8×**; zpočátku **MSAA 4×**) vyhlazuje zubaté hrany; vyšší stupně spotřebují více grafické paměti. **Časové vyhlazování hran** (zpočátku vypnuté) dále vyhlazuje mihotající se hrany; pohyb může rozmazat. **Dohled**: viz [níže](#dohled). |
| **Slunce** | Čas slunce v tomto projektu ([kapitola 28](28-presentation-and-output.md#slunce)). |
| **VR** | Volby pro brýle ([kapitola 30](30-vr-review.md#pro-každého)). |
| **Meze diagnostiky** | Meze, podle kterých se obarvuje pohled, pro každý druh dopravy, a **Datum pro pravidla** tohoto projektu: datum, například `2027-01-01`, nebo prázdné pro dnešek. K tomuto dni kontroly čtou meze balíčků ([kapitola 17](17-checks.md)). |
| **Pojmenované složky** | Kde má tento počítač složky, které tým zná pod názvem ([kapitola 38](38-working-in-a-team.md)). |
| **Mapy online** | Server OpenStreetMap, ze kterého berou data online importy. |
| **Další programy** | Soubory programů **Blender** a **FFmpeg** ([kapitola 29](29-offline-rendering.md)). |

### Jazyk

**Podle systému** (výchozí), **English**, **Čeština** nebo **Deutsch**. Změna se projeví, až COYPU Builder zavřete a znovu spustíte;
okno to připomene. V němčině jsou názvy v knihovně, texty protokolů a výkresů a tato příručka anglicky. Přeložena jsou
i chybová hlášení, výsledky kontrol a názvy kroků v historii; jen několik vzácných hlášení, například o poškozeném
souboru, zůstává anglicky. Názvy z vašich dat se nepřekládají.

### Meze diagnostiky

**Největší převýšení [mm]**, **Nejmenší poloměr [m]** a **Největší sklon [‰]** se nastavují pro každý druh dopravy. 0 znamená
bez omezení. Hodnota se uloží, když stisknete `Enter` nebo pole opustíte.

Výchozí meze jsou zástupné hodnoty, nikoli hodnoty převzaté z normy; nastavte si vlastní.

| Druh dopravy | Největší převýšení [mm] | Nejmenší poloměr [m] | Největší sklon [‰] |
|---|---|---|---|
| **Železnice** | 160 | 150 | 40 |
| **Tramvaj** | 150 | 20 | 80 |
| **Trolejbus** | 0 | 15 | 80 |
| **Obslužná komunikace** | 0 | 15 | 120 |

Tyto meze slouží jen k obarvení pohledu. Meze, podle kterých se návrh kontroluje, pocházejí z balíčku pravidel
([kapitola 17](17-checks.md)).

Řádek druhu dopravy vykreslované trasy je tučný a označený *(používá se)*. Druh dopravy
trasy ukazuje **Inspektor** ([kapitola 3](03-projects-and-alignments.md#prohlížení-trasy)).

Všechna nastavení kromě volby kamery se ukládají do souboru nastavení klienta (viz
[kapitola 1](01-installation.md#kde-jsou-uložena-nastavení-a-data)), ne do projektu. **Datum pro pravidla** a čas
slunce patří projektu: ukládají se do něj a lze je vrátit zpět.

### Dohled

Dohled určuje, jak daleko se kreslí krajina, kolej a objekty. Zvolte **Blízký** (1 500 m), **Střední** (5 000 m), **Daleký**
(20 000 m), nebo vlastní vzdálenost od 500 do 20 000 m, zvlášť pro **3D pohled**, **Kabinu**, **Chůzi** a **Stůl ve VR**. Zapsaná
vzdálenost platí, až stisknete `Enter` nebo pole opustíte. Na jeho konci krajina zmizí v oparu, který má barvu
obzoru, takže nikde není ostrá hrana. Ve 3D pohledu se vzdálenost počítá od místa, na které se díváte, ať pohled
oddálíte jakkoli; v kabině a při chůzi se počítá od vašich očí. Kamera **Od trati** se řídí dohledem pro **Chůzi**.
Půdorys se kreslí vždy celý. Výchozí je všude **Daleký**.

S kratším dohledem se načte méně krajiny, stačí méně paměti a kreslení je rychlejší. Pokud se obraz na ploše nebo v
brýlích trhá, zkuste nejdřív **Střední** nebo **Blízký**. Kabely, názvy, stromy a budovy, které končí dřív než
krajina, se nastavení přizpůsobí. Mění se jen to, co vidíte, a to i na obrázcích a videích: než je začnete tvořit,
zvolte **Daleký**. Měření, kontroly a exporty dat pracují vždy s celým projektem.

### Vzhled

**Vzhled ▾** je na pravém konci každé karty pásu. Okno zůstane otevřené, dokud volby zkoušíte; každá se
projeví hned, kromě jazyka, a uloží se v tomto počítači, nikdy v projektu. Zavře ho `Esc` nebo kliknutí vedle.

| Volba | Hodnoty |
|---|---|
| **Jazyk** | jazyky rozhraní, stejné jako v okně **Nastavení…** |
| **Motiv** | **Světlý**, **Papír** (teplejší a měkčí), **Tmavý**, **Kontrast** (černé čáry a text na bílé) nebo **Podle systému**, který sleduje světlý nebo tmavý režim počítače |
| **Barva ovládání** | **Modrá**, **Tyrkysová**, **Fialová** nebo **Grafitová**: co je vybrané a co lze stisknout |
| **Barvy grafů** | **Klid**, **Barvy** nebo **Černobílé**, pro podélný profil a pás podél trati |
| **Panely** | **Vedle 3D pohledu** (výchozí) nebo **Přes 3D pohled**, kde se ukáže i **Průsvitnost panelů**, od 40 % do 100 % neprůhlednosti, zpočátku 72 % |

Varování a chyby mají v každé volbě stejné barvy. Popisky ve 3D pohledu se řídí motivem, panely ve VR zůstávají tmavé.

![Otevřená nabídka Vzhled na pravém konci pásu karet: řádky pro jazyk, motiv, barvu ovládání, barvy grafů a panely](../img/04-appearance.png)

### Panely přes 3D pohled

S panely **Přes 3D pohled** se pás karet změní v jednu plovoucí lištu nahoře s názvy vedle ikon;
některé příkazy mají jen ikonu a název v nápovědě. Co se nevejde, je v nabídce **Další ▾**. Panely leží na
3D pohledu.

![Panely přes 3D pohled v tmavém motivu: nahoře plovoucí lišta příkazů, nad 3D pohledem s terénem a leteckými snímky průsvitné karty Vrstvy a Inspektor, dole karta Jízda jako plovoucí lišta. Uvedení autorství vpravo ve stavového řádku.](../img/04-sandbox.png)

---

Předchozí: [Projekty, trasy a základní bod projektu](03-projects-and-alignments.md) · Další:
[Přehrávání jízdy vlaku](05-kinematic-playback.md)
