# 17. Kontroly

[Obsah](index.md) · [English](../en/17-checks.md)

Builder kontroluje každý návrh podle **balíčku pravidel** (rule pack): souboru mezních hodnot, jako je nejmenší
poloměr, největší převýšení nebo nejmenší vzdálenost os dvou kolejí. Kontroly vypíšou každé místo, kde návrh mez
překračuje, vyznačí ho ve 3D pohledu, v půdorysném pohledu i v pásech pod profilem a sledují vaše úpravy, jak je
děláte. Každou vadu počítá backend; okno je jen zobrazuje.

## Balíčky pravidel

Dokud pro režim návrhu (heavy rail, tramvaj, trolejbus nebo účelová komunikace) není aktivní žádný balíček,
nekontroluje se nic. Skupina **Checks** (Kontroly) na kartě **Review** pásu karet ukazuje aktivní balíček
režimu vybraného návrhu:

- rozbalovací seznam jmenuje aktivní balíček, nebo **No rule pack** (žádný balíček). Nabízí balíčky projektu,
  přiložené balíčky se zdroji ([kapitola 35](35-czech-pack.md#stavební-pravidla)) a ukázkové balíčky a končí
  položkou **Import rule pack…** (import balíčku);
- **Import rule pack…** načte soubor balíčku (`.yaml`) do projektu. Pokrývá-li balíček režim, stane se jeho
  aktivním balíčkem. Balíček s chybou se odmítne a stavový řádek uvede řádek a sloupec;
- výběr jiného balíčku nebo **No rule pack** je jedna změna: **Ctrl+Z** ji vrátí.

Builder obsahuje čtyři **ukázkové balíčky**, jeden pro každý režim. Jejich hodnoty jsou kulatá čísla vymyšlená
pro vyzkoušení kontrol: nepocházejí z žádné normy. Rozhoduje balíček pravidel vašeho projektu. Než se na kontrolu
spolehnete, naimportujte ho a nastavte jako aktivní.

## Spuštění kontrol

- **Run checks** (spustit kontroly) zkontroluje všechny návrhy podle aktivních balíčků. Během běhu tlačítko
  ukazuje postup a nese popisek **Cancel**; zrušený běh ponechá předchozí výsledek.
- Tlačítko vedle ukazuje otevřené vady podle závažnosti: červené chyby, oranžová varování a modré informace.
  Stiskem otevřete seznam vad.
- Každá změna projektu sama spustí za okamžik nový běh, je-li aktivní některý balíček.
- Některé meze balíčku se k určitému dni mění. V okně **Settings…** je pole **Date for rules** (datum pro pravidla):
  kontroly čtou meze platné k tomuto datu. Napište ho jako `2027-01-01` a stiskněte **Set**, nebo nechte pole
  prázdné a platí dnešní datum. Datum se ukládá do projektu a **Ctrl+Z** ho vrátí.

## Průběžné kontroly při úpravách

Každá úprava návrhu, například tažení PI, poloměr, převýšení nebo traťová rychlost, se vrací s kontrolami
staničení, která změnila. Seznam, pohled i pásy je ukážou hned. Zbytek výsledku je označen **stale** (zastaralý),
dokud nedoběhne další běh celého projektu. **Ctrl+Z** vezme průběžné vady vracené úpravy zpět s ní.

## Seznam vad

Seznam se v obou stylech otevře pod Inspectorem, který mu přenechá dolní část svého sloupce.

- Záhlaví jmenuje balíček, prvních osm znaků jeho otisku a zkontrolovanou revizi, a dokud je výsledek starší než
  projekt, také **stale**.
- Každý řádek ukazuje závažnost, co je špatně (například *The radius at PI 4 is below the minimum*, poloměr u PI 4
  je pod minimem) a staničení, kde vada začíná.
- Vyberte řádek a pod řádky si přečtete podrobnosti: návrh nebo objekt, staničení v km, hodnotu proti mezi
  s jednotkami, pravidlo s jeho zdrojem a svou poznámku. Tažením dělicí čáry dáte podrobnostem víc místa; její
  poloha se uloží pro příští spuštění. V širokém panelu stojí podrobnosti vedle řádků.
- Řádky jsou seřazeny podle závažnosti, návrhu a staničení. **Filter** otevře čtyři seznamy, které ukážou jen jeden
  režim, jednu skupinu kontrol, jednu závažnost nebo jeden návrh. Jeho popisek říká, kolik filtrů je použito.
- **Go to** (nebo **Enter**) vybere návrh, přesune kurzor staničení na začátek vady a ukáže její staničení:
  3D pohled k nim přeletí, půdorysný pohled je vystředí.
- **Accept…** (přijmout) požádá o poznámku a označí vadu jako přijatou. Přijatá vada zešedne, přesune se na konec
  a nepočítá se mezi otevřené. **Reopen…** přijetí zruší. Obojí lze vrátit.
- **Not checked** (nezkontrolováno) dole vypisuje kontroly, které neproběhly, protože pro ně balíček nemá mez,
  nebo protože čtou koridor: koridor návrhu není sestaven, je zastaralý, nebo se nedá sestavit, dokud některý
  terén projektu není k dispozici. Taková kontrola neprošla: neprovedla se.

Není-li aktivní žádný balíček, seznam to řekne a nabídne čtyři ukázkové balíčky. Režim, který vaše návrhy
používají a žádný aktivní balíček nepokrývá, je uveden nahoře v seznamu, například **Not checked: no active rule
pack for Tram** (nezkontrolováno: pro tramvaj není aktivní balíček), s tlačítkem pro každý přiložený balíček,
který jej pokrývá. Hlášení **The checks found nothing** se týká jen ostatních režimů.

## Protokol o kontrolách

Seznam ukazuje, co je špatně. Karta **Report** (protokol) nad ním ukazuje každé pravidlo aktivních balíčků, takže
vidíte i to, co vyhovělo a co se zkontrolovat nedalo.

![Protokol o kontrolách pod Inspectorem s vybraným pravidlem](../img/17-check-report.png)

- Souhrn nahoře počítá pravidla, která vyhověla (**Passed**), pravidla s vadami (**With issues**) a pravidla
  nezkontrolovaná (**Not checked**).
- Každý řádek je jedno pravidlo: jeho mez, nejhorší nalezená hodnota a počet vad. Kontrola s více pravidly,
  například po rychlostech, je nadpisem nad nimi. Fajfka znamená, že pravidlo vyhovělo, barevný kruh vadu
  a pomlčka nezkontrolované pravidlo.
- Dva rozbalovací seznamy ukážou jen jeden výsledek nebo jeden balíček pravidel. Kliknutí na záhlaví sloupce podle
  něj seřadí, druhé kliknutí pořadí obrátí a třetí vrátí původní.
- Kliknutí na pravidlo (nebo **Enter**) přejde na místo jeho nejhorší hodnoty. Text dole uvádí výsledek, místo,
  parametr balíčku a jeho zdroj, a pokud mez nedává žádný předpis, slova **typical value** (typická hodnota).
  U nezkontrolovaného pravidla říká proč: balíček takovou mez nemá, koridor není sestaven, žádná trasa nemá tuto
  rychlost ani kategorii, nebo v projektu není co kontrolovat.
- **Older than the design** (starší než návrh) znamená, že se návrh po kontrolách změnil. Tlačítko **Run checks**
  vedle je spustí.
- **Export report…** (export protokolu) zapíše protokol v jazyce okna: sešit Excelu se souhrnem a listem pro
  každou skupinu kontrol, nebo PDF na stránkách A4. Oba uvádějí projekt, balíčky s jejich otisky a datum,
  ke kterému pravidla platí, a vlastníka a jména osob berou z popisového pole první sady výkresů.
  **Cancel export** zápis zastaví a žádný soubor nezůstane.

Stejný protokol dá i [příkazový řádek](08-command-line-tools.md#check--kontrola-projektu-podle-balíčků-pravidel).

## Kontroly v pohledu a v pásech

- Ve 3D pohledu i v půdorysném pohledu je vada se staničením barevný pás podél návrhu přes tato staničení,
  v barvě své závažnosti. Vada bez staničení je kulatá značka. Ukažte na ni a přečtete si, co je špatně.
- **Checks** v nabídce režimů zobrazení (klávesa **V** na něj také přejde) ztlumí scénu a ukáže jen značku u každé
  vady.
- V režimu úprav končí pásy pod profilem řádkem **Checks**: jeden barevný úsek pro každou vadu přes její staničení.
  Skryjete ho v nabídce **Bands** jako kterýkoli jiný pás.

## Objekty: průjezdný průřez a kolize

Některé kontroly čtou objekty projektu: objekty, které umístíte, objekty, které vytvoří pravidlo (stožáry trolejového
vedení, návěstidla, nástupiště), a mosty a tunely. Tyto dvě jsou hlavní; další kontrolují nástupiště, přejezdy a volný
prostor vedle koleje, pokud pro ně balíček stanoví meze.

- **Gauge clearance** (volnost průjezdného průřezu) protne každý objekt u návrhu napříč kolejí na jeho koncích
  a nejméně po metru, s převýšením koleje, a řez porovná s obrysem průjezdného průřezu, který jmenuje balíček.
  Objekt, který se k obrysu přiblíží víc, než dovoluje volnost z balíčku, nebo do něj zasáhne, je vadou přes
  staničení, kde se to děje. Její hodnota je nejmenší vzdálenost v metrech, uvnitř obrysu záporná. Dává-li
  balíček rozšíření v obloucích, obrys se o ně rozšíří; nedává-li žádné, použije se obrys tak, jak je, a vada to
  řekne. Každá část objektu se měří vlastním tvarem, takže nájezd u šikmého přejezdu se nehlásí kvůli prázdným
  rohům kvádru kolem něj. Zarážedla, zarážky a přejezdová konstrukce mají na koleji stát: kontrolují se jen
  proti sousedním kolejím.
- **Object clashes** (kolize objektů) najde dva objekty, které se překrývají víc, než dovoluje tolerance kolizí
  z balíčku. Objekty jednoho generátoru spolu nikdy nekolidují, a stejně tak dva objekty připojené k sobě
  (stožár a jeho základ) ani dvě pole zábradlí se společným sloupkem. Nástupiště, mostovka a ostění tunelu se počítají jako svůj tvar tažený podél koleje.

## Kabely

**Run checks** kontroluje také kabelové trasy projektu a protokol je má v oddílu **Cables**: krytí kabelů,
vzdálenost silových kabelů od zabezpečovacích a sdělovacích, vzdálenost kabelů v zemi od osy koleje a od základů,
kabel bez objektu na konci, úsek, který ztratil svou kolej, a úsek v zemi skrz most nebo tunel. Je-li aktivních
balíčků víc, platí nejpřísnější mez a protokol uvede její balíček a zdroj. Chybí-li v balíčku mez pro kabely,
zůstane její řádek **not checked** (nezkontrolováno); české balíčky ji nedávají, proto si meze svého správce
zapište do vlastního balíčku. Vada stojí na svém místě u nejbližšího návrhu. Průběžné kontroly při úpravách
kabely vynechávají: má je až další úplné spuštění.

## Průběžné kontroly objektů

Umístění, posunutí, změna nebo smazání objektu, běh generátoru a umístění nebo změna stavby se každé vracejí
s průběžnými kontrolami staničení, na kterých objekty stojí, před změnou i po ní.

V seznamu vad **Go to** (nebo **Enter**) u vady objektu vybere objekt a 3D pohled k němu přeletí; kolize vybere
první ze svých dvou objektů. V pohledu je taková vada kulatá značka u objektu.

## Traťová rychlost návrhu

Inspector návrhu trasy má pole **Line speed** (traťová rychlost) v km/h. Prázdné znamená žádnou: každý oblouk pak
bere rychlost z balíčku pravidel. Traťová rychlost je rychlost, se kterou počítá každá kontrola návrhu, například
nedostatek převýšení každého oblouku. Musí být větší než 0 a nejvýše 400 km/h. Její nastavení je jedna změna
a odpověď přináší průběžné kontroly návrhu.

## Klávesy

| Klávesa | V seznamu vad |
|---|---|
| **F6** | Přesouvá klávesy mezi oblastmi; otevřený seznam vad je jednou z nich |
| **Šipka nahoru**, **Šipka dolů** | Pohyb mezi řádky |
| **Enter** | Přejde na vadu řádku |
| **Esc** | Vrátí klávesy pohledu |

---

Předchozí: [Souběžné koleje](16-parallel-tracks.md) · [Obsah](index.md) · Další: [Knihovna a umísťování
objektů](18-library-and-placement.md)
