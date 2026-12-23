# 35. Balíček české železnice a odkud pocházejí jeho hodnoty

[Obsah](index.md) · [English](../en/35-czech-pack.md)

Aplikace obsahuje jeden katalogový balíček se skutečnými hodnotami: `cz_rail`, příčné řezy, položky, sestavy,
pravidla rozmístění a balíček pravidel pro českou železnici. Každá hodnota v něm uvádí svůj zdroj, český předpis
nebo normu s vydáním a článkem, nebo říká, že ji žádný citovaný zdroj neuvádí. Tato kapitola balíček importuje a
ukazuje, kde aplikace zdroje zobrazuje: u parametru řezu, pod nálezem kontroly a v okně **Pack details…**.

Citované dokumenty nejsou součástí aplikace. Hodnoty byly přečteny z vydání, která balíček uvádí. Než se na
hodnotu spolehnete, ověřte ji podle platného vydání.

## Import přiloženého balíčku

![Dialog Import pack s otevřenou nabídkou Bundled vedle Choose…, ve které je CZ heavy rail (cz_rail)](../img/35-bundled-menu.png)

Aplikace je zatím jen anglicky, proto uvádíme anglické popisky.

1. Stiskněte **Import pack…** (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md#import-balíčku)).
2. Stiskněte **Bundled ▾** vedle **Choose…**. Nabídka uvádí balíčky přiložené k aplikaci podle názvu; když nad
   položku najedete ukazatelem, ukáže její popis.
3. Vyberte **CZ heavy rail (cz_rail)**. Dialog balíček přečte a ukáže jeho souhrn.
4. Zaškrtněte **Make its rule packs active**, aby se `CZ heavy rail` stal balíčkem pravidel pro železnici
   (heavy rail), a stiskněte **Import**.

![Souhrn přiloženého balíčku: 8 řezů, 11 položek, 2 sestavy, 4 pravidla rozmístění a 1 balíček pravidel pro heavy rail, se zaškrtnutým Make its rule packs active](../img/35-bundled-summary.png)

Import je stejný jako import každého balíčku: jeden příkaz, který vrátí **Undo**, a balíček se zkopíruje do
projektu. Soubor `README.md` balíčku uvádí jeho soubory, zdroje hodnot, hodnoty ponechané jako typické a otevřené
body.

## Co balíček obsahuje

| Druh | Co |
|---|---|
| Příčné řezy | jednokolejná trať na čtyřech typech kolejnic a pražců, dvoukolejná na dvou a staniční koleje s nástupištěm 550 mm a 760 mm |
| Položky a sestavy | deska a přístřešek nástupiště, návěsti a návěstidla popsaná níže, základ, stožár, konzola, příčník portálu, věšák a trolejový vodič trakčního vedení |
| Pravidla rozmístění | nástupiště, trakční vedení, hlavní návěstidla a seřaďovací návěstidla |
| Balíček pravidel | meze převýšení, nedostatku převýšení, osové vzdálenosti kolejí, sklonů svahů, pláně a odvodnění, meze pravidel rozmístění a pět evidenčních prostorů jako průjezdné obrysy |

![České rychlostníky, předvěstník, návěsti pro pomalou jízdu, kilometrovník a sklonovník v řadě](../img/35-signs.png)

Návěsti a návěstidla najdete v knihovně ve skupinách **Signs** a **Signals** a hledat je můžete česky: rychlostníky
a předvěstníky, kilometrovníky a hektometrovníky, sklonovníky, vzdálenostní upozorňovadla, tabule před zakázaným
úsekem a pro pískání, označníky a námezníky, návěsti pro elektrický provoz a pro ETCS a tabule ve stanici s názvem,
číslem koleje, sektorem a východem. Návěstidla jsou vjezdové, odjezdové, oddílové, předvěst a opakovací
předvěst, dvě seřaďovací a přejezdník. Každé ukazuje návěsti, které jeho světla dovolují (viz [Návěsti
a návěstidla](18-library-and-placement.md#návěsti-a-návěstidla)); přerušované světlo se kreslí jako stálé.
Pravidlo pro hlavní návěstidla rozmisťuje vjezdové návěstidlo.

Každý jednokolejný řez má v přímé hrany pláně 3,0 m a 3,2 m od osy (celkem 6,20 m) a každý dvoukolejný vnější
hrany 3,2 m od vnějších os. Násyp vyšší než 6 m se láme do mírnějšího sklonu. U jednokolejné trati se příčný
sklon pláně v oblouku a jeho přechodnici obrací dovnitř oblouku.

## Odkud hodnota pochází

Definiční soubor uvádí zdroje svých hodnot v mapě `sources:` (ADR 0030). Klíčem je jméno hodnoty: parametr řezu,
mez balíčku pravidel (`cant.max`, nebo `bands.160.radius.min` pro rychlostní pásmo), průjezdný obrys
(`gauges.ep_2_2_45`), nebo pole položky, sestavy či pravidla rozmístění (`parameters/height`). Záznam je odkaz,
nebo mapa s poznámkou:

```yaml
sources:
  ballast_slope: SŽDC S3 díl X, čl. 44, Obr. 4 to 11
  sleeper_height:
    typical: true
    note: S3 díl V refers to SR 103/3(S), not among the sources
```

`typical: true` označuje hodnotu, kterou žádný citovaný zdroj neuvádí. Klíč, který nejmenuje žádnou hodnotu
souboru, se odmítne i s číslem řádku. Vlastní balíčky mohou zdroje uvádět stejně; soubor bez nich se načte jako
dřív.

## Parametr řezu a jeho zdroj

![Úseky řezu v Inspektoru s otevřenými přepisy parametrů úseku: každý parametr se svým polem, typické hodnoty se štítkem typical a fill_slope se štítkem overridden](../img/35-section-sources.png)

Vyberte návrh, který používá některý řez balíčku. V úsecích řezu v Inspektoru otevřete **Parameter overrides**
úseku:

- Když najedete ukazatelem nad jméno parametru, bublina ukáže jeho zdroj a poznámku.
- Hodnota, kterou žádný citovaný zdroj neuvádí, má malý štítek **typical**.
- Parametr, který úsek přepisuje, má štítek **overridden**. Jeho bublina dál uvádí zdroj vlastní hodnoty řezu,
  takže vidíte, co přepis nahrazuje.

Inspektor umístěné položky nebo sestavy ukazuje zdroje jejích parametrů stejně.

## Nález s pravidlem a zdrojem

![Panel Issues s vybraným nálezem převýšení: pod větou a staničením řádek cant.max a jeho zdroj](../img/35-issue-source.png)

Když je balíček aktivní, každý nález, který překračuje některou jeho mez, uvádí na třetím řádku mez a její zdroj,
například `cant.max · Učební texty pro kurz mistrů tratí (2025) kap. 8.2 …`. Dlouhý odkaz se zkrátí třemi
tečkami; celý i s poznámkou ukáže bublina nálezu. Mez, kterou balíček označuje jako typickou, se čte
**typical value**. Nález průjezdného obrysu uvádí obrys (`gauges.ep_2_2_45`), protože do obrysu objekt zasahuje.

Pravidlo a zdroj jdou s nálezem i do připomínky k revizi: její popis má řádek **Rule:** a **Source:** (viz
[Připomínky k revizi](27-review-topics.md)). Uvádí je i prostředek MCP `coypu://issues`.

## Pack details…

![Pack details balíčku CZ heavy rail: jeho popis, každá mez s hodnotou a zdrojem a průjezdné obrysy podle jména s počtem bodů a zdrojem](../img/35-pack-details.png)

**Pack details…** v nabídce balíčku pravidel skupiny Checks (na kartě **Review**) uvádí aktivní balíček
vybraného režimu: jeho popis, každou mez s hodnotou, jak ji balíček zapisuje, a jejím zdrojem, a každý průjezdný
obrys podle jména s počtem bodů a zdrojem. Seznam je jen ke čtení. **Copy** ho vloží do schránky jako text
oddělený tabulátory, se záhlavím, k vložení do tabulky.

## Průjezdné obrysy

Průjezdné obrysy balíčku jsou pět evidenčních prostorů podle SŽ S11 (EP 2,2 a EP 2,5 nad spodními částmi EP 45 a
GIC3 a EP 3,0), odečtených z kótovaných obrázků jejích příloh. Evidenční prostor je prostor, ve kterém se
překážky evidují, širší než průjezdný průřez. Hrana nástupiště nebo trpasličí návěstidlo v něm stojí, proto je
kontrola obrysu hlásí jako nálezy k posouzení, ne jako chyby k odstranění. Samotný průjezdný průřez v balíčku
není; README ho uvádí mezi otevřenými body.

---

Předchozí: [Cíle řezu a výběr v koridoru](34-targets-and-picking.md) · [Obsah](index.md)
