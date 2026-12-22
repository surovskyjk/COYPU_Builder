# 25. Výkresy

[Obsah](index.md) · [English](../en/25-drawings.md)

Builder kreslí návrh na listy výkresů: situace podél osy, podélný profil s jeho pruhy, příčné řezy, detaily a
schéma. Každý list skládá backend z návrhu a projektu a backend také zapisuje soubory. Aplikace ukazuje listy
přesně tak, jak je backend složil: sama žádnou čáru ani popisek neposune, takže co vidíte na stránce, to je i v
souborech PDF, DXF a SVG.

## Karta Drawings

Karta **Drawings** (výkresy) je poslední kartou pásu karet. Její skupina **Sheets** (listy) obsahuje:

| Ovládací prvek | Co dělá |
|---|---|
| **Sheets** (Ctrl+Shift+P) | Ukáže stránku listů místo 3D pohledu, nebo opět 3D pohled. Dokud je stránka ukázaná, zůstává tlačítko stisknuté. |
| **Generate set…** (vytvořit sadu) | Vytvoří sadu listů s výkresy jedné osy podle definice sady výkresů (viz níže). |
| **New sheet** (nový list) | Přidá prázdný list do sady vybraného listu, se šablonou listu a stylem kresby, které zvolíte. |
| **Export…** | Zapíše vybrané listy, nebo celou sadu, jako soubory PDF, DXF nebo SVG (viz níže). |
| **Import template…** (importovat šablonu) | Načte ze souboru YAML šablonu listu, styl kresby nebo definici sady výkresů. |

## Stránka listů

Dokud je stránka ukázaná, zaujímá místo 3D pohledu: pohled přestane kreslit, jeho klávesy nic nedělají a karty,
které nad ním plavou (popisky podkladové mapy, odečty, panely Output a Measure, legenda režimu Diagnostics a ve
stylu Sandbox karty vedle karet Layers a Inspector), jsou skryté, dokud se pohled nevrátí. Pás karet, panely
Layers a Inspector a stavový řádek zůstávají. Ve stylu Sandbox stránka vyplní okno pod plovoucími kartami a papír
se jim vyhne.

Stránka má čtyři části:

- **Seznam listů** vlevo: každá sada listů se svými listy v pořadí, každý list jako číslo a název. Druhý
  sloupec počítá popisky, které nešlo umístit, a šedá tečka označuje list, který ještě nebyl složen pro
  projekt v současném stavu, například každý list právě vytvořené sady kromě ukázaného. Dvojklik na list, nebo
  Enter na něm, list ukáže. **Sheet menu ▾** (nabídka listu) nad seznamem a klik pravým tlačítkem na řádek
  otevřou nabídku: **New set…** (nová sada), **New sheet…** (nový list), **Rename…** (přejmenovat),
  **Delete…** (smazat), **Move up** (posunout nahoru), **Move down** (posunout dolů) a **Title block…**
  (popisové pole) pro sadu výběru (viz Popisové pole sady níže). Přetažením listu na jiný list se list přesune
  tam. Každá z těchto akcí je jeden krok historie, takže ji Ctrl+Z vrátí.
- **List** uprostřed, na bílém papíře. Kolečko myši přibližuje kolem ukazatele; prostřední tlačítko, nebo
  mezerník s levým tlačítkem, posouvá.
- **Lišta nástrojů** nad listem: **Fit** (Ctrl+0) ukáže celý list, **100 %** jej ukáže v tištěné velikosti a
  **−** a **+** (Ctrl+- a Ctrl+=) oddalují a přibližují. Procento se vztahuje k tištěné velikosti. **Edit sheet ▾**
  list upravuje (viz Úprava listu níže).
- **Pruh zjištění** pod listem: číslo, název a formát papíru listu, popisky, které skladatel nedokázal umístit, a
  zjištění, na která narazil, například výřez, jehož obsah se nevejde.

