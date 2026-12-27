# 24. Výkaz výměr a náklady

[Obsah](index.md) · [English](../en/24-quantities-and-cost.md)

Builder návrh měří: délku každé koleje, objemy zemních prací, plochy povrchů, vrstvy kolejového lože, objekty
a umístěné prvky. Každé změřené množství má kód, například `track.length` nebo `item.catenary_mast_h.count`, a
backend je sečte po skupinách. Je-li aktivní ceník, také je ocení do rozpočtu. Klient jen ukazuje čísla
backendu: sám žádné množství ani částku nesčítá ani nezaokrouhluje.

Žádný materiál se nepočítá dvakrát: výkop i násyp končí na spodním líci podkladní vrstvy, ornice a každá vrstva
kolejového lože mají vlastní kódy a v místě výhybky se místo kolejnic, pražců a štěrku koleje počítají její
vlastní.

- **Štěrk** je objem obrysu lože v řezu, takže zahrnuje i místo, které zabírají pražce. Pokud váš ceník měří štěrk
  bez pražců, jejich objem odečtěte. Pod výhybkou a křížením je lože široké jako její pražce a na obou koncích
  o rozšíření lože z řezu; lože sousední koleje se znovu nepočítá. Má kód `layer.ballast.volume` jako štěrk
  koleje a patří ke křížení nebo výhybce.
- **Pražce, obrubníky a další kusy**, které řez počítá ze své délky, se v každém úseku řezu zaokrouhlí nahoru na
  celé kusy a rozpočet oceňuje celé kusy.

## Skupina Quantities

Karta **Review** má za skupinou **Topics** (připomínky) skupinu **Quantities** (výměry):

| Ovládací prvek | Co dělá |
|---|---|
| **Ceník** | Vybere aktivní ceník: **No price list** (žádný ceník), ceník projektu, jeden z dodaných příkladů, nebo **Import price list…** (importovat ceník), který načte ceník ze souboru YAML a učiní jej aktivním. |
| **Compute quantities** (spočítat výměry) | Změří návrh aktivní varianty. Během výpočtu tlačítko ukazuje **Cancel** (zrušit) s postupem a stisk výpočet zruší; předchozí výměry zůstanou. |
| Tečka | Ukáže se, když jsou výměry zastaralé: po posledním výpočtu přišla úprava, krok zpět nebo nový ceník. Její popisek říká „Quantities are out of date: compute again“ (výměry jsou zastaralé: spočítejte je znovu). |
| **Table** (tabulka) | Otevře nebo zavře panel výměr. |
| **▾** | Nabídka s položkami **Work breakdown…** (editor WBS) a **Export report…** (export sestavy). |

Ve stylu Sandbox je tlačítko kratší a zní **Compute**. Výběr ceníku je jeden krok historie, takže výměry také
zastará, a jedno Ctrl+Z vrátí předchozí ceník.

## Panel výměr

**Table** nebo **Compute quantities** otevře panel pod panelem **Layers** (vrstvy) a levý sloupec se po dobu, kdy
je panel otevřený, rozšíří; ve stylu Sandbox plave vpravo od karty Layers. Panely, které se otevírají vedle
panelů Layers a Inspector (knihovna, výměry, připomínky k revizi a příčný řez), sdílejí svůj sloupec: žádný
nezakrývá jiný. Horní část panelu má lišty, dolní tři karty.

- **Group by** (seskupit podle). Až tři klíče, každý v rozbalovacím seznamu: WBS (všechny úrovně, nebo úroveň 1,
  2 či 3), kolej, úsek staničení, stav, etapa, druh dopravy a kód. **None** (žádný) seskupování ukončí.
- **Filtry.** Štítky stavů, etap a druhů dopravy ponechají jen výměry, které jmenují; štítky jednoho druhu se
  sčítají, štítky různých druhů se navzájem zužují. Seznam kolejí ponechá výměry jedné koleje.
- **Úseky staničení.** Je-li **Station range** (úsek staničení) mezi klíči, ukáže se nad kartami lišta
  zlomových bodů (viz níže).
- **Zastaralé.** Řádek pod lištami opakuje tečku skupiny.

### Karta Quantities

