# 31. Zdvoukolejnění úseku trati

[Obsah](index.md) · [English](../en/31-doubling-a-section.md)

V této kapitole krok za krokem zdvoukolejníte 4,2 km jednokolejné trati: přidáte druhou kolej 4 m vedle
stávající, kolejovou spojku na každém konci, výhybku s vlečkou, zastávku se dvěma nástupišti, trakční vedení,
návěstidla a nový most vedle stávajícího přes údolí. Stavbu pak rozdělíte do dvou etap, oceníte ji, vytvoříte
výkresy, vyzkoušíte druhou variantu, vypočtete jízdy a zkontrolujete výsledek. Každý krok uvádí nástroj
aplikace, v pořadí, v jakém byste pracovali. Kde pro krok zatím v aplikaci není nástroj, je to uvedeno i s tím,
jak ho dělá předpis v repozitáři.

Kroky odpovídají scénáři 1 z repozitáře: předpisu, podle kterého příkazový řádek backendu projekt sestaví (viz
[Nástroje backendu pro příkazový řádek](08-command-line-tools.md)). Jeho složka v repozitáři,
`backend/tests/fixtures/scenarios/scenario_1/`, obsahuje předpis a soubor README s důvodem pro každé staničení
uvedené níže. Staničení jsou absolutní, v metrech, stejně jako v předpisu: 13 200 m je km 13,200 v poli, které
ukazuje kilometry.

## Než začnete

Zapište vstupy scénáře do vlastní složky mimo repozitář. Ve složce `<checkout>` spusťte:

```powershell
uv run --no-sync --directory backend python -X utf8 ../tools/write_scenario_1_sample.py <složka>
```

Trvá to asi dvě minuty. Zapíše `<složka>/scenario_1/` se souborem jízdy (`.coypu`), terénem, dvěma položkami
knihovny, šablonou WBS, ceníkem a definicí sady výkresů, a `<složka>/scenario_1.coypub`, projekt, který z nich
sestaví předpis. Ten můžete kdykoli otevřít a porovnat s ním svou práci. Terén je umělý: hladká plocha s údolím
hlubokým 12 m pod úsekem 16 500 až 16 900 m, kde stojí mosty. Vše je zde vymyšlené pro návod; pravidla, ceny a
rodiny jsou ukázky, ne normy.

## 1. Projekt a jeho data

1. Zvolte **Nový**, **Z jízdy COYPU** a soubor `.coypu` ve složce `<složka>/scenario_1/`. Jízda se importuje s
   vlaky a zastaveními, z její trasy se odvodí návrh a ten se otevře v režimu úprav (viz [Začátek
   návrhu](13-starting-a-design.md)). To je stávající kolej, **Track 1**. Souřadnicový systém projektu je
   EPSG:5514.
2. Importujte terén: `<složka>/scenario_1/synthetic_ground.xml`, povrch LandXML, s polohovým systémem EPSG:5514
   (viz [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md)).
3. Dvě položky předpisu, zarážedlo a přístřešek na nástupiště, jsou v souborech položek katalogu
   (`items/*.yaml`). Stiskněte **Importovat balíček…** na kartě **Model** a zvolte složku
   `<složka>/scenario_1/`: načtou se obě položky a ostatní soubory složky se vynechají (viz [Katalogové balíčky
   a pravidla rozmístění](33-catalogue-packs.md)).
4. Na kartě **Kontrola** (Review) ve skupině **Kontroly** zvolte ukázkový balíček pravidel pro
   železnici. Jeho meze používají pravidla nástupišť a trakčního vedení v krocích 5 a 6 (viz
   [Kontroly](17-checks.md)).

## 2. Stávající trať

Stávající kolej je výchozí kolejí pro novou, proto nejdřív doplňte její údaje.

1. Vyberte **Track 1** a v Inspektoru nastavte pole **Stav** na **Stávající** (viz [Historie, varianty a
   stavební etapy](14-history-and-variants.md)).
2. Do pole **Traťová rychlost** napište **70**. Je to nejvyšší z rychlostí 80, 70 a 60 km/h, při které každý
   oblouk sledovaný druhou kolejí vyhoví meznímu nedostatku převýšení z balíčku s převýšením, jaké jeho
   přechodnice dovolí.
3. V Inspektoru zadejte obloukům převýšení, jeden PI po druhém (viz [Úprava trasy](12-editing-an-alignment.md)):
   PI 4 30 mm, PI 5 5 mm, PI 10 25 mm, PI 11 60 mm a PI 12 65 mm. Ostatní oblouky převýšení nepotřebují.
