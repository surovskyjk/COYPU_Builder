# 24. Výkaz výměr a náklady

[Obsah](index.md) · [English](../en/24-quantities-and-cost.md)

Builder návrh měří: délku každé koleje, objemy zemních prací, plochy povrchů, vrstvy kolejového lože, stavební
objekty a umístěné prvky. Každé změřené množství má kód, například `track.length` nebo
`item.catenary_mast_h.count`, a backend je sečte po skupinách. Je-li aktivní ceník, také je ocení v rozpočtu.
Aplikace jen ukazuje čísla backendu: sama žádné množství ani částku nesčítá ani nezaokrouhluje.

Žádný materiál se nepočítá dvakrát: výkop i násyp končí na spodním líci podkladní vrstvy, ornice a každá vrstva
kolejového lože mají vlastní kódy a v místě výhybky se místo kolejnic, pražců a štěrku koleje počítají
kolejnice, pražce a štěrk výhybky.

- **Násyp** a **štěrk** lze měřit dvěma způsoby a vybíráte si vy: viz [Pravidla měření](#pravidla-měření). Dokud
  nic nevyberete, sahá násyp až na původní terén a kolejové lože je objem svého obrysu v řezu i s místem, které
  zabírají pražce. Pod výhybkou a křížením je lože široké jako její
  pražce plus přesah lože podle řezu na obou koncích; lože sousední koleje se znovu nepočítá. Má kód
  `layer.ballast.volume` jako štěrk koleje a patří ke křížení nebo výhybce.
- Počet **pražců, obrubníků a dalších kusů**, který vyplývá z délky, se v každém úseku řezu zaokrouhlí nahoru a
  rozpočet oceňuje celé kusy.

## Nabídka Výměry

Karta **Kontrola** (Review) má nabídky **Výměry ▾** (Quantities) a **Ceník ▾**. **Výměry ▾** obsahují:

| Příkaz | Co dělá |
|---|---|
| **Vypočítat výměry** | Změří návrh aktivní varianty. Během výpočtu příkaz ukazuje **Zrušit** s postupem; stisknutím výpočet zrušíte a předchozí výměry zůstanou. |
| **Tabulka** | Otevře nebo zavře panel výměr. |
| **Pravidla měření…** | Jak se měří násyp a kolejové lože. |
| **Členění WBS…** | Editor členění. |
| **Exportovat výkaz…** | Zapíše výkaz do souboru. |

Tečka na **Výměry ▾** říká, že jsou výměry neaktuální: po posledním výpočtu přišla úprava, krok zpět nebo nový ceník.

**Ceník ▾** vybírá aktivní ceník: **Žádný ceník**, ceník projektu, jeden z dodaných příkladů, nebo **Importovat ceník…**, který
načte ceník ze souboru YAML a učiní jej aktivním.
Výběr ceníku je jeden krok historie, takže výměry také
zastará, a jedno `Ctrl+Z` vrátí předchozí ceník.

## Pravidla měření

**Výměry ▾** › **Pravidla měření…** položí dvě otázky; u každé je malý obrázek vaší odpovědi a objem, který celý projekt má
jedním i druhým způsobem:

- **Od kterého terénu se násyp měří?** *Od původního terénu*, nebo *od terénu po skrývce ornice*. Ornice se
  odstraní, než se násyp sype, takže druhá odpověď je materiál, který skutečně navezete. Sama skrývka se vždy
  počítá zvlášť jako ornice.
- **Počítá se do kolejového lože i prostor pražců?** *Ano, celé lože*, nebo *ne, jen samotné kamenivo*. Odečítá se
  jen ta část pražce, která leží v loži. Objem pražce udává příčný řez (`sleeper_volume`); jinak se vypočte
  z hmotnosti pražce, pro beton s výztuží s 2450 kg/m³ a pro ocel se 7850 kg/m³; jinak, například u dřeva, platí objem
  pražce, který Builder kreslí. Ocelový pražec je dutý a má štěrk i uvnitř, odečítá se proto jen jeho ocel. Dialog
  i Inspektor říkají, který z těch tří objemů platil.

![Dialog Pravidla měření: zvolen terén po skrývce ornice a lože bez pražců, u každé odpovědi objem](../img/24-measuring-rules.png)

**Použít** uloží odpovědi do projektu. Je to úprava jako každá jiná: obě odpovědi jsou dohromady jeden krok
historie a `Ctrl+Z` je vrátí. Koridor zůstane, jak je; výměry zastarají, a je-li panel otevřený, Builder je hned vypočítá znovu. Objemy
v dialogu jsou z posledního výpočtu.

Pravidla stojí na jednom řádku nahoře v panelu výměr a nahoře v tabulce výměr na výkresu. V exportované sestavě je uvádí
list **Pravidla měření**; jakmile zvolíte jiné pravidlo, má každá tabulka výměr navíc poslední sloupec **Měřeno**. Rozpočet oceňuje objemy podle stejných pravidel a porovnání dvou variant podle nich měří obě.
Druhý objem si přečtete, když v panelu na objem najedete ukazatelem. Soubor IFC obsahuje oba objemy kolejového lože, ať zvolíte
cokoli, a pravidlo uvádí slovy. Kubatury v podélném profilu a plocha násypu u příčného řezu jsou vždy od původního terénu.

Lože pod výhybkou vždy obsahuje i prostor výhybkových pražců. Počítáte-li štěrk bez pražců, panel, dialog i sestava uvedou,
kolik ze součtu tato lože tvoří.

### Násyp z více materiálů

Příčný řez může násyp rozdělit na zóny, shora dolů. Každá má kód a každá kromě poslední hloubku pod horní hranou násypu,
což je zemní pláň: spodní líc podkladní vrstvy, a kde žádná není, pláň tělesa. Název a materiál jsou pro čtenáře. V textu řezu ([kapitola 22](22-sections-and-earthworks.md)) stojí pod sklonem násypu:

```yaml
  fill:
    slope: fill_slope
    zones:
      - {code: capping, depth: 0.5 m, title: Aktivní zóna, material: štěrkodrť}
      - {code: core, title: Jádro násypu, material: vhodná zemina}
```

Každá zóna má pak vlastní výměru, `earthworks.fill.capping` a `earthworks.fill.core`, místo `earthworks.fill`, a ceník
může každou ocenit zvlášť. Zóna bez vlastní ceny má cenu `earthworks.fill` a její řádek to říká: rozdělením násypu na zóny
rozpočet nikdy nezlevní. Název (`title`) a materiál (`material`) může mít i vrstva (`areas`) a parametr `sleeper_volume`,
například `0.11 m3`, je objem jednoho pražce.

## Objem tělesa

Klikněte ve 3D pohledu na povrch koridoru ([kapitola 34](34-targets-and-picking.md)), nebo vyberte návrh se
sestaveným koridorem. Inspektor ukáže pod tlačítkem **Další vlastnosti** oddíl **Kubatury**: každou vrstvu, násyp s jeho zónami, výkop a ornici, vždy
s materiálem, objemem podle pravidel měření projektu, objemem podle druhého pravidla a plochou v místě, na které
jste klikli.

![Kubatury úseku řezu v Inspektoru: kolejové lože, násyp se dvěma zónami, výkop a ornice](../img/24-volumes.png)

- **Od** a **Do** vymezují úsek: nejdřív úsek řezu, na který jste klikli, u návrhu celý koridor, a výběr úseku
  v seznamu Inspektoru převezme ten. Napište staničení, nebo ukažte na kolej v pohledu či v podélném profilu a
  stiskněte **Podle kurzoru**.
- **Kopírovat jako tabulku** uloží seznam do schránky; vložte ho do tabulkového programu.
- Čísla platí pro koridor, jak je sestaven. Když je neaktuální, Inspektor to řekne: sestavte ho znovu.

## Panel výměr

**Tabulka** nebo **Vypočítat výměry** otevře panel pod panelem **Vrstvy** (Layers) a levý sloupec se po dobu,
kdy je panel otevřený, rozšíří; s panely přes 3D pohled plave vpravo od karty **Vrstvy**. Panely, které se
otevírají vedle panelů **Vrstvy** a **Inspektor** (knihovna, výměry, připomínky a příčný řez), mají společný
sloupec a žádný nezakrývá jiný. Horní část panelu má lišty, dolní tři karty.

- **Seskupit podle**. Až tři klíče, každý v rozbalovacím seznamu: WBS (všechny úrovně, nebo úroveň 1,
  2 či 3), kolej, úsek staničení, stav, etapa, druh dopravy a kód. **Žádné** seskupování zruší.
- **Filtry.** Štítky stavů, etap a druhů dopravy ponechají jen výměry s danou hodnotou; ze štítků jednoho druhu
  stačí, aby platil kterýkoli, ze štítků různých druhů musí platit všechny. Seznam kolejí ponechá výměry jedné
  koleje.
- **Úseky staničení.** Je-li **Úsek staničení** mezi klíči, ukáže se nad kartami lišta
  zlomových bodů (viz níže).
- **Neaktuální výměry.** Poznámka s čárkovaným okrajem pod lištami upozorňuje na totéž co tečka ve skupině a čísla
  zešednou. **Spočítat znovu** v ní výměry přepočítá.
- **Pravidla.** Další řádek uvádí pravidla měření, kterými se zobrazené objemy řídí.

### Karta Výměry

Strom s jednou úrovní na klíč a kódy pod poslední úrovní. Sloupce jsou **Kód**, **Popis**, **Množství** a
**Jednotka**, a je-li aktivní ceník, také **Jednotková cena** a **Cena**. Kód, který oceňuje více položek
ceníku, má pod sebou řádek pro každou položku. Poslední řádek, **Celkem**, je součet všech výměr, které
projdou filtry, s kódy pod ním. Ceny se ukazují přesně tak, jak je vypočítal backend, v měně ceníku.

Zápatí uvádí počet prvků, které nešlo změřit: například objekt druhu, u kterého se nic neměří, nebo pilíř, pod
kterým není terén. Řádek pod ním uvádí délku každého koridoru v konstrukcích, kde se vrstvy kolejového lože neměří. Bez
terénu se vrstvy změří také; terén potřebují jen zemní práce.

Návrh s řezem, jehož koridor není změřen, má vlastní řádek nad skupinami, ve výstražné barvě: koridor není sestaven,
je neaktuální, nebo některý terén není k dispozici. Jeho vrstvy a zemní práce nejsou v žádném součtu a chybí i
v rozpočtu. Stejný řádek má export do Excelu a PDF i tabulka výměr na výkresu. Sestavte koridor
([kapitola 22](22-sections-and-earthworks.md)); výměry se pak ukážou jako neaktuální a **Vypočítat výměry** je změří.

Pod tabulkou je řádek pro každý návrh, jehož druhá kolej na části chybí nebo leží jinde, než udává řez, s oběma
osovými vzdálenostmi ([kapitola 22](22-sections-and-earthworks.md)). Přečtěte si ho dřív, než objednáte materiál: říká,
zda se kubatury řídí skutečnou kolejí.

### Karta Rozpočet

Rozpočet podle seskupení: mezisoučet každé skupiny s řádky ceníku pod ním, **Oceněno celkem**,
přirážky ceníku (například rezerva v procentech) a **Celkem**. Oddíl **Neoceněno** vypisuje
kódy, které ceník neoceňuje; jejich počet je v názvu karty, například **Rozpočet · neoceněno 2**.

### Karta Porovnání

**Porovnat s** nahoře na kartě vybere jinou variantu projektu; **Žádné** porovnání zruší. Tabulka obsahuje
výměry zobrazené varianty (`A`) a vybrané varianty (`B`), seskupené jako v panelu. Sloupce jsou **Kód**, `A`,
`B`, **Rozdíl** a **Změna**, a je-li aktivní ceník, také **Δ cena**, rozdíl cen B − A. Pod každým kódem jsou
jeho dvojice: objekt a jeho kopie v druhé variantě. **Změna** označuje řádek stejně jako dialog **Porovnat
varianty**: **Přidáno**, je-li jen v B, **Odebráno**, je-li jen v A, **Změněno**, nebo **Beze změny**. Je-li
některá strana neaktuální, uvádí to řádek nad tabulkou; vypočítejte výměry té varianty znovu.

### Úseky staničení

Je-li **Úsek staničení** mezi klíči, lze výměry rozdělit ve staničeních jedné koleje:

- **Úseky na** vybere kolej.
- Napište staničení a stiskněte **Přidat**, nebo stiskněte **U kurzoru** a přidá se staničení, na kterém byl
  kurzor na této koleji naposledy, v podélném profilu nebo v pohledu.
- Každý zlomový bod je štítek se staničením v km; kliknutím na něj bod odeberete.

Délka nebo plocha se dělí v poměru délek úseků, objem po řezech a umístěný objekt připadne úseku, ve kterém
leží, takže součet úseků dává celek. Výměry jiných kolejí jsou ve skupině **Bez staničení**. Zlomové body nejsou
součástí projektu: Builder je pro každý projekt ukládá do vašeho nastavení a do souboru projektu ani do jeho
historie se nedostanou.

### Prázdný panel

- *Otevřete projekt, ukážou se jeho výměry*: není otevřen žádný projekt.
- *Vypočítejte výměry, aby se ukázaly*: aktivní varianta ještě nebyla změřena. Stiskněte **Vypočítat výměry**.
- *Zvolte ceník, ukážou se náklady*, na kartě **Rozpočet**: není aktivní žádný ceník.

## Výběr

Kliknutím na řádek vyberete, co měří: každý prvek dané skupiny a kódu se ve 3D pohledu označí a první z nich se
vybere. Řádek úrovně vybere vše pod sebou a řádek **Celkem** vše, co projde filtry. **Vybrat v pohledu** nastaví
pohled tak, aby byly vidět všechny. Platí to i obráceně: výběr objektu v pohledu zvýrazní každý řádek, který ho
obsahuje; seskupení se nezmění.

## Klávesnice

Panel je oblast fokusu (viz [Klávesnice](11-keyboard.md)): `Tab` a `Shift+Tab` přecházejí mezi lištou seskupení,
filtry a tabulkou, šipkami se pohybujete v tabulce, `Enter` vybere prvky řádku v pohledu a `Esc` vrátí fokus
tam, kde byl před vstupem do panelu. Ovládací prvky skupiny na pásu karet fokus klávesnice nepřebírají.

## Ceníky a WBS

Ceník oceňuje kódy výměr v jedné měně; dodaný příklad je smyšlený a v EUR. Členění stavby (WBS), které používají
klíče WBS, pochází ze šablony WBS použité na projekt; prvky, které šablona nezařadí, se ukazují jako
**Nezařazeno**.

## Editor WBS

**Výměry ▾ › Členění WBS…** otevře WBS projektu jako strom s počtem objektů přiřazených ke každému uzlu.

- **Přidat** přidá uzel vedle vybraného (nebo na nejvyšší úroveň), **Přidat pod** uzel pod něj. Formulář
  pod stromem navrhne nejbližší volný kód; napište název a stiskněte **Vytvořit**.
- **Přejmenovat** (také `F2` nebo dvojklik) změní kód nebo název vybraného uzlu; kódy podřízených uzlů se změní také.
- **Přesun.** Přetáhněte uzel na jiný a zařadí se pod něj, nebo mezi dva a zařadí se vedle nich. Klávesnicí:
  `Alt+šipka nahoru` a `Alt+šipka dolů` ho přesunou na nejbližší volný kód před svým nebo za ním,
  `Alt+šipka vpravo` ho zařadí pod uzel před ním a `Alt+šipka vlevo` vedle jeho rodiče.
- **Smazat** (`Delete`) odstraní uzel i uzly pod ním. Jsou-li k nim přiřazeny objekty, Builder uvede kolik a
  nabídne **Přesunout jeho objekty do**: vyberte uzel a stiskněte **Přesunout a smazat**.
- **Použít šablonu ▾** použije dodaný příklad (smyšlený) nebo soubor šablony WBS: uzly, které
  projekt nemá, se přidají a pravidla šablony zařadí objekty.
- **Přiřadit výběr** přiřadí vybrané objekty (objekty vybraného řádku panelu výměr, nebo
  objekt vybraný v pohledu) vybranému uzlu. Po příkazu **Zrušit přiřazení** je zase řadí pravidla šablony.

Každá z těchto akcí je jeden krok historie: `Ctrl+Z` ji vrátí, i v editoru.

**Inspektor** (Inspector) umístěného objektu, kolejového spojení nebo návrhu má pod tlačítkem **Další vlastnosti** řádek **WBS**: uzel, pod který
objekt patří, a důvod (*přiřazeno zde*, *podle pravidla šablony n*, nebo *žádný uzel*). V seznamu můžete objekt
přiřadit jinému uzlu, nebo zvolit **Podle pravidel šablony**.

## Export sestavy

Příkaz **Exportovat výkaz…** v nabídce **Výměry ▾** nebo pod tabulkou zapíše výměry a rozpočet do souboru:

- **Formát**: **CSV**, jeden soubor se všemi oddíly, nebo **XLSX (Excel)**, jeden sešit s listem pro každý oddíl.
- **Oddíly**: **Souhrn**, **Výměry** po skupinách, **Rozpočet**, **Neoceněno**, **Porovnání**, **Jednotlivé
  výměry** a **Parcely**; na začátku jsou zaškrtnuté výměry po skupinách a rozpočet. Pro **Porovnání** musí
  být vybraná varianta v poli **Porovnat s**.
- **Parcely**: parcely, které protíná půdorys zemních prací, ze zdroje parcel ČÚZK
  ([kapitola 6](06-terrain-and-imagery.md#katastrální-mapa-a-parcely)); bez něj je oddíl prázdný.
- **Seskupit podle** a **Porovnat s** se převezmou z panelu.
- **Soubor**: napište cestu nebo stiskněte **Procházet…**.

Existující soubor se nahradí, jen když to potvrdíte. Po zápisu dialog vypíše soubory a jejich velikosti a
nabídne **Otevřít složku**. Texty sestavy jsou v jazyce aplikace. XLSX potřebuje podporu sešitů v backendu; když
chybí, dialog to uvede a CSV funguje dál.

---

Předchozí: [Měření](23-measure.md) · [Obsah](index.md) · Další: [Výkresy](25-drawings.md)