Strom s jednou úrovní na klíč a kódy pod poslední úrovní. Sloupce jsou **Code** (kód), **Description** (popis),
**Quantity** (množství) a **Unit** (jednotka), a je-li aktivní ceník, také **Unit price** (jednotková cena) a
**Amount** (částka). Kód, který oceňuje více položek ceníku, má pod sebou řádek pro každou položku. Poslední
řádek, **Total** (celkem), je součet backendu ze všech výměr, které projdou filtry, s kódy pod ním. Částky se
ukazují přesně tak, jak je backend zapsal, v měně ceníku.

Zápatí počítá prvky, které nešlo změřit: objekt, jehož druh nemá žádnou míru, nebo pilíř, pod kterým není
terén.

Návrh s řezem, jehož koridor není změřen, má vlastní řádek nad skupinami, ve výstražné barvě: koridor není sestaven,
koridor je zastaralý, nebo některý terén není k dispozici. Jeho vrstvy a zemní práce nejsou v žádném součtu a chybí i
v rozpočtu. Stejný řádek má export do Excelu a PDF i tabulka výměr na výkresu. Sestavte koridor
([kapitola 22](22-sections-and-earthworks.md)); výměry se pak ukážou jako zastaralé a **Compute quantities** jej
změří.

### Karta Estimate

Rozpočet podle seskupení: mezisoučet každé skupiny s řádky ceníku pod ním, **Priced total** (oceněno celkem),
přirážky ceníku (například rezerva v procentech) a **Total** (celkem). Oddíl **Unpriced** (neoceněno) vypisuje
kódy, které ceník neoceňuje; jejich počet je v názvu karty, například **Estimate · 2 unpriced**.

### Karta Compare

**Compare with** (porovnat s) nahoře na kartě vybere jinou variantu projektu; **None** porovnání ukončí. Tabulka
má výměry zobrazené varianty (**A**) a vybrané varianty (**B**), seskupené jako v panelu. Sloupce
jsou **Code** (kód), **A**, **B**, **Difference** (rozdíl B − A, jak jej spočítal backend) a **Change** (změna), a
je-li aktivní ceník, také **ΔAmount**, částka B bez částky A. Pod každým kódem jsou jeho dvojice: objekt a jeho
kopie v druhé variantě. **Change** označí řádek tak, jak dialog porovnání označí objekt: **Added** (přidáno), je-li
jen v B, **Removed** (odebráno), je-li jen v A, **Changed** (změněno), nebo **The same** (beze změny). Je-li
některá strana zastaralá, říká to řádek nad tabulkou; spočítejte tu variantu znovu.

### Úseky staničení

Je-li **Station range** mezi klíči, lze výměry rozdělit ve staničeních jedné koleje:

- **Ranges on** (úseky na) vybere kolej.
- Napište staničení a stiskněte **Add** (přidat), nebo stiskněte **At cursor** (u kurzoru) a přidá se
  staničení, na které kurzor naposledy ukázal na té koleji v profilu nebo v pohledu.
- Každý zlomový bod je štítek se staničením v km; jeho stisk bod odebere.

Délka nebo plocha se dělí v poměru délek úseků, objem po řezech a umístěný objekt připadne úseku, ve kterém leží,
takže součet úseků je celek. Výměry jiných kolejí padnou do **No station** (bez staničení). Zlomové body jsou
vaše, ne projektu: Builder je drží pro každý projekt ve vašem nastavení a do souboru projektu ani do jeho
historie se nikdy nedostanou.

### Prázdný panel

- *Open a project to see its quantities*: není otevřen žádný projekt.
- *Compute quantities to see them*: aktivní varianta ještě nebyla změřena. Stiskněte **Compute quantities**.
- *Choose a price list to see costs*, na kartě Estimate: není aktivní žádný ceník.

## Výběr

Klepnutím na řádek vyberete, co měří: každý prvek té skupiny a kódu se ve 3D pohledu označí a první z nich se
vybere. Řádek úrovně vybere vše pod sebou a řádek Total vše, co projde filtry. **Select in view** (vybrat v
pohledu) je všechny zabere do pohledu. Opačně: výběr objektu v pohledu zvýrazní každý řádek, který jej obsahuje;
seskupení zůstane, jak je.

## Klávesnice

