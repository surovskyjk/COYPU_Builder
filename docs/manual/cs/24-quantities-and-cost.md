# 24. Výkaz výměr a náklady

[Obsah](index.md) · [English](../en/24-quantities-and-cost.md)

Builder návrh měří: délku každé koleje, objemy zemních prací, plochy povrchů, vrstvy kolejového lože, objekty
a umístěné prvky. Každé změřené množství má kód, například `track.length` nebo `item.catenary_mast_h.count`, a
backend je sečte po skupinách. Je-li aktivní ceník, také je ocení do rozpočtu. Klient jen ukazuje čísla
backendu: sám žádné množství ani částku nesčítá ani nezaokrouhluje.

## Skupina Quantities

Karta **Review** má za skupinou **Topics** (připomínky) skupinu **Quantities** (výměry):

| Ovládací prvek | Co dělá |
|---|---|
| **Ceník** | Vybere aktivní ceník: **No price list** (žádný ceník), ceník projektu, jeden z dodaných příkladů, nebo **Import price list…** (importovat ceník), který načte ceník ze souboru YAML a učiní jej aktivním. |
| **Compute quantities** (spočítat výměry) | Změří návrh aktivní varianty. Během výpočtu tlačítko ukazuje **Cancel** (zrušit) s postupem a stisk výpočet zruší; předchozí výměry zůstanou. |
| Tečka | Ukáže se, když jsou výměry zastaralé: po posledním výpočtu přišla úprava, krok zpět nebo nový ceník. Její popisek říká „Quantities are out of date: compute again“ (výměry jsou zastaralé: spočítejte je znovu). |
| **Table** (tabulka) | Otevře nebo zavře panel výměr. |

Ve stylu Sandbox je tlačítko kratší a zní **Compute**. Výběr ceníku je jeden krok historie, takže výměry také
zastará, a jedno Ctrl+Z vrátí předchozí ceník.

## Panel výměr

**Table** nebo **Compute quantities** otevře panel pod panelem **Layers** (vrstvy); ve stylu Sandbox plave vpravo
od karty Layers. Horní část má lišty, dolní dvě karty.

- **Group by** (seskupit podle). Až tři klíče, každý v rozbalovacím seznamu: WBS (všechny úrovně, nebo úroveň 1,
  2 či 3), kolej, úsek staničení, stav, etapa, druh dopravy a kód. **None** (žádný) seskupování ukončí.
- **Filtry.** Štítky stavů, etap a druhů dopravy ponechají jen výměry, které jmenují; štítky jednoho druhu se
  sčítají, štítky různých druhů se navzájem zužují. Seznam kolejí ponechá výměry jedné koleje.
- **Zastaralé.** Řádek pod lištami opakuje tečku skupiny.

### Karta Quantities

Strom s jednou úrovní na klíč a kódy pod poslední úrovní. Sloupce jsou **Code** (kód), **Description** (popis),
**Quantity** (množství) a **Unit** (jednotka), a je-li aktivní ceník, také **Unit price** (jednotková cena) a
**Amount** (částka). Kód, který oceňuje více položek ceníku, má pod sebou řádek pro každou položku. Poslední
řádek, **Total** (celkem), je součet backendu ze všech výměr, které projdou filtry, s kódy pod ním. Částky se
ukazují přesně tak, jak je backend zapsal, v měně ceníku.

Zápatí počítá prvky, které nešlo změřit: objekt, jehož druh nemá žádnou míru, nebo pilíř, pod kterým není
terén.

### Karta Estimate

Rozpočet podle seskupení: mezisoučet každé skupiny s řádky ceníku pod ním, **Priced total** (oceněno celkem),
přirážky ceníku (například rezerva v procentech) a **Total** (celkem). Oddíl **Unpriced** (neoceněno) vypisuje
kódy, které ceník neoceňuje; jejich počet je v názvu karty, například **Estimate · 2 unpriced**.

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

---

Předchozí: [Měření](23-measure.md) · [Obsah](index.md) · Další: [Připomínky k revizi](27-review-topics.md)
