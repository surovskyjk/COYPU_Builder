# 17. Kontroly

[Obsah](index.md) · [English](../en/17-checks.md)

Builder kontroluje každý návrh podle **balíčku pravidel**: souboru mezních hodnot, jako je nejmenší poloměr,
největší převýšení nebo nejmenší osová vzdálenost dvou kolejí. Kontroly vypíšou každé místo, kde návrh mez
nesplňuje, vyznačí ho ve 3D pohledu, v půdorysu i v pásech pod profilem a přepočítávají se průběžně při
úpravách. Nálezy hledá backend; okno je jen zobrazuje.

## Balíčky pravidel

Dokud pro druh dopravy návrhu (železnice, tramvaj, trolejbus nebo obslužná komunikace) není aktivní žádný
balíček, nekontroluje se nic. Nabídka **Pravidla ▾** na kartě **Kontrola** (Review) pásu karet označuje
aktivní balíček pro druh dopravy vybraného návrhu:

- označený je aktivní balíček, nebo **Žádný balíček pravidel**. Nabídka obsahuje balíčky projektu,
  dodané balíčky se zdroji ([kapitola 35](35-czech-pack.md#stavební-pravidla)) a ukázkové balíčky a končí
  položkou **Importovat balíček pravidel…**;
- **Importovat balíček pravidel…** načte soubor balíčku (`.yaml`) do projektu. Platí-li balíček pro některý druh
  dopravy, stane se pro něj aktivním. Balíček s chybou aplikace odmítne a stavový řádek uvede řádek a sloupec
  chyby;
- volba jiného balíčku nebo **Žádný balíček pravidel** je jedna změna: `Ctrl+Z` ji vrátí.

Builder obsahuje čtyři **ukázkové balíčky**, jeden pro každý druh dopravy. Jejich hodnoty jsou kulatá čísla
vymyšlená pro vyzkoušení kontrol: nepocházejí z žádné normy. Rozhodující je balíček pravidel vašeho projektu.
Než se na kontrolu spolehnete, naimportujte ho a nastavte jako aktivní.

## Spuštění kontrol

- **Zkontrolovat** zkontroluje všechny návrhy podle aktivních balíčků. Dokud kontroly běží, ukazuje tlačítko
  jejich postup a slouží ke zrušení (**Zrušit**); po zrušení zůstane předchozí výsledek.
- Tlačítko vedle ukazuje otevřené nálezy podle závažnosti: červené chyby, oranžová varování a modré informace.
  Stisknutím otevřete seznam nálezů.
- Je-li aktivní některý balíček, spustí se kontroly chvíli po každé změně projektu samy.
- Některé meze balíčku se od určitého dne mění. V okně **Nastavení…** je pole **Datum pro pravidla**: kontroly
  použijí meze platné k tomuto datu. Napište ho jako `2027-01-01` a stiskněte **Nastavit**. Je-li pole prázdné,
  platí dnešní datum. Datum se ukládá do projektu a `Ctrl+Z` ho vrátí.

## Průběžné kontroly při úpravách

Každá úprava návrhu, například tažení PI, poloměr, převýšení nebo traťová rychlost, hned zkontroluje úsek,
kterého se dotkla. Výsledek je ihned vidět v seznamu, v pohledu i v pásech. Zbytek výsledku je označen
**neaktuální**, dokud nedoběhne další běh celého projektu. `Ctrl+Z` vrátí s úpravou i nálezy, které vznikly její
průběžnou kontrolou.

## Seznam nálezů

Seznam se v obou stylech rozhraní otevře pod Inspektorem v dolní části téhož sloupce.

- Záhlaví jmenuje balíček, prvních osm znaků jeho otisku a zkontrolovanou revizi. Dokud je výsledek starší
  než projekt, říká to poznámka s čárkovaným okrajem a **Zkontrolovat** v ní spustí kontroly znovu.
- Každý řádek ukazuje závažnost (trojúhelník je varování, osmiúhelník chyba), co je špatně (například *Poloměr
  u PI 4 je pod minimem*) a staničení, kde nález začíná.
- Vyberte řádek a pod řádky si přečtete podrobnosti: návrh nebo objekt, staničení v km, hodnotu a mez s
  jednotkami, pravidlo s jeho zdrojem a svou poznámku. Tažením dělicí čáry dáte podrobnostem víc místa; její
  poloha se uloží pro příští spuštění. V širokém panelu stojí podrobnosti vedle řádků.
- Řádky jsou seřazeny podle závažnosti, návrhu a staničení. **Filtr** otevře čtyři seznamy, kterými omezíte
  seznam na jeden druh dopravy, jednu skupinu kontrol, jednu závažnost nebo jeden návrh. Popisek tlačítka uvádí,
  kolik filtrů je použito.
- **Přejít** (nebo `Enter`) vybere návrh, přesune kurzor staničení na začátek nálezu a ukáže jeho úsek: 3D pohled
  k němu přeletí, půdorys ho vystředí.
- **Přijmout…** požádá o poznámku a označí nález jako přijatý. Přijatý nález zešedne, přesune se na konec
  a nepočítá se mezi otevřené. **Znovu otevřít…** přijetí zruší. Obojí lze vrátit.
- **Nezkontrolováno** dole vypisuje kontroly, které neproběhly, protože pro ně balíček nemá mez.
  Také to jsou kontroly, které čtou koridor, když koridor návrhu není sestaven, je neaktuální, nebo se nedá sestavit,
  dokud některý terén projektu není k dispozici. Taková kontrola neznamená, že návrh vyhověl: neprovedla se.

Není-li aktivní žádný balíček, seznam to řekne a nabídne čtyři ukázkové balíčky. Druh dopravy, který vaše návrhy
používají a pro který není aktivní žádný balíček, je uveden nahoře v seznamu, například **Bez balíčku pravidel:
Tramvaj**, s tlačítkem pro každý dodaný balíček, který pro něj platí. Hlášení **Kontroly nic nenašly.** se pak
týká jen ostatních druhů dopravy.

## Protokol o kontrolách

Seznam ukazuje, co je špatně. Karta **Protokol** nad ním ukazuje každé pravidlo aktivních balíčků, takže
vidíte i to, co vyhovělo a co se zkontrolovat nedalo.

![Protokol o kontrolách pod Inspektorem s vybraným pravidlem](../img/17-check-report.png)

- Souhrn nahoře počítá pravidla, která vyhověla (**Vyhovuje**), pravidla s nálezy (**S nálezy**) a pravidla
  nezkontrolovaná (**Nezkontrolováno**).
- Každý řádek je jedno pravidlo: jeho mez, nejhorší nalezená hodnota a počet nálezů. Má-li kontrola více pravidel,
  například podle rychlosti, je uvedena jako nadpis nad nimi. Fajfka znamená, že pravidlo vyhovělo,
  trojúhelník varování, osmiúhelník chybu a pomlčka nezkontrolované pravidlo.
- Dva rozbalovací seznamy ukážou jen jeden výsledek nebo jeden balíček pravidel. Kliknutí na záhlaví sloupce podle
  něj seřadí, druhé kliknutí pořadí obrátí a třetí vrátí původní.
- Kliknutí na pravidlo (nebo `Enter`) přejde na místo jeho nejhorší hodnoty. Text dole uvádí výsledek, místo,
  parametr balíčku a jeho zdroj, a pokud mez nedává žádný předpis, slova **typická hodnota**.
  U nezkontrolovaného pravidla uvádí důvod: balíček takovou mez nemá, koridor není sestaven, žádná trasa nemá tuto
  rychlost ani kategorii, nebo v projektu není co kontrolovat.
- Po úpravě stojí nad seznamem **Neaktuální** a hodnoty zešednou, dokud je tlačítko
  **Zkontrolovat** vedle nespočítá znovu.
- **Exportovat protokol…** zapíše protokol v jazyce okna: sešit Excelu se souhrnem a listem pro
  každou skupinu kontrol, nebo PDF na stránkách A4. Oba uvádějí projekt, balíčky s jejich otisky a datum,
  ke kterému pravidla platí, a vlastníka a jména osob přebírají z popisového pole první sady výkresů.
  **Zrušit export** zápis zastaví a žádný soubor nezůstane.

Stejný protokol dá i [příkazový řádek](08-command-line-tools.md#check--kontrola-projektu-podle-balíčků-pravidel).

## Kontroly v pohledu a v pásech

- Ve 3D pohledu i v půdorysném pohledu je nález se staničením vyznačen pásem podél příslušného úseku návrhu, v
  barvě své závažnosti. Nález bez staničení je kulatá značka. Když na nález ukážete, přečtete si, co je špatně.
- **Kontroly** v nabídce režimů zobrazení (přejdete na ně i klávesou `V`) ztlumí scénu a ukáže jen značku u každého
  nálezu.
- V režimu úprav končí pásy pod profilem řádkem **Kontroly**: každý nález je barevný úsek ve svém staničení.
  Skryjete ho v nabídce **Pásma ▾** jako kterýkoli jiný pás.

## Objekty: průjezdný průřez a kolize

Některé kontroly se týkají objektů projektu: těch, které umístíte, těch, které vytvoří pravidlo (stožáry trolejového
vedení, návěstidla, nástupiště), a mosty a tunely. Hlavní jsou tyto dvě; další kontrolují nástupiště, přejezdy a volný
prostor vedle koleje, pokud pro ně balíček stanoví meze.

- **Volnost průjezdného průřezu** vede každým objektem u návrhu řezy kolmé ke koleji, na jeho koncích a nejméně
  po metru, s převýšením koleje, a porovná je s obrysem průjezdného průřezu z balíčku. Objekt, který se k obrysu
  přiblíží víc, než dovoluje volnost z balíčku, nebo do něj zasáhne, je nálezem v příslušném úseku staničení.
  Hodnotou nálezu je nejmenší vzdálenost v metrech, uvnitř obrysu záporná. Obsahuje-li balíček rozšíření v
  obloucích, obrys se o ně rozšíří; jinak se použije obrys tak, jak je, a nález to uvádí. Každá část objektu se
  měří vlastním tvarem, takže se například nájezd šikmého přejezdu nehlásí jen kvůli prázdným rohům kvádru,
  který by ho opsal. Zarážedla, zarážky a přejezdová konstrukce mají na koleji stát: kontrolují se jen vůči
  sousedním kolejím.
- **Kolize objektů** najde dva objekty, které se překrývají víc, než dovoluje tolerance kolizí z balíčku.
  Objekty jednoho systému se mezi sebou nekontrolují, stejně jako dva objekty připojené k sobě (stožár a jeho
  základ) ani dvě pole zábradlí se společným sloupkem. Nástupiště, mostovka a ostění tunelu se počítají jako
  těleso vzniklé tažením jejich tvaru podél koleje.

## Kabely

**Zkontrolovat** ověří také kabelové trasy projektu a protokol je uvádí v oddílu **Kabely**: krytí kabelů,
vzdálenost silových kabelů od zabezpečovacích a sdělovacích, vzdálenost kabelů v zemi od osy koleje a od základů,
kabel bez objektu na konci, úsek, který ztratil svou kolej, a úsek v zemi skrz most nebo tunel. Je-li aktivních
balíčků víc, platí nejpřísnější mez a protokol uvede její balíček a zdroj. Chybí-li v balíčku mez pro kabely,
zůstane její řádek mezi nezkontrolovanými. České balíčky ji neuvádějí, proto si meze svého správce zapište do
vlastního balíčku. Nález stojí na svém místě u nejbližšího návrhu. Průběžné kontroly při úpravách kabely
vynechávají: ověří je až další úplné spuštění.

## Průběžné kontroly objektů

Po umístění, posunutí, změně nebo smazání objektu, po použití systému podle pravidla i po umístění nebo změně
stavebního objektu se průběžně zkontroluje úsek, na kterém objekty stály před změnou i po ní.

V seznamu nálezů **Přejít** (nebo `Enter`) u nálezu objektu vybere objekt a 3D pohled k němu přeletí; kolize vybere
první ze svých dvou objektů. V pohledu je takový nález kulatá značka u objektu.
U nálezu odvodnění nebo kabelu vybere trubku, příkop, šachtu nebo kabel a ukáže je.

## Traťová rychlost návrhu

Inspektor návrhu trasy má pole **Traťová rychlost** v km/h. Je-li prázdné, použije se pro každý oblouk rychlost
z balíčku pravidel. Traťová rychlost je rychlost, se kterou počítá každá kontrola návrhu, například nedostatek
převýšení každého oblouku. Musí být větší než 0 a nejvýše 400 km/h. Její nastavení je jedna změna a hned po ní
se návrh průběžně zkontroluje.

## Klávesy

| Klávesa | V seznamu nálezů |
|---|---|
| `F6` | Přesouvá klávesnici mezi oblastmi okna; otevřený seznam nálezů je jednou z nich |
| šipka nahoru, šipka dolů | Pohyb mezi řádky |
| `Enter` | Přejde na nález řádku |
| `Esc` | Vrátí klávesnici pohledu |

---

Předchozí: [Souběžné koleje](16-parallel-tracks.md) · [Obsah](index.md) · Další: [Knihovna a umísťování
objektů](18-library-and-placement.md)