Panel je oblast fokusu (viz [Klávesnice](11-keyboard.md)): **Tab** a **Shift+Tab** přecházejí mezi lištou
seskupení, filtry a tabulkou, šipky se pohybují v tabulce, **Enter** na řádku jej vybere v pohledu a **Esc**
vrátí klávesy tam, kde byly, než je panel převzal. Ovládací prvky skupiny fokus klávesnice neberou.

## Ceníky a WBS

Ceník oceňuje kódy výměr v jedné měně; dodaný příklad je smyšlený a v EUR. Členění stavby (WBS), podle kterého
seskupují klíče WBS, pochází ze šablony WBS použité na projekt; prvky, které šablona nezařadí, se ukazují jako
**Unassigned** (nezařazeno).

## Editor WBS

**▾ › Work breakdown…** otevře WBS projektu jako strom s počtem objektů přiřazených ke každému uzlu.

- **Add** (přidat) přidá uzel vedle vybraného (nebo nahoru), **Add under** (přidat pod) uzel pod něj. Formulář
  pod stromem navrhne nejbližší volný kód; napište název a stiskněte **Create** (vytvořit).
- **Rename** (přejmenovat; také F2 nebo dvojklik) změní kód nebo název vybraného uzlu; kódy pod ním se změní s
  ním.
- **Přesun.** Přetáhněte uzel na jiný a zařadí se pod něj, nebo mezi dva a zařadí se vedle nich. Klávesnicí:
  **Alt+šipka nahoru** a **Alt+šipka dolů** jej přesunou na nejbližší volný kód před svým nebo za ním,
  **Alt+šipka vpravo** jej zařadí pod uzel před ním a **Alt+šipka vlevo** vedle jeho rodiče.
- **Delete** (smazat; také klávesa Delete) odstraní uzel a uzly pod ním. Jsou-li k nim přiřazeny objekty, Builder
  řekne kolik a nabídne **Move its objects to** (přesunout jeho objekty do): vyberte uzel a stiskněte **Move and
  delete** (přesunout a smazat).
- **Apply template ▾** (použít šablonu) použije dodaný příklad (smyšlený) nebo soubor šablony WBS: uzly, které
  projekt nemá, se přidají a pravidla šablony zařadí objekty.
- **Assign selection** (přiřadit výběr) přiřadí vybrané objekty (objekty vybraného řádku panelu výměr, nebo
  objekt vybraný v pohledu) vybranému uzlu. **Clear assignment** (zrušit přiřazení) je vrátí pravidlům šablony.

Každá z těchto akcí je jeden krok historie: Ctrl+Z ji vrátí, i v editoru.

**Inspector** umístěného objektu, odbočky nebo návrhu má řádek **WBS**: uzel, pod který objekt patří, a proč
(*assigned here*, přiřazeno zde; *by the template's rule n*, podle pravidla šablony n; nebo *no node*, žádný
uzel). Jeho seznam objekt přiřadí jinému uzlu, nebo **By the template's rules** (podle pravidel šablony).

## Export sestavy

**▾ › Export report…**, nebo **Export report…** pod tabulkou, zapíše výměry a rozpočet do souboru:

- **Format**: **CSV**, jeden soubor se všemi oddíly, nebo **XLSX (Excel)**, jeden sešit s listem pro každý oddíl.
- **Sections** (oddíly): Summary, Quantities, Estimate, Unpriced, Comparison a Records; zpočátku jsou zaškrtnuté
  Quantities a Estimate. Comparison potřebuje variantu vybranou v **Compare with**.
- **Parcels** (parcely): parcely, které protíná půdorys zemních prací, ze zdroje parcel ČÚZK
  ([kapitola 6](06-terrain-and-imagery.md#katastrální-mapa-a-parcely)); bez něj je oddíl prázdný.
- **Group by** a **Compare with** se převezmou z panelu.
- **File** (soubor): napište cestu nebo stiskněte **Browse…** (procházet).

Existující soubor se nahradí, jen když to potvrdíte. Po zápisu dialog vypíše soubory a jejich velikosti a nabídne
**Open folder** (otevřít složku). Popisky sestavy jsou v jazyce aplikace. XLSX potřebuje podporu tabulek v
backendu; bez ní to dialog řekne a CSV funguje dál.

---

Předchozí: [Měření](23-measure.md) · [Obsah](index.md) · Další: [Výkresy](25-drawings.md)