4. Upravte PI 13 a 14 tak, aby každý prvek, který tam druhá kolej sleduje, byl dlouhý alespoň 20 m. V Inspektoru
   posuňte PI 13 o 12 mm na západ a 2 mm na jih (jeho **E** a **N**), nastavte poloměr 1 503,3 m, vstupní
   přechodnici klotoidu 40,45 m a výstupní žádnou. PI 14 posuňte o 27 mm na západ a 3 mm na sever, s poloměrem
   526,1 m a klotoidami 41,05 m a 41,85 m. Stávající kolej se posune nejvýš o 10,7 mm.
5. V podélném profilu upravte sklon na mostě (viz [Editor podélného profilu a půdorysný
   pohled](15-profile-and-plan-view.md)). Lomy sklonu (VPI) ve staničení 16 381, 16 501, 16 601, 16 681 a 16 741
   m klesají do údolí. Každému v Inspektoru smažte poloměr výškového oblouku, pak lomy postupně vyberte a
   stiskněte `Delete`, od posledního k prvnímu: v opačném pořadí by se výškové oblouky sousedních lomů překryly.
   Lomy v 16 281,45 m a 16 841,50 m se pak spojí jedním přímým sklonem. Oběma zadejte výškový oblouk o poloměru
   4 000 m.

![Karta Podélný profil pro Track 1 v 16 696 m na mostě: kolejnice nad umělým terénem, se zářezem a násypem](../img/31-profile.png)

6. Umístěte stávající most: na kartě **Návrh** (Construct) zvolte **Stavební objekt…** a rodinu
   `bridge_beam_spans_max30`, pak klikněte na kolej v 16 640 m a v 16 760 m (viz [Stavební
   objekty](19-structures.md)). Nastavte přesah mostovky směrem ke druhé koleji na 1,975 m, aby mezi oběma
   mostovkami zůstala mezera 50 mm: v Inspektoru v seznamu **Stavební objekty** stiskněte **Upravit** a změňte
   pole **Přesah mostovky vlevo**. Předpis také nastaví mostu stav Stávající. **Pro stav mostu v aplikaci zatím
   není nástroj**; předpis ho nastaví krokem `entity.set_status`.

## 3. Druhá kolej

1. S vybranou Track 1 stiskněte na kartě **Návrh** **Souběžná kolej…** (viz [Souběžné
   koleje](16-parallel-tracks.md)): **Strana** vlevo ve směru jízdy, **Osová vzdálenost** 4,0 m, **Od
   staničení** 13 200 a **Do staničení** 17 400. Oba konce leží v přímé, takže na začátku ani na konci nové
   koleje není oblouk, který by bylo třeba odsadit. Předpis ji pojmenuje **Track 2**; její vlastní staničení je
   od 13 200 m do 17 400,111 m a stávající zastávka v 15 758 m má na ní staničení 15 749,015 m.