List ukázaný poprvé se zarovná jako po Fit. Dokud backend list skládá, stránka to říká; list, který už jednou
složil, se ukáže hned. Po úpravě nebo kroku zpět se ukázaný list složí znovu a ostatní listy dostanou tečku,
dokud je neukážete. Ukážete-li jiný list, zatímco se jeden skládá, skládání prvního se zastaví.

Při malém přiblížení se tenké čáry kreslí široké jeden pixel a text menší než asi pixel a půl se vynechá, dokud
nepřiblížíte; soubory vždy obsahují každou čáru a každý text.

## Vytvoření sady

**Generate set…** se ptá na:

- **Drawing set** (sada výkresů): definici listů, které se mají vytvořit. Builder dodává příklad **Example
  drawing set (built-in)** (vestavěná ukázková sada): titulní list, situace podél osy, situace po etapách
  výstavby, podélný profil, příčné řezy, detaily u nástupišť a schéma. Druh listu, pro který návrh nic nemá,
  například etapy, příčné řezy nebo nástupiště, se vynechá. Importované definice jsou označené **imported**
  (importovaná).
- **Alignment** (osa): návrh aktivní varianty. Importovaná osa nemá návrh, dokud jej nezačnete (viz
  [Začátek návrhu](13-starting-a-design.md)).
- **From** a **To** (od, do): úsek v absolutním staničení, v metrech. Vedle každého pole je staničení ve formátu
  projektu. Úsek začíná jako celý návrh a musí v něm ležet.
- **Name** (název): název sady; prázdný použije název, který dává definice.

**Generate** vytvoří sadu jedním krokem historie, pojmenovaným podle sady, a vypíše, na co plán narazil,
například na úsek, kde není známý terén, nebo detail nakreslený v menším měřítku, než žádá definice, protože by se
na list nevešel. Pak se na stránce ukáže první list sady.

Každý list dostane podle číslování definice identifikační číslo, svůj kód, například `D-001`. Kód se ve
variantě použije jednou: když jiná sada varianty už má kódy se stejnou předponou, nová sada pokračuje za
nejvyšším z nich, takže druhá sada profilů má `P-004`, `P-005` a tak dále za `P-001` až `P-003`. Změna kódu
listu na kód, který má jiný list, se odmítne a hlášení kód jmenuje. DXF pojmenuje každé rozvržení kódem jeho
listu.

## Export

**Export…** zapisuje soubory ze složení backendu:

- **Sheets** (listy): listy vybrané v seznamu (Ctrl+klik přidá list, Shift+klik řadu listů), nebo celou sadu
  vybraného listu.
- **Formats** (formáty): PDF (jedna stránka na list), DXF (výkres ve skutečném měřítku s jedním rozvržením na
  list) a SVG (jeden soubor na list). Každý zaškrtnutý formát je jeden export, jeden po druhém.
- **Save to** (uložit do): úplná cesta k souboru. Každý formát dostane svou příponu. Více listů SVG se zapíše
  vedle cesty jako `plan-1.svg`, `plan-2.svg` a tak dále.
- **Replace existing files** (nahradit existující soubory): bez tohoto zaškrtnutí je export, který by soubor
  nahradil, odmítnut a soubor jmenuje.

Během exportu se ukazuje jeho postup a **Cancel** (zrušit) jej zastaví: zrušený export nezapíše žádný soubor a
formáty, které ještě nezačaly, už nezačnou. Po skončení exportů dialog vypíše zapsané soubory a **Open folder**
(otevřít složku) otevře jejich složku ve správci souborů systému.

## Katastr a parcely na půdorysu

Výřez půdorysu může pod návrhem kreslit online mapu a záznamy podkladové mapy. Jeho volby berou ID zdrojů
oddělená čárkami:

