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
  **Delete…** (smazat), **Move up** (posunout nahoru) a **Move down** (posunout dolů). Přetažením listu na
  jiný list se list přesune tam. Každá z těchto akcí je jeden krok historie, takže ji Ctrl+Z vrátí.
- **List** uprostřed, na bílém papíře. Kolečko myši přibližuje kolem ukazatele; prostřední tlačítko, nebo
  mezerník s levým tlačítkem, posouvá.
- **Lišta nástrojů** nad listem: **Fit** (Ctrl+0) ukáže celý list, **100 %** jej ukáže v tištěné velikosti a
  **−** a **+** (Ctrl+- a Ctrl+=) oddalují a přibližují. Procento se vztahuje k tištěné velikosti.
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

**Generate** vytvoří sadu jedním krokem historie a vypíše, na co plán narazil, například na úsek, kde není známý
terén. Pak se na stránce ukáže první list sady.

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

## Šablony a sady výkresů

**Import template…** načte soubor YAML: šablonu listu (papír, rám, popisové pole a jeho položky), styl kresby
(pera, typy čar, velikosti textu) nebo definici sady výkresů. Definice se uloží do projektu a nabízí se v
**Generate set…** a **New sheet**. Když soubor nejde přečíst, hlášení jmenuje řádek a sloupec, kde čtení skončilo.

---

Předchozí: [Výkaz výměr a náklady](24-quantities-and-cost.md) · [Obsah](index.md) · Další: [IFC](26-ifc.md)
