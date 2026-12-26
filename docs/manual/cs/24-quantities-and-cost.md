# 24. Výkaz výměr a náklady

[Obsah](index.md) · [English](../en/24-quantities-and-cost.md)

Builder návrh měří: délku každé koleje, objemy zemních prací, plochy povrchů, vrstvy kolejového lože, stavební
objekty a umístěné prvky. Každé změřené množství má kód, například `track.length` nebo
`item.catenary_mast_h.count`, a backend je sečte po skupinách. Je-li aktivní ceník, také je ocení v rozpočtu.
Aplikace jen ukazuje čísla backendu: sama žádné množství ani částku nesčítá ani nezaokrouhluje.

Žádný materiál se nepočítá dvakrát: výkop i násyp končí na spodním líci podkladní vrstvy, ornice a každá vrstva
kolejového lože mají vlastní kódy a v místě výhybky se místo kolejnic, pražců a štěrku koleje počítají
kolejnice, pražce a štěrk výhybky.

- **Štěrk** je objem kolejového lože podle jeho obrysu v řezu, takže zahrnuje i místo, které zabírají pražce.
  Pokud váš ceník měří štěrk bez pražců, jejich objem odečtěte. Pod výhybkou a křížením je lože široké jako její
  pražce plus přesah lože podle řezu na obou koncích; lože sousední koleje se znovu nepočítá. Má kód
  `layer.ballast.volume` jako štěrk koleje a patří ke křížení nebo výhybce.
- Počet **pražců, obrubníků a dalších kusů**, který vyplývá z délky, se v každém úseku řezu zaokrouhlí nahoru a
  rozpočet oceňuje celé kusy.

## Skupina Výměry

Karta **Kontrola** (Review) má za skupinou **Připomínky** skupinu **Výměry** (Quantities):

| Ovládací prvek | Co dělá |
|---|---|
| **Ceník** | Vybere aktivní ceník: **Žádný ceník**, ceník projektu, jeden z dodaných příkladů, nebo **Importovat ceník…**, který načte ceník ze souboru YAML a učiní jej aktivním. |
| **Vypočítat výměry** | Změří návrh aktivní varianty. Během výpočtu tlačítko ukazuje **Zrušit** s postupem; stisknutím výpočet zrušíte a předchozí výměry zůstanou. |
| Tečka | Ukáže se, když jsou výměry zastaralé: po posledním výpočtu přišla úprava, krok zpět nebo nový ceník. Její nápověda zní *Výměry jsou zastaralé: vypočítejte je znovu*. |
| **Tabulka** | Otevře nebo zavře panel výměr. |
| **▾** | Nabídka s položkami **Členění WBS…** a **Exportovat…**. |

Ve stylu Sandbox je tlačítko kratší a zní **Vypočítat**. Výběr ceníku je jeden krok historie, takže výměry také
zastará, a jedno `Ctrl+Z` vrátí předchozí ceník.

## Panel výměr

**Tabulka** nebo **Vypočítat výměry** otevře panel pod panelem **Vrstvy** (Layers) a levý sloupec se po dobu,
kdy je panel otevřený, rozšíří; ve stylu **Sandbox** plave vpravo od karty **Vrstvy**. Panely, které se
otevírají vedle panelů **Vrstvy** a **Inspektor** (knihovna, výměry, připomínky a příčný řez), mají společný
sloupec a žádný nezakrývá jiný. Horní část panelu má lišty, dolní tři karty.

- **Seskupit podle**. Až tři klíče, každý v rozbalovacím seznamu: WBS (všechny úrovně, nebo úroveň 1,
  2 či 3), kolej, úsek staničení, stav, etapa, druh dopravy a kód. **Žádné** seskupování zruší.
- **Filtry.** Štítky stavů, etap a druhů dopravy ponechají jen výměry s danou hodnotou; ze štítků jednoho druhu
  stačí, aby platil kterýkoli, ze štítků různých druhů musí platit všechny. Seznam kolejí ponechá výměry jedné
  koleje.
- **Úseky staničení.** Je-li **Úsek staničení** mezi klíči, ukáže se nad kartami lišta
  zlomových bodů (viz níže).
- **Zastaralé výměry.** Řádek pod lištami upozorňuje na totéž co tečka ve skupině.

### Karta Výměry

Strom s jednou úrovní na klíč a kódy pod poslední úrovní. Sloupce jsou **Kód**, **Popis**, **Množství** a
**Jednotka**, a je-li aktivní ceník, také **Jednotková cena** a **Cena**. Kód, který oceňuje více položek
ceníku, má pod sebou řádek pro každou položku. Poslední řádek, **Celkem**, je součet všech výměr, které
projdou filtry, s kódy pod ním. Ceny se ukazují přesně tak, jak je vypočítal backend, v měně ceníku.

Zápatí uvádí počet prvků, které nešlo změřit: například objekt druhu, u kterého se nic neměří, nebo pilíř, pod
kterým není terén.

Návrh s řezem, jehož koridor není změřen, má vlastní řádek nad skupinami, ve výstražné barvě: koridor není sestaven,
je zastaralý, nebo některý terén není k dispozici. Jeho vrstvy a zemní práce nejsou v žádném součtu a chybí i
v rozpočtu. Stejný řádek má export do Excelu a PDF i tabulka výměr na výkresu. Sestavte koridor
([kapitola 22](22-sections-and-earthworks.md)); výměry se pak ukážou jako zastaralé a **Vypočítat výměry** je změří.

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
některá strana zastaralá, uvádí to řádek nad tabulkou; vypočítejte výměry té varianty znovu.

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

Nabídka **▾**, položka **Členění WBS…**, otevře WBS projektu jako strom s počtem objektů přiřazených ke každému uzlu.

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

**Inspektor** (Inspector) umístěného objektu, kolejového spojení nebo návrhu má řádek **WBS**: uzel, pod který
objekt patří, a důvod (*přiřazeno zde*, *podle pravidla šablony n*, nebo *žádný uzel*). V seznamu můžete objekt
přiřadit jinému uzlu, nebo zvolit **Podle pravidel šablony**.

## Export sestavy

Příkaz **Exportovat…** v nabídce **▾** nebo pod tabulkou zapíše výměry a rozpočet do souboru:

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
