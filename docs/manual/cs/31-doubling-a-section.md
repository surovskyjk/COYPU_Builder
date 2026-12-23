# 31. Zdvoukolejnění úseku trati

[Obsah](index.md) · [English](../en/31-doubling-a-section.md)

Tato kapitola je návod. Zdvoukolejní 4,2 km jednokolejné trati: druhá kolej 4 m vedle stávající, kolejová
spojka na každém konci, výhybka s vlečkou, zastávka se dvěma nástupišti, trakční vedení a návěstidla a nový
most vedle stávajícího přes údolí. Práci pak rozdělí do dvou stavebních etap, ocení ji, nakreslí, zkusí druhou
variantu, vypočte jízdy a zkontroluje výsledek. Každý krok jmenuje nástroj aplikace, který jej udělá, v
pořadí, v jakém byste pracovali. Kde aplikace pro krok zatím nástroj nemá, krok to řekne a uvede postup, jakým
jej dělá recept v repozitáři.

Kroky sledují scénář 1 repozitáře, recept, který příkazový řádek backendu sestaví do projektu (viz [Nástroje
backendu pro příkazový řádek](08-command-line-tools.md)). Jeho složka v checkoutu,
`backend/tests/fixtures/scenarios/scenario_1/`, obsahuje recept a README, které uvádí každé staničení níže i
důvod, proč je takové. Staničení jsou absolutní, v metrech, jak je recept píše: 13 200 m je km 13,200 v poli,
které ukazuje kilometry.

## Než začnete

Zapište vstupy scénáře do vlastní složky mimo checkout. Z `<checkout>`:

```powershell
uv run --no-sync --directory backend python -X utf8 ../tools/write_scenario_1_sample.py <složka>
```

Trvá to asi dvě minuty. Zapíše `<složka>/scenario_1/` se souborem jízdy (`.coypu`), terénem, dvěma prvky
knihovny, šablonou WBS, ceníkem a definicí sady výkresů, a `<složka>/scenario_1.coypub`, projekt, který z nich
recept sestaví. Ten můžete kdykoli otevřít a porovnat s ním svou práci. Terén je syntetický: hladká plocha s
údolím hlubokým 12 m pod úsekem 16 500 až 16 900 m, kde stojí mosty. Vše je zde vymyšlené pro návod; pravidla,
ceny a rodiny jsou ukázky, ne normy.

## 1. Projekt a jeho data

1. **New** (Ctrl+N), **From a COYPU run** a zvolte soubor `.coypu` ve složce `<složka>/scenario_1/`. Jízda se
   naimportuje s vlaky a zastávkami, z její trasy se odvodí návrh a ten se otevře v režimu úprav (viz [Začátek
   návrhu](13-starting-a-design.md)). To je stávající kolej, **Track 1**. Souřadnicový systém projektu je
   EPSG:5514.
2. Naimportujte terén: `<složka>/scenario_1/synthetic_ground.xml`, plochu LandXML, s vodorovným systémem
   EPSG:5514 (viz [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md)).
3. Dva prvky receptu, zarážedlo a přístřešek na nástupišti, jsou soubory prvků katalogu (`items/*.yaml`).
   Stiskněte **Import pack…** na kartě **Model** a zvolte složku `<složka>/scenario_1/`: načtou se oba prvky a
   ostatní soubory složky se vynechají (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)).
4. Na kartě **Review** ve skupině **Checks** zvolte ukázkový balík pravidel pro železnici. Jeho limity čtou
   pravidla nástupišť a trakčního vedení v krocích 5 a 6 (viz [Kontroly](17-checks.md)).

## 2. Stávající trať

Stávající kolej je referenční kolejí nové, proto její vlastní vstupy přicházejí první.

1. Vyberte **Track 1** a v Inspectoru nastavte její **Status** na **Existing** (viz [Historie, varianty a
   stavební etapy](14-history-and-variants.md)).
2. Do pole **Line speed** napište **70**. Je to nejvyšší z rychlostí 80, 70 a 60 km/h, při které každý oblouk,
   který druhá kolej sleduje, splní nedostatek převýšení balíku s převýšením, jaké jeho přechodnice dovolí.
3. Dejte obloukům převýšení v Inspectoru, PI po PI (viz [Úprava trasy](12-editing-an-alignment.md)): PI 4 30
   mm, PI 5 5 mm, PI 10 25 mm, PI 11 60 mm a PI 12 65 mm. Ostatní oblouky žádné nepotřebují.
