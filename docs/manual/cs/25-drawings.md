# 25. Výkresy

[Obsah](index.md) · [English](../en/25-drawings.md)

Builder kreslí návrh na listy výkresů: situace podél trasy, podélný profil s jeho pásy, příčné řezy, detaily a
schéma. Každý list skládá backend z návrhu a projektu a backend také zapisuje soubory. Aplikace ukazuje listy
přesně tak, jak je backend složil: sama žádnou čáru ani popisek neposune, takže co vidíte na stránce, je i v
souborech PDF, DXF, SVG a PNG.

## Karta Výkresy

Karta **Výkresy** (Drawings) je poslední kartou pásu karet. Její skupina **Listy** obsahuje:

| Ovládací prvek | Co dělá |
|---|---|
| **Listy** | Ukáže stránku listů místo 3D pohledu; dalším stisknutím vrátí 3D pohled. Dokud je stránka ukázaná, zůstává tlačítko stisknuté. |
| **Vytvořit sadu…** | Vytvoří sadu listů s výkresy jedné trasy podle definice sady výkresů (viz níže). |
| **Nový list** | Přidá prázdný list do sady vybraného listu, se šablonou listu a stylem kresby, které zvolíte. |
| **Exportovat…** | Zapíše vybrané listy, nebo celou sadu, jako soubory PDF, DXF, SVG nebo PNG (viz níže). |
| **Model jako DXF…** | Zapíše samotný model, ne list, jako DXF ([kapitola 9](09-file-formats.md#model-jako-dxf)). |
| **Importovat šablonu…** | Načte ze souboru YAML šablonu listu, styl kresby nebo definici sady výkresů. |

## Stránka listů

Dokud je stránka ukázaná, zaujímá místo 3D pohledu: pohled se přestane kreslit, jeho klávesy nic nedělají a
karty, které nad ním plavou (popisky podkladové mapy, odečty, panely **Výstup** a **Měření**, legenda režimu
**Diagnostika** a ve stylu **Sandbox** karty vedle karet **Vrstvy** a **Inspektor**), jsou skryté, dokud se
pohled nevrátí. Pás karet, panely **Vrstvy** (Layers) a **Inspektor** (Inspector) a stavový řádek zůstávají. Ve
stylu **Sandbox** stránka vyplní okno pod plovoucími kartami a papír se jim vyhne.

Stránka má čtyři části:

- **Seznam listů** vlevo: každá sada listů se svými listy v pořadí, každý list jako číslo a název. Ikona na
  konci řádku označuje list s popisky, které nešlo umístit (výstraha), nebo list, který ještě nebyl složen podle
  současného stavu projektu (šedé hodiny), například každý list právě vytvořené sady kromě ukázaného; počet je v
  nápovědě ikony. Tažením pravého okraje seznamu změníte jeho šířku. Dvojklik na list, nebo `Enter` na něm, list
  ukáže. **Nabídka listu ▾** nad seznamem a klik pravým tlačítkem na řádek otevřou nabídku: **Nová sada…**,
  **Nový list…**, **Přejmenovat…**, **Smazat…**, **Posunout nahoru**, **Posunout dolů** a **Popisové pole…** pro
  sadu výběru (viz *Popisové pole sady* níže). Přetažením listu na jiný list se list přesune tam. Každá z těchto
  akcí je jeden krok historie, takže ji `Ctrl+Z` vrátí.
- **List** uprostřed, na bílém papíře. Kolečkem myši přibližujete k ukazateli; prostředním tlačítkem nebo
  mezerníkem s levým tlačítkem list posouváte.
- **Lišta nástrojů** nad listem: **Celý** ukáže celý list, **100 %** ho ukáže v tištěné velikosti a **−** a
  **+** oddalují a přibližují. Procento se vztahuje k tištěné velikosti. **Upravit ▾** list upravuje (viz
  *Úprava listu* níže).
- **Pruh nálezů** pod listem: číslo, název a formát papíru listu, popisky, které se nepodařilo umístit, a nálezy
  ze skládání listu, například výřez, jehož obsah se nevejde.

List ukázaný poprvé se zobrazí celý, jako po stisknutí **Celý**. Dokud backend list skládá, stránka to uvádí;
list, který už jednou složil, se ukáže hned. Po úpravě nebo kroku zpět se ukázaný list složí znovu a ostatní
listy dostanou hodiny, dokud je neukážete. Ukážete-li jiný list, zatímco se jeden skládá, skládání prvního se
zastaví.

Při malém přiblížení se tenké čáry kreslí široké jeden pixel a text menší než asi pixel a půl se vynechá, dokud
list nepřiblížíte; soubory vždy obsahují každou čáru a každý text.

## Vytvoření sady

**Vytvořit sadu…** se ptá na:

- **Sada výkresů**: definici listů, které se mají vytvořit. Builder dodává příklad ve dvou jazycích,
  **Ukázková sada výkresů v češtině (vestavěná)** a **Ukázková sada výkresů v angličtině (vestavěná)**; dialog
  začíná sadou v jazyce rozhraní. Obsahuje titulní list, situace podél trasy, situace po etapách výstavby,
  podélný profil, příčné řezy, detaily u nástupišť a schéma. Druh listu, pro který návrh nic nemá, například
  etapy, příčné řezy nebo nástupiště, se vynechá. Importované definice jsou označené *importovaná*.
- **Trasa**: návrh aktivní varianty. Importovaná trasa nemá návrh, dokud ho nezačnete (viz
  [Začátek návrhu](13-starting-a-design.md)).
- **Od** a **Do**: úsek ve staničení, například `13,306` nebo `13306 m` (kapitola 3). Výchozí je celý návrh;
  úsek v něm musí ležet.
- **Název**: název sady; je-li pole prázdné, použije se název z definice.
- **Přidat list s přehledem**: vloží za titulní list přehled: seznam listů sady, údaje o projektu a přehlednou
  situaci, na které je rámeček každého listu situace s jeho číslem. Přehled se sám přizpůsobí, když list
  přejmenujete, přidáte nebo přesunete. Sada s více listy, než se na papír vejde, dostane větší list s
  přehledem. Když sadu vytvoříte znovu, přehled v ní zůstane.

**Vytvořit** vytvoří sadu jedním krokem historie, pojmenovaným podle sady, a vypíše nálezy, například úsek, kde
není známý terén, nebo detail nakreslený v menším měřítku, než žádá definice, protože by se na list nevešel. Pak
se na stránce ukáže první list sady.

Každý list dostane podle pravidel číslování v definici identifikační číslo (kód), například `D-001`. Kód je ve
variantě jedinečný: když jiná sada varianty už má kódy se stejnou předponou, nová sada pokračuje za nejvyšším z
nich, takže druhá sada profilů má `P-004`, `P-005` a tak dále za `P-001` až `P-003`. Změna kódu listu na kód,
který má jiný list, se odmítne a hlášení kód jmenuje. DXF pojmenuje každé rozvržení kódem jeho listu.

## Export

**Exportovat…** zapisuje soubory z listů složených v backendu:

- **Listy**: listy vybrané v seznamu (`Ctrl`+klik přidá list, `Shift`+klik řadu listů), nebo celou sadu
  vybraného listu.
- **Formáty**: PDF (jedna stránka na list), DXF (výkres ve skutečném měřítku s jedním rozvržením na list), SVG a
  PNG (jeden soubor na list). Každý zaškrtnutý formát je samostatný export; provádějí se jeden po druhém. PNG je
  obrázek v rozlišení 150, 300 nebo 600 bodů na palec, které zvolíte vedle; 300 stačí do zprávy, 600 je pro
  tisk. Obrázky sady se kreslí po několika najednou a ukazatel postupu je počítá.
- **Uložit do**: úplná cesta k souboru. Každý formát dostane svou příponu. Více listů SVG nebo PNG se zapíše
  vedle cesty jako `plan-1.svg`, `plan-2.svg` a tak dále.
- **Nahradit stávající soubory**: bez tohoto zaškrtnutí se export, který by přepsal soubor, odmítne a uvede se,
  o který soubor jde.

Během exportu se ukazuje jeho postup a tlačítkem **Zrušit** ho zastavíte: zrušený export nezapíše žádný soubor a
formáty, které ještě nezačaly, už nezačnou. Po skončení exportů dialog vypíše zapsané soubory a **Otevřít
složku** otevře jejich složku ve správci souborů systému.

## Katastr a parcely na situaci

Výřez situace může pod návrhem kreslit snímky, online mapu a záznamy podkladové mapy. Volba **Podkladová mapa
pod návrhem** v dialogu **Možnosti výřezu** kreslí snímky, které projekt obsahuje.

Definice sady výkresů nebo předpis mohou zdroje také vyjmenovat ve dvou volbách, pro které dialog nemá pole.
Hodnotou každé jsou ID zdrojů oddělená čárkami:

- **`base_map_sources`**: zdroje snímků, například katastrální mapa ČÚZK, kreslené v tiskovém rozlišení listu.
  Každý dotaz má nejvýše 4096 pixelů na stranu, takže velký výřez se žádá po částech, a list na ně čeká nejvýše
  60 s. Když služba neodpoví, list se nakreslí bez mapy a jeho pruh nálezů uvede `drawing.basemap_unavailable`.
- **`basemap_records`**: zdroje podkladové mapy, například parcely ČÚZK nebo zaměření v DXF, kreslené v
  hladinách stylu: `basemap.parcels` pro hranice a `basemap.parcel_numbers` pro čísla. Připojený výkres se
  kreslí ve vlastních hladinách: `basemap.dxf.` a název jeho hladiny.

Dialog vypisuje výkresy projektu pod nadpisem **Výkresy pod návrhem**: zaškrtněte výkres, potom hladiny, které
se mají ukázat, barvy (**Jedna šedá** nebo **Vlastní barvy výkresu**) a násobek tloušťky jeho čar.

Mapa a záznamy se kreslí první, takže koleje a koridor leží nad nimi, v PDF, DXF i SVG. Autorství každého
nakresleného zdroje se tiskne podél dolního okraje výřezu.

## Úprava listu

**Upravit ▾** na liště nástrojů upravuje zobrazený list:

- **Vlastnosti listu…** otevře položky popisového pole listu a jeho řádky revizí. Položky, které šablona nechává
  na vás (vlastník, identifikační číslo, schválil, vypracoval, druh dokumentu, kontroloval), se upravují;
  položky, které Builder odvozuje (název, číslo, poslední revize a její datum, sada), jsou vedle nich jen ke
  čtení. **Přidat revizi** připojí řádek s dnešním datem a dalším číslem; každý řádek obsahuje revizi, datum ve
  tvaru RRRR-MM-DD, popis a autora a **Odebrat** ho odstraní. Nejnovější řádek je poslední; přebírá ho tabulka
  revizí i popisové pole. **Použít** zapíše změny jedním krokem historie.
- **Možnosti výřezu…** upravuje jeden výřez listu, vybraný v seznamu (při uspořádávání ten vybraný na listu).
  Levý sloupec určuje pohled:
  - **Druh** výřezu legendy nebo poznámek, který lze změnit na ten druhý (výřez s obsahem modelu svůj druh
    nemění: smažte ho a přidejte jiný);
  - **Trasa**, kterou výřez kreslí, a její rozsah, **Od staničení** a **Do staničení** nebo **Staničení**
    jednoho řezu. **Přizpůsobit rozsah** se objeví, když mezi nálezy listu je, že obsah přesahuje rám, a ukončí
    rozsah tam, kam se obsah ještě vejde;
  - **Natočení** situace nebo detailu: podél osy, sever nahoru, nebo o úhel ve stupních;
  - **Měřítko** 1:N s předvolbami (1:50 až 1:5000, nebo jakékoli jiné), s upozorněním, když 1:N není
    doporučené měřítko (1, 2 nebo 5 krát mocnina deseti; uvádějí to i nálezy listu a měřítko zůstane);
  - **Výškové měřítko** profilu (1:50, 1:100, 1:200 nebo 1:500);
  - a text výřezu poznámek.

  Pravý sloupec určuje obsah:
  - u situace a detailu **Podkladová mapa** pod návrhem a **Okolí**;
  - u tabulky to, co vypisuje, a její sloupce (viz *Tabulky* níže);
  - **V legendě listu**: po vypnutí se obsah výřezu v legendě neuvádí;
  - **Vrstvy** stylu listu (když jsou zaškrtnuté všechny, kreslí se každá), **Stavy**, které se kreslí
    (**Stávající**, **Nový**, **Upravený**, **K odstranění**), a **Etapa**: **Všechny etapy**, **Jen tato
    etapa** nebo **Do této etapy**;
  - a **Skryté popisky**, každý s tlačítkem **Ukázat**, které ho hned zase nakreslí.

  **Použít** pošle jen to, co se změnilo, jako jeden krok historie.
- **Popisové pole sady…** otevře popisové pole sady zobrazeného listu (viz níže).
- **Nový výřez ▸** přidá situaci, profil, příčný řez, detail, legendu, poznámky, tabulku nebo přehlednou
  situaci: natáhněte jeho obdélník na listu (viz níže). Situace nebo profil kreslí celý rozsah vybrané trasy,
  nebo trasy první situace listu; příčný řez nebo detail leží ve středním staničení první situace listu. Nový
  výřez poznámek nebo tabulka otevře své možnosti.
- **Kóta ▸** umístí kótu do výřezu situace (viz níže).
- **Značka ▸** nakreslí obláček revize, odkaz na detail nebo poznámku s odkazovou čarou (viz níže).
- **Uspořádat výřezy a popisky** zapne nebo vypne uspořádávání (viz níže).

### Uspořádání výřezů a popisků

Režim **Uspořádat výřezy a popisky** umožňuje upravovat list přímo na papíře. Je vypnutý, dokud ho nezapnete, a
skončí, když se stránka listů skryje. Dokud je zapnutý, řádek pod listem radí, co kliknutí udělá; list, který
vyplňuje stránku, se kvůli němu trochu zmenší. Posun a přiblížení fungují jako jindy: kolečkem, prostředním
tlačítkem a levým tlačítkem s podrženým mezerníkem.

![Uspořádávání výřezů a popisků na listu situace: vybraný výřez situace, jeho obrys a osm úchytů modře a nápověda u dolního okraje](../img/25-arrange.png)

- **Kliknutí** vybere rám pod ukazatelem (nejdřív ten, který je navrchu) a ukáže jeho obrys a úchyty. **Dvojklik**
  otevře jeho možnosti. **Kliknutí pravým tlačítkem** otevře nabídku s **Možnosti výřezu…** a **Smazat výřez…**.
- **Tažení** rámu jej posune a tažení úchytu změní jeho velikost. Během tažení se hýbe jen obrys: list se
  složí znovu, až tlačítko pustíte. `Esc` tažení zruší a kliknutí bez tažení nic neposune.
- **Přichytávání.** Hrana, kterou přiblížíte na 3 mm k hraně jiného rámu, k rámu listu nebo k popisovému
  poli, se k ní přichytí; jinak se rám posouvá po 5 mm na papíře. S podrženým `Shift` po 1 mm, s `Alt` se
  nepřichytává nic.
- `Delete` výřez po potvrzení odstraní.
- **Nový výřez ▸** uspořádávání zapne: natáhněte obdélník nového výřezu na papíře.

![Možnosti výřezu situace: vlevo pohled s rozsahem v metrech, natočením a měřítkem; vpravo hladiny, stavy, etapa a skryté popisky](../img/25-viewport-options.png)

**Kóty.** Druh zvolte v **Kóta ▸**: **Vodorovná**, **Svislá**, **Rovnoběžná**, **Poloměr**, **Úhel**, **Odsazení
od koleje** nebo **Staničení**. Klikněte na její body ve výřezu situace: jeden u poloměru a staničení, tři u
úhlu (vrchol první), dva u ostatních. Každé kliknutí se přichytí k hlavnímu bodu, vrcholu nebo čáře výkresu do 2
mm (s podrženým `Alt` se nepřichytí) a bod se označí. Bod kóty je svázaný s modelem, a kde vede kolej, s kolejí,
takže se kóta při změně návrhu posune s ní. Po posledním bodu umístěte pohybem ukazatele kótovací čáru a
klikněte. Druh zůstane zvolený pro další kótu; `Esc` ho ukončí. Kliknutím kótu vyberete: `Delete` ji odstraní a
v její nabídce pod pravým tlačítkem je **Text kóty…**, kde `<>` zastupuje hodnotu; prázdný text ukáže jen
hodnotu.

![Rovnoběžná kóta umísťovaná mezi dvěma hlavními body situace: body jsou označené a kótovací čára sleduje ukazatel](../img/25-dimension.png)

**Popisky.** Popisek posunete tažením. List si drží jeho polohu vůči bodu, který popisuje, takže na místě
zůstane i po novém složení listu. Posunutý popisek se kreslí přesně tam, kam jste ho pustili, a ostatní popisky
mu uhnou. Překrývá-li jiný popisek nebo nakreslený prvek, uvede to list mezi nálezy. V nabídce pod pravým
tlačítkem je **Skrýt popisek**, který ho z listu vynechá, a **Obnovit popisek**, který ho vrátí na místo určené
při skládání listu. Skrytý popisek najdete v možnostech výřezu pod **Skryté popisky**, s tlačítkem **Ukázat**;
nepočítá se mezi popisky, které se nepodařilo umístit.

![Tažený popisek na situaci: jeho rámeček sleduje ukazatel, s čárkovanou čarou k bodu, který popisuje](../img/25-label-drag.png)

**Značky.** Značka leží na samotném listu nad výřezy, takže zůstane na místě, i když se výřez posune. Zvolte ji
v **Značka ▸**:

- **Obláček revize**: natáhněte obdélník kolem toho, co revize změnila. V trojúhelníku u obláčku je poslední
  revize listu; v jeho dialogu lze zvolit jinou.
- **Odkaz na detail**, obdélník nebo kružnice: natáhněte ho kolem detailu a pak zvolte list, na kterém je detail
  nakreslen, a výřez na něm. Odkaz zní například `1 / 12`: detail 1 na listu 12. Když se ten list smaže, ukáže
  odkaz otazník a uvedou to i nálezy listu.
- **Poznámka s odkazovou čarou**: stiskněte tlačítko na bodě, ke kterému poznámka patří, táhněte tam, kde má
  stát její text, a napište ho.

Text poznámky nebo odkazu, který by křížil čáru jiné značky, se nakreslí vedle svého místa, nejvýš 23 mm daleko,
i s odkazovou čarou. Popisek staničení, který nemá místo u své rysky, stojí dál a vede k ní odkazová čára.
Popisky listu se značkám vyhýbají. Popisek, pro který jiné volné místo není, zůstane tam, kde byl, a nálezy
listu uvedou, který popisek značku kříží.

Kliknutím značku vyberete. Tažením za obrys posunete celou značku, tažením za text jen text; odkazová čára se
posune s ním. Dvojklikem, nebo příkazem **Upravit značku…** v nabídce pod pravým tlačítkem, otevřete její údaje;
`Delete` ji odstraní.

Každá úprava, posun, změna velikosti, nový nebo smazaný výřez, kóta, značka nebo popisek, je jeden krok historie:
**Zpět** ji vrátí a list se složí jako předtím.

### Tabulky

Výřez s tabulkou vypisuje na list údaje projektu. V jeho možnostech zvolíte, co tabulka obsahuje (pole **Tabulka**):

| Tabulka | Co vypisuje |
|---|---|
| **Prvky trasy** | Přímé, přechodnice a oblouky rozsahu se staničením, délkami, poloměry, převýšením a souřadnicemi |
| **Hlavní body**, **Body nivelety** | Body, kde se prvky stýkají, a body nivelety |
| **Kolejová spojení**, **Stavební objekty**, **Objekty** | Všechny ve variantě, nebo s volbou **Jen na jedné koleji, v rozsahu** jen ty podél koleje |
| **Výměry** | Naposledy vypočítané výměry, sečtené do zvolené úrovně členění WBS; tabulka sama nic nepočítá |
| **Dotčené parcely** | Parcely, kterými prochází koridor, s výměrami |
| **Údaje o projektu**, **Listy sady** | Hodnoty popisového pole a listy sady, jako na listu s přehledem |

**Nadpis** nahradí vlastní nadpis tabulky. Pod **Sloupce** zaškrtněte sloupce, které se mají ukázat, a jejich
pořadí určete tlačítky **Posunout nahoru** a **Posunout dolů**. Tabulka delší než její výřez pokračuje druhým
blokem vedle prvního; když ani to nestačí, její poslední řádek uvede, kolik řádků chybí, a uvedou to i nálezy
listu. Zvětšete výřez, nebo přidejte druhou tabulku s jiným rozsahem.

![List situace s obláčkem revize B a pod ním tabulka prvků trasy](../img/25-table-marks.png)

## Popisové pole sady

**Popisové pole sady…** (v nabídce seznamu také **Popisové pole…**) vyplní popisové pole jednou pro všechny
listy sady. Vypíše položky, které šablony sady nechávají na vás, každou jednou, a **Datum vydání (RRRR-MM-DD)**,
které má list bez řádku revize; identifikační číslo má každý list své, proto tu není. Každá položka ukazuje
hodnotu sady. Builder za vás nic nevyplní: položka, kterou necháte prázdnou, zůstane prázdná. **Použít** zapíše
hodnoty sady jedním krokem historie a každý list sady se s nimi složí znovu.

Vlastní hodnota listu z **Vlastnosti listu…** má přednost před hodnotou sady; list s prázdnou položkou ukáže
hodnotu sady. Povinná položka, kterou nemá vyplněnou list ani jeho sada, se vypíše v pruhu nálezů, s hlášením
*Pole … popisového pole nemá na tomto listu (…) hodnotu*; export ji vypíše pro sadu jednou s počtem listů,
kterým chybí.

## Co list ukazuje

Každý list se řídí zásadami technického kreslení tak, jak je určuje jeho šablona a styl:

- **Legenda** vypisuje, co je ve výřezech listu nakresleno: jeden řádek pro každý stav, každou kreslenou hladinu
  (vzorek jejího pera a její název), každé šrafování (vzorek) a každou značku, v pořadí stylu. Vyplní místo pro
  legendu vedle popisového pole, nebo výřez legendy. Legenda na titulním listu vytvořené sady platí pro celou
  sadu. Rám, popisové pole, popisky a značky listu v legendě nejsou nikdy.
- **Poznámky** jsou výřez s textem: odstavce odděluje prázdný řádek a řádek začínající `- ` nebo `1. ` je
  položka seznamu, jejíž další řádky visí pod jejím textem. Text se zalomí na šířku výřezu. Řádky, které se
  nevejdou, se vynechají a pruh nálezů uvede, kolik jich je. V ukázkové sadě výkresů mají první situace poznámky
  v místě, které pro ně šablona vyhrazuje.
- **Šrafování** se řídí obsahem: štěrkové lože, konstrukční vrstva, beton, železobeton (mostovka, pilíře a
  opěry mostu), zemina, skála, voda a dřevo, každé svým vzorem, vedle výkopu a násypu.
- **Stavební objekty** se v situaci kreslí jako uzavřené obrysy ve vlastních hladinách, šrafované podle materiálu a
  vypsané v legendě: mostovka, půdorys tunelu nebo hloubeného tunelu, opěrná a protihluková stěna s jejich
  tloušťkou a rám podchodu. Obrys tunelu je čárkovaný, protože leží pod zemí.
- **Styčné čáry** označují, kde se list situace potká s dalším. Čára protíná pás koridoru, tedy jeho nejširší
  řez a 10 m na každou stranu, a pokračuje jen tak daleko, kam sahá její popis s kódem navazujícího listu.
- **Detaily** se kreslí v měřítku definice, když se na list vejdou; detail, který je pro list příliš velký,
  dostane nejbližší menší doporučené měřítko, ve kterém se vejde (1:500 po 1:200), a uvedou to nálezy sady.
- **Značky listu**: středicí značky uprostřed každé strany, síť polí po 50 mm s čísly nahoře a dole a písmeny
  po stranách a značky pro skládání listu na A4 s popisovým polem nahoře. Listy A4 značky skládání nemají.
- V popisovém poli (**Popisové pole**) má každá položka malý nadpis a svou hodnotu. Položka, kterou šablona
  označí jako povinnou a která nemá hodnotu, se vypíše v pruhu nálezů; list se přesto nakreslí. Každá vestavěná
  šablona tiskne kód listu jako identifikační číslo a místo listu v sadě jako *List* (`3/26`). Název, který je
  na jeden řádek příliš dlouhý, se zalomí na dva řádky, je-li třeba menším písmem; teprve potom se zkrátí.
- **Text a čáry** mají normalizované velikosti: výšky písma 1,8, 2,5, 3,5, 5, 7, 10, 14 a 20 mm, tloušťky čar
  od 0,13 do 2 mm a čárky a mezery úměrné tloušťce čáry (čárkovaná čára 0,5 mm má čárky 6 mm a mezery 1,5 mm).
  Pero mimo tuto řadu se při načtení stylu nahradí nejbližší tloušťkou a list v tomto stylu to uvede.

PDF obsahuje jednu vrstvu pro každou hladinu kresby, pojmenovanou stejně jako v legendě, a prohlížeč PDF
ji umí ukázat nebo skrýt. Hladina, kterou styl označí jako netisknutou, se na obrazovce ukáže a při tisku
vynechá. Podkladová mapa leží pod vším a tam, kde není žádný snímek, prosvítá papír.

## Šablony a sady výkresů

**Importovat šablonu…** načte soubor YAML: šablonu listu (papír, rám, popisové pole a jeho položky), styl kresby
(pera, typy čar, velikosti textu) nebo definici sady výkresů. Definice se uloží do projektu a nabízí se v
**Vytvořit sadu…** a **Nový list**. Když soubor nejde přečíst, hlášení uvede řádek a sloupec, kde čtení skončilo.

---

Předchozí: [Výkaz výměr a náklady](24-quantities-and-cost.md) · [Obsah](index.md) · Další: [IFC](26-ifc.md)