- **`base_map_sources`**: zdroje snímků, například katastrální mapa ČÚZK, kreslené v tiskovém rozlišení listu.
  Každý dotaz má nejvýše 4096 pixelů na stranu, takže velký výřez se žádá po částech, a list na ně čeká nejvýše
  60 s. Když služba neodpoví, list se nakreslí bez mapy a jeho pruh problémů uvede `drawing.basemap_unavailable`.
- **`basemap_records`**: zdroje podkladové mapy, například parcely ČÚZK nebo zaměření v DXF, kreslené ve
  vrstvách stylu: `basemap.parcels` pro hranice, `basemap.parcel_numbers` pro čísla a `basemap` pro ostatní
  záznamy.

Mapa a záznamy se kreslí první, takže koleje a koridor leží nad nimi, v PDF, DXF i SVG. Autorství každého
nakresleného zdroje se tiskne podél dolního okraje výřezu.

## Úprava listu

**Edit sheet ▾** (upravit list) na liště nástrojů upravuje zobrazený list:

- **Sheet properties…** (vlastnosti listu) otevře položky popisového pole listu a jeho řádky revizí. Položky,
  které šablona nechává na vás (vlastník, identifikační číslo, schválil, vypracoval, druh dokumentu,
  kontroloval), se upravují; položky, které Builder odvozuje (název, číslo, poslední revize a její datum, sada),
  jsou vedle nich jen ke čtení. **Add revision** (přidat revizi) připojí řádek s dnešním datem a dalším číslem;
  každý řádek nese revizi, datum ve tvaru RRRR-MM-DD, popis a autora a **Remove** (odebrat) jej odstraní.
  Nejnovější řádek je poslední; čte jej tabulka revizí i popisové pole. **Apply** (použít) zapíše list jedním
  krokem historie.
- **Viewport options…** (možnosti výřezu) upravuje jeden výřez listu, vybraný v seznamu: **Scale** (měřítko)
  situace, profilu, příčného řezu nebo detailu, s upozorněním, když 1:N není doporučené měřítko (1, 2 nebo 5
  krát mocnina deseti; hlásí to i zjištění listu a měřítko zůstane); u situace a detailu **Base map**
  (podkladová mapa) pod návrhem a **Context** (okolí: budovy, vegetace, voda); **In the sheet's legend** (v
  legendě listu), vypnuté vynechá obsah výřezu z legendy; a u výřezu poznámek jeho text.
- **Title block of the set…** (popisové pole sady) otevře popisové pole sady zobrazeného listu (viz níže).
- **New viewport → Notes** (nový výřez → poznámky) přidá výřez poznámek do levého dolního rohu listu a otevře
  jeho možnosti.

## Popisové pole sady

**Title block of the set…** (v nabídce seznamu také **Title block…**) vyplní popisové pole jednou pro všechny
listy sady. Vypíše položky, které šablony sady nechávají na vás, každou jednou, a **Date of issue
(YYYY-MM-DD)** (datum vydání), které ukáže list bez řádku revize; identifikační číslo má každý list své a
nevypisuje se. Každá položka ukazuje hodnotu sady. Builder za vás nic nevyplní: položka, kterou necháte
prázdnou, zůstane prázdná. **Apply** (použít) zapíše hodnoty sady jedním krokem historie a každý list sady se s
nimi složí znovu.

Vlastní hodnota listu z **Sheet properties…** má přednost před hodnotou sady; list s prázdnou položkou ukáže
hodnotu sady. Povinná položka, kterou nedává list ani jeho sada, se vypíše v pruhu zjištění a export ji vypíše
pro sadu jednou s počtem listů, kterým chybí. Pruh zjištění listu o ní píše „has no value on this sheet“ (na
tomto listu nemá hodnotu).

## Co list ukazuje

Každý list se drží norem technického kreslení tak, jak říká jeho šablona a styl:

- **Legenda** vypisuje, co výřezy listu kreslí: jeden řádek pro každý stav, každou kreslenou hladinu (vzorek
  jejího pera a její název), každé šrafování (vzorek) a každou značku, v pořadí stylu. Vyplní místo pro legendu
  vedle popisového pole, nebo výřez legendy. Titulní list vytvořené sady vypisuje celou sadu. Rám, popisové pole,
  popisy a značky listu se nevypisují nikdy.