4. Upravte PI 13 a 14 tak, aby každý prvek, který tam druhá kolej sleduje, měl 20 m nebo víc. V Inspectoru
   posuňte PI 13 o 12 mm na západ a 2 mm na jih (jeho **E** a **N**), nastavte poloměr 1 503,3 m, vstupní
   přechodnici klotoidu 40,45 m a výstupní žádnou. PI 14 posuňte o 27 mm na západ a 3 mm na sever, s poloměrem
   526,1 m a klotoidami 41,05 m a 41,85 m. Stávající kolej se posune nejvýš o 10,7 mm.
5. Položte sklon mostu v podélném profilu (viz [Editor podélného profilu a půdorysný
   pohled](15-profile-and-plan-view.md)). Lomy sklonu (VPI) ve staničení 16 381, 16 501, 16 601, 16 681 a 16
   741 m se noří do údolí. Každému v Inspectoru smažte poloměr zakružovacího oblouku, pak každý vyberte a
   stiskněte **Delete**, poslední jako první: lom smazaný jako první by nechal oblouky sousedů překrývat se.
   Lomy v 16 281,45 m a 16 841,50 m se pak spojí jedním přímým sklonem. Dejte každému zakružovací oblouk o
   poloměru 4 000 m.

![Karta Profile pro Track 1 v 16 696 m na mostě: kolejnice nad syntetickým terénem, se zářezem a násypem](../img/31-profile.png)

6. Umístěte stávající most: na kartě **Construct** **Structure…**, rodina *Bridge — bridge_beam_spans_max30*,
   pak klikněte na kolej v 16 640 m a v 16 760 m (viz [Objekty](19-structures.md)). Dejte této mostovce
   dosah 1,975 m směrem ke druhé koleji, aby obě mostovky zůstaly 50 mm od sebe: v Inspectoru v seznamu
   **Structures** stiskněte **Edit** a nastavte `deck_left_m`. Recept také nastaví mostu stav existující.
   **Pro stav mostu aplikace zatím nástroj nemá**; recept jej nastaví krokem `entity.set_status`.

## 3. Druhá kolej

1. S vybranou Track 1 stiskněte na kartě **Construct** **Parallel track…** (viz [Souběžné
   koleje](16-parallel-tracks.md)): **Side** vlevo ve směru jízdy, **Spacing** 4,0 m, **From station** 13 200
   a **To station** 17 400. Oba konce leží v přímé, takže nová kolej začíná i končí bez oblouku, který by bylo
   třeba odsadit. Recept ji pojmenuje **Track 2**; její vlastní staničení běží od 13 200 m do 17 400,111 m a
   stávající zastávka v 15 758 m na ní leží v 15 749,015 m.