2. Zadejte příčné řezy Track 1 (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)). V **Úseky
   řezů** v Inspektoru vytvořte tři úseky: 13 000 až 13 200 m s řezem `heavy_rail_ballasted_single`, 13 200 až
   17 400 m s řezem `heavy_rail_ballasted_double` a s polem **Druhá kolej** nastaveným na Track 2, a 17 400 až
   17 600 m opět s jednokolejným řezem. Dvoukolejný řez zahrnuje zemní práce obou kolejí. Kde je pláň v zářezu
   vodorovná, předpis úsek po úseku mění hloubku příkopu, od 0,5 m v nejvyšších místech dna až po hloubku
   potřebnou v nejnižších, aby z něj voda odtékala. Takovou hodnotu, například hloubku příkopu 0,911 m, napište
   u úseku pod **▸ Přepsané parametry** (viz [Vlastní hodnoty
   úseku](22-sections-and-earthworks.md#vlastní-hodnoty-úseku)).
3. Také Track 2 zadejte **Traťovou rychlost** 70.

## 4. Výhybky a spojky

Na kartě **Výhybky** (Junctions) (viz [Výhybky a křížení](21-junctions.md)):

1. Zvolte rodinu `heavy_rail_crossover_r300_1in9` a klikněte na **Kolejová spojka**. Klikněte na Track 1 v 13
   300 m, pak na Track 2: spojka vede ve směru rostoucího staničení. Druhou umístěte v 17 300 m, ve směru
   klesajícího staničení, takže je pravá.
2. Zvolte `heavy_rail_turnout_r300_1in9` a klikněte na **Výhybka**. Umístěte ji na Track 2 v 15 400 m, před
   zastávkou, s odbočením doleva.
3. Vlečka pokračuje z odbočné větve výhybky 250 m, klesá o 0,625 m, má jednokolejný řez a končí u zarážedla.
   **Nástroj, který by začal návrh na větvi výhybky, v aplikaci zatím není**: předpis vlečku vytvoří krokem
   `design.create` se dvěma PI, dvěma VPI a s údajem `continues`, který určuje větev. Zarážedlo je položka z
   kroku 1.3; umístěte ho na konec vlečky tlačítkem **Umístit** v knihovně (viz [Knihovna a umísťování
   objektů](18-library-and-placement.md)).

![Obě koleje u kolejové spojky poblíž 13 300 m s otevřenou kartou Výhybky](../img/31-crossover.png)

## 5. Zastávka

1. Na kartě **Vybavení** (Equip) ve skupině **Systémy** klikněte na **Nástupiště ▾** a **Nástupiště**
   (viz [Systémy podle pravidla](20-systems.md)). S pravidlem `example_platform` vyberte 15 678 až 15 838 m na
   Track 1, vpravo, a umístěte nástupiště *Platform 1*. Pro *Platform 2* pak vyberte 15 669,015 až 15 829,015 m
   na Track 2, vlevo. Obě jsou dlouhá 160 m a zastávka je v jejich středu.
2. Na každém nástupišti stojí u zastávky přístřešek, 3,7 m od osy koleje a 0,5 m výš: na Track 1 v 15 758 m
   vpravo, na Track 2 v 15 749,015 m vlevo. Umístěte je tlačítkem **Umístit** v knihovně, až bude položka
   přístřešku v projektu (krok 1.3).

![Zastávka v 15 758 m: Platform 1 a Platform 2 po obou stranách dvou kolejí a stožáry trakčního vedení, s otevřenou kartou Model](../img/31-station.png)

## 6. Systémy

Ve stejné skupině **Systémy**:

1. **Trakční vedení** s pravidlem `example_catenary` na Track 1 od 13 000 do 17 600 m, vpravo, a na Track 2 od
   13 200 do 17 400,111 m, vlevo. Parametr **Odsazení stožáru** nastavte u obou na 7 m, aby stožáry stály mimo
   nástupiště.
2. **Návěstidla** s pravidlem `example_signals` a se dvěma úseky kolejí: Track 1 od 13 000 do 17 600 m a Track 2
   od 13 200 do 17 400,111 m. Pravidlo umístí návěstidlo před každou výhybku pojížděnou proti hrotu.

## 7. Nový most

Stejně umístěte nový most: **Stavební objekt…** se stejnou rodinou, na Track 2 od 16 608,837 do 16 789,048 m. To
je úsek stávajícího mostu ve staničení Track 2 a na každém konci o jedno pole 30 m víc. Kliknutí se přichytí na
celý metr, takže most umístěný v aplikaci začíná a končí na celých metrech; předpis ho umístí na milimetr krokem
`structure.place` a nastaví i přesah mostovky směrem ke stávající koleji 1,975 m (`deck_right_m`), podobně jako
v kroku 2.6.

![Obě koleje přes údolí na svých mostech, nový vedle stávajícího](../img/31-bridges.png)

## 8. Koridory

Vyberte Track 1 a klikněte na **Sestavit koridor** (viz [Příčné řezy a zemní
práce](22-sections-and-earthworks.md)); totéž pak udělejte pro vlečku. Koridory sestavte, až budou všechny řezy,
výhybky a objekty na místě. Předpis sestaví koridor Track 1 jen od 13 000 do 17 600 m, v rozsahu jejích řezů, s
krokem 5 m.

## 9. Stavební etapy

Otevřete **Etapy…** z řádku **Etapa** v Inspektoru (viz [Historie, varianty a stavební
etapy](14-history-and-variants.md)) a tlačítkem **Nová…** přidejte *Etapa 1* a *Etapa 2*. V předpisu mají etapy
i termíny: první od 2027-04-01 do 2027-10-31, druhá od 2027-11-01 do 2028-06-30. **Termíny etapy v aplikaci
zatím zadat nelze**: dialog uchovává jen název a pořadí každé etapy. Předpis je zadává v kroku `stage.create`.
Pak každému objektu zvolte etapu v Inspektoru: Track 2 a nový most do Etapy 1; spojky, výhybku, vlečku,
zarážedlo, nástupiště, přístřešky, trakční vedení a návěstidla do Etapy 2.

![Dialog Etapy výstavby se Stage 1 a Stage 2 a počtem objektů návrhu v každé](../img/31-stages.png)

## 10. WBS, ceny a výkresy

1. Na kartě **Kontrola** ve skupině **Výměry** zvolte v nabídce **▾** položku **Členění WBS…**, pak
   **Použít šablonu ▾** se souborem `example_wbs.yaml` (viz [Výkaz výměr a náklady](24-quantities-and-cost.md)).
2. V seznamu **Ceník** zvolte **Importovat ceník…** a soubor `prices.yaml`. Ceník se stane aktivním.
3. Na kartě **Výkresy** (Drawings) použijte **Importovat šablonu…** se souborem `drawing_set.yaml`, pak
   **Vytvořit sadu…** s touto definicí, trasou Track 1 a úsekem 13 000 až 17 600 m (viz
   [Výkresy](25-drawings.md)). Sada má 26 listů.

## 11. Varianta B

1. Otevřete dialog **Varianty** ze stavového řádku, vytvořte kopii varianty *Base* a pojmenujte ji *Variant B*,
   s poznámkou, že nástupiště jsou o 200 m blíž k mostu a nový most je o jedno pole delší.
2. Ve variantě *Variant B* vyberte nástupiště a změňte jejich úseky v oddílu **Systémy** v Inspektoru: 15 878 až
   16 038 m na Track 1, 15 869,015 až 16 029,015 m na Track 2.
3. Nový most ve variantě *Variant B* končí v 16 819,048 m. V Inspektoru v seznamu **Stavební objekty** u něj
   stiskněte **Upravit**, posuňte jeho konec a stiskněte **Použít**. Aplikace zaokrouhluje na celé metry,
   napište tedy 16 819; přesné staničení nastaví předpis krokem `structure.set`.
4. Přepněte zpět na *Base*. **Porovnat s** v dialogu **Varianty** vypíše, čím se obě varianty liší.

![Dialog Varianty s Base, preferovanou variantou, a s Variant B a její poznámkou](../img/31-variants.png)

## 12. Jízdy

Na kartě **Animace** (Animate) stiskněte **Vypočítat jízdy** s vybranou kolejí Track 1 a pak s Track 2 (viz
[Přehrávání jízdy vlaku](05-kinematic-playback.md)). Předpis dává jízdě po Track 2 vlastní zastavení v 15
749,015 m s pobytem 30 s. **Vlastní zastavení návrhu v aplikaci zatím zadat nelze**: **Vypočítat jízdy** používá
zastavení projektu. Předpis je předá v kroku `kinematics.compute`.

## 13. Výsledky a kontroly

1. Vypočtěte výměry v každé variantě: **Vypočítat výměry** ve skupině **Výměry**, ve variantě *Variant B* a
   pak v *Base*.
2. Stiskněte **Spustit kontroly**. Výsledkem jsou čtyři varování, žádná chyba a žádná informace; všechna
   varování se týkají stávající trati: její přímé 16,41 m (PI 2 až 3) a 4,54 m (PI 5 až 6) a oblouk 3,51 m v PI
   5 jsou kratší než 20 m a v PI 5 je překročen nedostatek převýšení, protože krátké přechodnice dovolí jen 5 mm
   převýšení. Druhá kolej žádný z těchto prvků nesleduje.

Karta **Historie** (History) uvádí každý krok, který jste udělali, jako jednu změnu, takže klávesami `Ctrl+Z` se
můžete vrátit celým postupem zpět.

## 14. Exporty

- **IFC ▾ › Exportovat IFC…** na kartě **Model**: varianta *Base*, bez terénu, s ověřením (viz [IFC](26-ifc.md)).
- **Exportovat…** v nabídce **▾** skupiny **Výměry**: CSV a XLSX se souhrnem, výměrami, rozpočtem a
  neoceněnými kódy, a CSV s porovnáním s variantou *Variant B*.
- **Exportovat…** na kartě **Výkresy**: sada jako PDF, DXF a SVG.
- **Exportovat BCF…** na kartě **Kontrola**, se zapnutým **Včetně otevřených vad z kontrol** (viz [Připomínky k
  revizi](27-review-topics.md)).
- **Exportovat glTF…** v nabídce **IFC** na kartě **Model**: scéna v barvách aplikace.
- **Export Track 2 do LandXML v aplikaci zatím není.** Z uloženého projektu ho zapíše příkazový řádek:
  `uv run --no-sync --directory backend coypu-builder-backend export <projekt> --landxml <soubor> --design <id>`,
  kde `<id>` je identifikátor návrhu Track 2.

## Prohlídka

V nabídce režimu zobrazení zvolte vzhled **Prezentační** a uvidíte zastávku ve slunečním světle podle místa a
času projektu (viz [Prezentace a výstupy](28-presentation-and-output.md)). Ve VR (viz [Prohlídka ve virtuální
realitě](30-vr-review.md)) zvolte u zastávky na Track 2 **Chůze** a přeneste se na nástupiště *Platform 2*, pak
dojděte k mostům a nový označte tlačítkem **Poznámka**: připomínka uvede nový most a v exportu BCF na něj odkáže
stejným GlobalId, jaké mu dává export IFC.

![Zastávka a obě koleje v prezentačním vzhledu](../img/31-presentation.png)

---

Předchozí: [Prohlídka ve virtuální realitě](30-vr-review.md) · [Obsah](index.md) · Další: [Tramvajová trať
od prázdného projektu](32-a-tram-line.md)