- **Poznámky** jsou výřez s textem: odstavce odděluje prázdný řádek a řádek začínající `- ` nebo `1. ` je
  položka seznamu, jejíž další řádky visí pod jejím textem. Text se zalomí na šířku výřezu. Co se nevejde, se
  utne na řádku a pruh zjištění řekne, kolik řádků se utnulo. Ukázková sada výkresů dává prvním situacím
  poznámky do místa pro poznámky v šabloně.
- **Šrafování** se řídí obsahem: štěrkové lože, konstrukční vrstva, beton, železobeton (mostovka, pilíře a
  opěry mostu), zemina, skála, voda a dřevo, každé svým vzorem, vedle výkopu a násypu.
- **Stavby** se v situaci kreslí jako uzavřené obrysy ve vlastních hladinách, šrafované podle materiálu a
  vypsané v legendě: mostovka, půdorys tunelu nebo hloubeného tunelu, opěrná a protihluková stěna s jejich
  tloušťkou a rám podchodu. Obrys tunelu je čárkovaný, protože leží pod zemí.
- **Styčné čáry** označují, kde se list situace potká s dalším. Čára protne pás koridoru, jeho nejširší řez a
  10 m na každou stranu, a pokračuje jen tak daleko jako její popis, který jmenuje navazující list jeho kódem.
- **Detaily** se kreslí v měřítku definice, když se na list vejdou; detail, který je pro list příliš velký,
  dostane nejbližší menší doporučené měřítko, ve kterém se vejde (1:500 po 1:200), a zjištění sady to řeknou.
- **Značky listu**: středicí značky uprostřed každé strany, síť polí po 50 mm s čísly nahoře a dole a písmeny
  po stranách a značky pro skládání listu na A4 s popisovým polem nahoře. Listy A4 značky skládání nemají.
- **Popisové pole** dává každé položce malý nadpis a její hodnotu. Položka, kterou šablona označí jako povinnou
  a která nemá hodnotu, se vypíše v pruhu zjištění; list se přesto nakreslí. Každá vestavěná šablona tiskne
  kód listu jako identifikační číslo a místo listu v sadě jako **List** (`3/26`). Název příliš dlouhý na jeden
  řádek se zalomí na dva řádky, je-li třeba menším písmem, dříve než se utne.
- **Text a čáry** mají normalizované velikosti: výšky písma 1,8, 2,5, 3,5, 5, 7, 10, 14 a 20 mm, tloušťky čar
  od 0,13 do 2 mm a čárky a mezery úměrné tloušťce čáry (čárkovaná čára 0,5 mm má čárky 6 mm a mezery 1,5 mm).
  Styl s perem mimo řadu se načte s nejbližší tloušťkou a list v tomto stylu to řekne.

PDF obsahuje jednu vrstvu pro každou hladinu kresby, pojmenovanou tak, jak ji jmenuje legenda, a prohlížeč PDF
ji umí ukázat nebo skrýt. Hladina, kterou styl označí jako netisknutou, se na obrazovce ukáže a při tisku
vynechá. Podkladová mapa leží pod vším a tam, kde není žádný snímek, prosvítá papír.

## Šablony a sady výkresů

**Import template…** načte soubor YAML: šablonu listu (papír, rám, popisové pole a jeho položky), styl kresby
(pera, typy čar, velikosti textu) nebo definici sady výkresů. Definice se uloží do projektu a nabízí se v
**Generate set…** a **New sheet**. Když soubor nejde přečíst, hlášení jmenuje řádek a sloupec, kde čtení skončilo.

---

Předchozí: [Výkaz výměr a náklady](24-quantities-and-cost.md) · [Obsah](index.md) · Další: [IFC](26-ifc.md)