2. Příčný řez Track 1 (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)). V **Section regions**
   v Inspectoru udělejte tři úseky: 13 000 až 13 200 m s *heavy_rail_ballasted_single*, 13 200 až 17 400 m s
   *heavy_rail_ballasted_double* a jeho **Other track** nastavenou na Track 2, a 17 400 až 17 600 m opět s
   jednokolejným řezem. Dvoukolejný řez vytvoří zemní práce obou kolejí. Kde je pláň v zářezu vodorovná,
   recept prohlubuje příkop pilovitě, od 0,5 m v každém vrcholu po hloubku v každém dně, úsek po úseku.
   Takovou hodnotu, například hloubku příkopu 0,911 m, napište u úseku pod **Parameter overrides** (viz
   [Vlastní hodnoty úseku](22-sections-and-earthworks.md#vlastní-hodnoty-úseku)).
3. Do **Line speed** Track 2 napište také **70**.

## 4. Výhybky a spojky

Na kartě **Junctions** (viz [Výhybky a křížení](21-junctions.md)):

1. Zvolte rodinu *heavy_rail_crossover_r300_1in9* a klikněte na **Crossover**. Klikněte na Track 1 v 13 300 m,
   pak na Track 2: spojka vede ke stoupajícímu staničení. Druhou umístěte v 17 300 m, ke klesajícímu
   staničení, takže je pravá.
2. Zvolte *heavy_rail_turnout_r300_1in9* a klikněte na **Turnout**. Umístěte ji na Track 2 v 15 400 m, před
   zastávkou, s odbočkou doleva.
3. Vlečka pokračuje z odbočné větve výhybky 250 m, klesá o 0,625 m, má jednokolejný řez a končí u zarážedla.
   **Návrh začínající z větve výhybky zatím žádný nástroj nezaloží**: recept vlečku udělá krokem
   `design.create` se dvěma PI, dvěma VPI a s `continues`, které jmenuje větev. Její zarážedlo je prvek z
   kroku 1.3, umístěný na konec vlečky tlačítkem **Place** knihovny (viz [Knihovna a umísťování
   objektů](18-library-and-placement.md)).

![Obě koleje u kolejové spojky poblíž 13 300 m s otevřenou kartou Junctions](../img/31-crossover.png)

## 5. Zastávka

1. Na kartě **Equip** ve skupině **Systems** klikněte na **Platform ▾** a **Platform** (viz [Systémy podle
   pravidla](20-systems.md)). S pravidlem *example_platform* vyberte 15 678 až 15 838 m na Track 1, vpravo, a
   umístěte **Platform 1**. Pak 15 669,015 až 15 829,015 m na Track 2, vlevo, pro **Platform 2**. Obě jsou
   dlouhé 160 m a mají střed u zastávky.
2. Na každém nástupišti stojí u zastávky přístřešek, 3,7 m od osy koleje a 0,5 m výš: na Track 1 v 15 758 m
   vpravo, na Track 2 v 15 749,015 m vlevo. Umístěte je tlačítkem **Place** knihovny, až bude prvek přístřešku
   v projektu (krok 1.3).

![Zastávka v 15 758 m: Platform 1 a Platform 2 po obou stranách dvou kolejí a stožáry trakčního vedení, s otevřenou kartou Model](../img/31-station.png)

## 6. Systémy

Ve stejné skupině **Systems**:

1. **Catenary** s *example_catenary* na Track 1 od 13 000 do 17 600 m, vpravo, a na Track 2 od 13 200 do 17
   400,111 m, vlevo. Parametr **mast offset** nastavte u obou na 7 m, aby stožáry stály mimo nástupiště.
2. **Signals** s *example_signals* a se dvěma úseky kolejí: Track 1 od 13 000 do 17 600 m a Track 2 od 13 200
   do 17 400,111 m. Pravidlo postaví návěstidlo před hrot každé výhybky pojížděné proti hrotu.

## 7. Nový most

Znovu **Structure…** se stejnou rodinou, na Track 2 od 16 608,837 do 16 789,048 m: úsek stávajícího mostu na
Track 2 a na každém konci o jedno pole 30 m víc. Kliknutí se přichytí na celý metr, takže úsek, který vám dá
aplikace, končí na celých metrech; recept most umístí na milimetr krokem `structure.place` a dá jeho mostovce
dosah 1,975 m směrem ke stávající koleji (`deck_right_m`), parametr z kroku 2.6.

![Obě koleje přes údolí na svých mostech, nový vedle stávajícího](../img/31-bridges.png)

## 8. Koridory

Vyberte Track 1 a klikněte na **Build corridor** (viz [Příčné řezy a zemní
práce](22-sections-and-earthworks.md)); pak vlečku. Sestavte je, až bude každý řez, výhybka a objekt na místě.
Recept sestaví koridor Track 1 jen od 13 000 do 17 600 m, v rozsahu jejích řezů, po 5 m.

## 9. Stavební etapy

Otevřete **Stages…** z řádku **Stage** v Inspectoru (viz [Historie, varianty a stavební
etapy](14-history-and-variants.md)) a tlačítkem **New…** přidejte **Stage 1** a **Stage 2**. Recept také
plánuje Stage 1 od 2027-04-01 do 2027-10-31 a Stage 2 od 2027-11-01 do 2028-06-30. **Plánovaná data etapy
zatím nástroj nemají**: dialog uchovává jméno a pořadí každé etapy. Recept data zadá v kroku `stage.create`.
Pak každému objektu zvolte etapu v jeho Inspectoru: Track 2 a nový most do Stage 1; spojky, výhybku, vlečku,
zarážedlo, nástupiště, přístřešky, trakční vedení a návěstidla do Stage 2.

![Dialog Construction stages se Stage 1 a Stage 2 a počtem objektů návrhu v každé](../img/31-stages.png)

## 10. WBS, ceny a výkresy

1. Na kartě **Review** ve skupině **Quantities** **▾ › Work breakdown…**, pak **Apply template ▾** se souborem
   `example_wbs.yaml` (viz [Výkaz výměr a náklady](24-quantities-and-cost.md)).
2. **Price list › Import price list…** se souborem `prices.yaml`. Ceník se stane aktivním.
3. Na kartě **Drawings** **Import template…** se souborem `drawing_set.yaml`, pak **Generate set…** s touto
   definicí, trasou Track 1 a úsekem 13 000 až 17 600 m (viz [Výkresy](25-drawings.md)). Sada má 26 listů.

## 11. Varianta B

1. Otevřete dialog **Variants** ze stavového řádku a udělejte **New** variantu z Base, jménem **Variant B**, s
   poznámkou *The platforms 200 m towards the bridge, and the new bridge one span longer.*
2. Ve Variant B vyberte nástupiště a změňte jeho úsek v oddílu **Systems** v Inspectoru: 15 878 až 16 038 m na
   Track 1, 15 869,015 až 16 029,015 m na Track 2.
3. Nový most ve Variant B končí v 16 819,048 m. V Inspectoru v seznamu **Structures** u něj
   stiskněte **Edit**, posuňte jeho konec a stiskněte **Apply**. Aplikace přichytává na celé metry, napište tedy
   16 819; přesné staničení nastaví recept krokem `structure.set`.
4. Přepněte zpět na Base. **Compare with** v dialogu Variants vypíše, čím se obě liší.

![Dialog Variants s Base, preferovanou variantou, a s Variant B a její poznámkou](../img/31-variants.png)

## 12. Jízdy

Na kartě **Animate** **Compute runs** s vybranou Track 1, pak s Track 2 (viz [Přehrávání jízdy
vlaku](05-kinematic-playback.md)). Recept dává jízdě po Track 2 vlastní zastávku v 15 749,015 m s pobytem 30
s. **Vlastní zastávky návrhu zatím nástroj nemají**: **Compute runs** bere zastávky projektu. Recept je předá
v kroku `kinematics.compute`.

## 13. Výsledky a kontroly

1. Vypočtěte výměry v každé variantě: **Compute quantities** ve skupině **Quantities**, ve Variant B a pak v
   Base.
2. **Run checks**. Výsledek má čtyři varování, žádnou chybu a žádnou informaci, každé označené jako stav
   stávající trati: její přímé 16,41 m (PI 2 až 3) a 4,54 m (PI 5 až 6) a její oblouk 3,51 m v PI 5, proti 20
   m, a nedostatek převýšení v PI 5, jehož krátké přechodnice vezmou jen 5 mm převýšení. Druhá kolej žádný z
   nich nesleduje.

Karta **History** uvádí každý krok, který jste udělali, každý jako jednu změnu, takže Ctrl+Z projde zpět celým
návodem.

## 14. Exporty

- **IFC ▾ › Export IFC…** na kartě **Model**: varianta Base, bez terénu, ověřený (viz [IFC](26-ifc.md)).
- **Export report…** ve skupině **Quantities**: CSV a XLSX se souhrnem, výměrami, rozpočtem a neoceněnými
  kódy, a CSV s porovnáním, **Compare with** Variant B.
- **Export…** na kartě **Drawings**: sada jako PDF, DXF a SVG.
- **Export BCF…** na kartě **Review**, se zapnutým **Include open check issues** (viz [Připomínky k
  revizi](27-review-topics.md)).
- **Export glTF…** v nabídce **IFC** na kartě **Model**: scéna v barvách aplikace.
- **Track 2 jako LandXML zatím v aplikaci export nemá.** Zapíše ho z uloženého projektu příkazový řádek:
  `uv run --no-sync --directory backend coypu-builder-backend export <projekt> --landxml <soubor> --design <id>`,
  kde `<id>` je id návrhu Track 2.

## Prohlídka

V nabídce režimu zobrazení zvolte vzhled **presentation** a uvidíte zastávku pod sluncem v místě a čase
projektu (viz [Prezentace a výstupy](28-presentation-and-output.md)). Ve VR (viz [Prohlídka ve virtuální
realitě](30-vr-review.md)) zvolte **Walk** na Track 2 u zastávky a skočte na Platform 2, pak dojděte k mostům
a označte nový tlačítkem **Markup**: připomínka jmenuje nový most a v exportu BCF jeho pohled vybírá most
stejným GlobalId, jaké mu dává export IFC.

![Zastávka a obě koleje v prezentačním vzhledu](../img/31-presentation.png)

---

Předchozí: [Prohlídka ve virtuální realitě](30-vr-review.md) · [Obsah](index.md) · Další: [Tramvajová trať
od prázdného projektu](32-a-tram-line.md)
