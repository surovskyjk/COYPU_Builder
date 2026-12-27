# 32. Tramvajová trať od prázdného projektu

[Obsah](index.md) · [English](../en/32-a-tram-line.md)

V této kapitole v novém projektu krok za krokem navrhnete tramvajovou trať: dvoukolejnou trať dlouhou 1,165 km
se zastávkou, výhybku do odbočky, která kříží druhou kolej, příčnou ulici, kterou obě koleje kříží, trolejové
vedení, trolejbusovou spojku s trolejemi a obslužnou komunikaci. Potom stavbu rozdělíte do etap, oceníte ji,
vytvoříte výkresy a všechno vyexportujete. Projekt je scénář 2 repozitáře a každá hodnota níže je hodnota
scénáře: souřadnice v EPSG:5514 (S-JTSK / Krovak East North), staničení v metrech. Pravidla, rodiny, příčné řezy
a ceny jsou dodané příklady: zaokrouhlená, vymyšlená čísla k vyzkoušení Builderu, která nepocházejí z žádné
normy.

Scénář je zároveň předpis sestavení projektu (*recipe*), soubor
`backend/tests/fixtures/scenarios/scenario_2/recipe.yaml`, podle kterého příkazový řádek projekt sestaví asi za
minutu (viz [Nástroje backendu pro příkazový řádek](08-command-line-tools.md)). Soubor `README.md` v jeho složce
uvádí důvod každé volby. Pro několik kroků předpisu zatím v aplikaci není nástroj. U každého takového kroku je
to uvedeno i s tím, jak ho dělá předpis; [poslední oddíl](#kroky-bez-nástroje) je shrnuje.

![Půdorys celého území: dvě tramvajové koleje vedoucí od západu k východu jako S, příčná ulice a odbočka, které je kříží blízko západního konce, trolejbusová spojka na severovýchodě a obslužná komunikace na jihu](../img/32-plan.png)

| Návrh | Druh dopravy | Délka (m) | Začátek (E, N) | Konec (E, N) |
|---|---|---|---|---|
| Track 1 | tramvaj | 1165,045 | −745 990,0, −1 025 700,0 | −744 870,0, −1 025 530,0 |
| Track 2 | tramvaj | 1164,804 | −745 989,9, −1 025 697,0 | −744 870,1, −1 025 527,0 |
| Branch | tramvaj | 296,221 | −745 675,3, −1 025 708,4 | −745 605,2, −1 025 429,0 |
| Cross street | trolejbus | 460,000 | −745 659,4, −1 025 805,4 | −745 579,5, −1 025 352,3 |
| Trolleybus link | trolejbus | 622,827 | −745 578,7, −1 025 347,4 | −744 990,0, −1 025 500,0 |
| Service road | obslužná komunikace | 404,948 | −745 659,4, −1 025 805,4 | −745 400,0, −1 026 100,0 |

## Sestavení z předpisu

Hotový projekt dostanete hned, když předpis sestavíte ve složce `backend/`:

```powershell
uv run coypu-builder-backend build tests/fixtures/scenarios/scenario_2/recipe.yaml -o $env:COYPU_DATA/Projects/scenario_2.coypub
```

Terén předpisu pochází ze služby ČÚZK DMR 5G, takže sestavení napoprvé stáhne listy, které území pokrývají;
mezipaměť je uchová pro příští sestavení. Soubory projektu se zapíšou do složky `exports/` vedle projektu.
Otevřete soubor příkazem **Otevřít** a kapitolu můžete sledovat v hotovém projektu.

## Blok 1: projekt a jeho terén

1. Stiskněte **Nový** a zvolte **Ze šablony**, pak `tram` (viz [Začátek návrhu](13-starting-a-design.md)).
   Projekt převezme EPSG:5514 a z tramvajové šablony rozchod, osovou vzdálenost kolejí a výchozí hodnoty
   oblouků.
2. Klikněte na **Importovat…** ve skupině **Import**, zvolte online zdroj ČÚZK DMR 5G a v kroku **Nastavení**
   nastavte **Ořez** na **Ohraničující obdélník**: **Min. E** −746 200, **Min. N** −1 026 300, **Max. E** −744
   650, **Max. N** −1 024 900, s **Limit stahování** 500 MB. Výškový systém je EPSG:5705. Viz [Terén, letecké
   snímky a podélný řez terénem](06-terrain-and-imagery.md).
3. Na kartě **Kontrola** (Review) ve skupině **Kontroly** zvolte ukázkový balíček pravidel pro tramvaj
   (viz [Kontroly](17-checks.md)). Později vyberte trolejbusový návrh a zvolte ukázkový balíček pro trolejbus, a
   pro obslužnou komunikaci její balíček. Pravidla zastávky, trolejového vedení a trolejí čtou své meze z těchto
   balíčků, proto je předpis aktivuje už tady, dřív než cokoli umístí.

Předpis obsahuje také položku zarážedla (`items/buffer_stop_simple.yaml`) a dvě pravidla,
`rules/tram_platform.yaml` a `rules/tram_catenary.yaml`: dodaná pravidla nástupiště a trolejového vedení s
druhem dopravy nastaveným na tramvaj. Předpis importuje každý soubor krokem `catalogue.import`. V aplikaci je
zkopírujte do vlastní složky jako balíček, položku do její podsložky `items` a obě pravidla do podsložky
`layouts`, a načtěte ji příkazem **Importovat balíček…** (viz [Katalogové balíčky a pravidla
rozmístění](33-catalogue-packs.md)).

## Blok 2: tramvajová trať

1. Na kartě **Návrh** (Construct) stiskněte **Nakreslit návrh** a klikněte v půdorysu na čtyři body koleje Track 1, od
   západu k východu: (−745 990, −1 025 700), (−745 380, −1 025 720), (−745 080, −1 025 540) a
   (−744 870, −1 025 530). Stiskněte `Enter` a v Inspektoru pojmenujte návrh `Track 1`.
2. V režimu úprav vyberte postupně oba vrcholy PI a nastavte jeho **Poloměr** na 200 m a každou přechodnici na
   klotoidu 20 m (viz [Úprava trasy](12-editing-an-alignment.md)). S poloměrem 100 m ze šablony by oblouk
   potřeboval rozšíření rozchodu, na které jsou přechodnice 10 m příliš krátké, a souběžnou kolej by tam nešlo
   vytvořit.
3. Na kartě **Podélný profil** (Profile) nastavte výšku prvního bodu VPI na 180,096 m a druhého na 178,935 m
   (viz [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)): jeden sklon, na každém
   konci 1,2 m nad terénem.
4. Stiskněte **Souběžná kolej…**, zvolte levou stranu, ponechte 3,0 m ze šablony a stiskněte **Přidat**. Novou
   kolej pojmenujte `Track 2` (viz [Souběžné koleje](16-parallel-tracks.md)).
5. V oddílu **Úseky řezů** v Inspektoru u každé koleje dejte úseku od 0 do 900 m řez
   `tram_embedded` a zbytku `tram_grass`: **Přidat úsek**, pak **Rozdělit u kurzoru** na 900 m (viz
   [Příčné řezy a zemní práce](22-sections-and-earthworks.md)).

## Blok 3: příčná ulice

Příčná ulice je trolejbusový návrh z (−745 659,411, −1 025 805,360) do (−745 579,533, −1 025 352,348), dlouhý
460 m, který kříží tramvajovou trať pod úhlem 81,9°. Její niveleta vede od 179,893 m do 179,414 m a její řez je
`trolleybus_road`.

**Bez nástroje:** **Nakreslit návrh** kreslí návrh podle šablony projektu, tady tramvajový. Trolejbusový návrh v
tramvajovém projektu nakreslit nelze. Předpis ho vytvoří krokem `design.create_from_points` s
`template: trolleybus`.

Tam, kde každá kolej kříží ulici, umístěte křížení s ulicí: na kartě **Výhybky** (Junctions) zvolte
`tram_street_crossing`, klikněte na **Křížení** a umístěte ho na kolej Track 1 v 347 m s příčnou ulicí jako
druhou kolejí, potom na kolej Track 2 v 347 m (viz [Výhybky a křížení](21-junctions.md)). Každé převádí
kolejnice své koleje přes 7,0 m širokou vozovku ulice, 3,535 m na každou stranu od křížení pod úhlem 81,9°.
Pás ulice je ve 3D pohledu přerušen tam, kde leží kolejnice, podél ulice 1,269 m na každou stranu od každého
křížení. Přerušení bližší než 1 m se spojí, takže zde mají obě koleje jedno společné. Je vykresleno jako
zpevněný panel ve výšce temene kolejnice, takže kolejnice jsou vidět přes celou ulici. Křížení s ulicí nemá
výhybku ani srdcovku, a kontrola vzdálenosti spojení ho proto vynechává; chybou je jen tehdy, když se na své
koleji překrývá s jiným spojením. Dvě ulice, které se kříží navzájem, spojení mít nemohou: hlavní kolej této
rodiny musí být tramvajová, takže komunikaci odmítne s chybou `junction.mode_mismatch`.

![Křížení s ulicí zblízka: koleje Track 1 a Track 2 křížící příčnou ulici, jejich kolejnice nad zpevněným panelem v místě, kde je pás ulice přerušen](../img/32-crossing.png)

## Blok 4: odbočení do ulice

1. Na kartě **Výhybky** zvolte `tram_turnout_r50_1in5`, klikněte na **Výhybka** a umístěte výhybku na kolej
   Track 1 v 300 m, s odbočnou větví vlevo, ve směru rostoucího staničení (viz [Výhybky a
   křížení](21-junctions.md)). Její odbočná větev je kolej dlouhá 14,968 m, kterou výhybka vytvoří.
2. Odbočka navazuje na konec větve: přímá 0,5 m, oblouk R 30 m stáčející se k severu a přímá až ke konci 12 m
   západně od příčné ulice, celkem 296,221 m. Její niveleta vede od výšky konce větve do 179,506 m v 296 m.
   **Bez nástroje:** aplikace nemá příkaz, který by začal návrh na konci větve. Předpis používá
   `design.create` s jeho body PI a VPI a s `continues: {leg: $turnout#2, end: end}`, který odbočku k větvi připojí.
3. Zvolte `tram_branch_crossing`, klikněte na **Křížení** a umístěte křížení tam, kde odbočka kříží kolej Track
   2, v jejím staničení 318 m. Obě koleje se kříží pod úhlem 18,3°, tedy v rozsahu rodiny 15° až 90°.
4. Přiřaďte odbočce řez `tram_embedded` a na její konec umístěte zarážedlo příkazem **Umístit** v knihovně (viz
   [Knihovna a umísťování objektů](18-library-and-placement.md)): v 296,220701 m, mikrometr před koncem, protože
   staničení musí ležet uvnitř návrhu.

![Odbočení shora: výhybka na koleji Track 1, její větev a odbočka stáčející se k severu přes kolej Track 2 křížením, vedle příčné ulice, a stožáry trolejového vedení](../img/32-junction.png)

## Blok 5: zastávka

Na kartě **Vybavení** (Equip) ve skupině **Systémy** zvolte **Nástupiště ▾** a **Nástupiště** a
vyberte pravidlo `tram_platform` (viz [Systémy podle pravidla](20-systems.md)). Vyberte úsek 760 až 820 m na
koleji Track 1, zvolte pravou stranu a stiskněte **Umístit**. Totéž udělejte na koleji Track 2 s levou stranou.
Každé nástupiště je dlouhé 60 m, na vnější straně své koleje.

## Blok 6: trolejové vedení

Klikněte na **Trakční vedení**, zvolte pravidlo `tram_catenary` a nastavte jeho parametr **Odsazení stožáru** na
6 m, aby stožáry stály za nástupišti. Přidejte mu na koleji Track 1 dva úseky, 0 až 300 m a 380 až 1165 m,
vpravo. Druhé vedení umístěte na koleji Track 2, 0 až 290 m a 380 až 1164 m, vlevo, a třetí na odbočce, 40 až
290 m, vlevo. Odbočení a příčná ulice jsou vynechány, takže žádný stožár nestojí mezi kolejemi spojení ani v
ulici.

![Zastávka na 790 m od jihu: dvě nástupiště na vnějších stranách kolejí a za nimi stožáry trolejového vedení](../img/32-stop.png)

## Blok 7: trolejbusová spojka

Spojka je trolejbusový návrh z bodu 5 m za koncem příčné ulice do (−744 990, −1 025 500), přes (−745 280, −1 025
352,348): jeden oblouk R 150 m s klotoidami 30 m. Její niveleta vede od 179,408 m do 179,016 m a její řez je
`trolleybus_road`. Začíná pod úhlem 80° k ulici, ne v jejím prodloužení, protože kontrola osové vzdálenosti
porovnává návrhy téhož druhu dopravy.

**Bez nástroje:** stejně jako příčnou ulici ji předpis vytvoří krokem `design.create_from_points`
s `template: trolleybus`. V aplikaci se pak poloměr a přechodnice nastaví jako v bloku 2.

Obslužnou komunikaci i trolejbusovou ulici ukazuje 3D pohled jako šedý pás vozovky bez kolejnic, tak široký
jako vozovka v jejím řezu. Ulice bez řezu a importovaná ulice mají vozovku podle řezu svého druhu dopravy:
podle řezu projektu, a když v něm žádný není, podle dodaného příkladu, tady `trolleybus_road`. Pevná šířka,
7,0 m u trolejbusové ulice a 6,0 m u obslužné komunikace, platí jen tam, kde žádný řez pro daný druh dopravy
neoznačuje okraje vozovky. Jakmile sestavíte koridor ulice, nahradí pás povrchy koridoru. Ulice mají v panelu
**Vrstvy** (Layers) vlastní vrstvu **Komunikace**, takže je můžete skrýt odděleně od kolejí.

Klikněte na **Trolejbus**, zvolte pravidlo `example_trolleybus` a vyberte úsek od 10 m do konce spojky,
vlevo. S poloměrem R 50 m ze šablony by rozpětí trolejí byla menší než 10 m, které pravidlo vyžaduje.

## Blok 8: obslužná komunikace

Obslužná komunikace vede od začátku příčné ulice na jih k okraji území, (−745 400, −1 026 100), s jedním
obloukem R 100 m, klotoidami 20 m a niveletou od 179,893 m do 179,925 m. Její řez je `trolleybus_road` s
parametrem `lane_width` 2,25 m jen pro tento úsek: jedna vozovka 4,5 m.

**Bez nástroje:** v tramvajovém projektu nelze nakreslit ani návrh obslužné komunikace. Předpis používá
`design.create` s `mode: road_service`, jejím bodem PI a body VPI. Šířku pruhu v aplikaci nastavit lze: u úseku
pod **▸ Přepsané parametry** napište pro `lane_width` hodnotu `2.25 m` (viz [Vlastní hodnoty
úseku](22-sections-and-earthworks.md#vlastní-hodnoty-úseku)).

## Koridory

Vyberte postupně každý návrh a klikněte na **Sestavit koridor** (viz [Příčné řezy a zemní
práce](22-sections-and-earthworks.md)). Předpis sestaví šest koridorů až po umístění všech řezů a spojení, s
krokem 5 m. Každá pláň leží v násypu, protože každá niveleta je na koncích 1,2 m nad terénem.

![Vybraná odbočka: její jediný sklon nad terénem na kartě Podélný profil, s výškami, výkopem a násypem u kurzoru, a v Inspektoru její etapa, Stage 1](../img/32-profile.png)

## Blok 9: etapy, WBS a ceny

1. Otevřete dialog etap tlačítkem **Etapy…** v řádku **Etapa** v Inspektoru a přidejte `Stage 1` a `Stage 2`
   (viz [Historie, varianty a stavební etapy](14-history-and-variants.md)). **Bez nástroje:** v dialogu lze
   etapu pojmenovat, ale ne jí zadat termíny. Krok předpisu `stage.create` dává etapě Stage 1 termín od
   2027-04-01 do 2028-03-31 a etapě Stage 2 od 2028-04-01 do 2028-10-31; export IFC je zapíše jako své úlohy.
2. Vyberte tramvajové koleje, odbočku, příčnou ulici, všechna čtyři spojení, zarážedlo, nástupiště a trolejové
   vedení a nastavte jejich pole **Etapa** na `Stage 1`. Spojku, její troleje a obslužnou komunikaci nastavte na
   `Stage 2`. Příčná ulice je v etapě Stage 1, protože odbočka vede podél ní.
3. Na kartě **Kontrola** otevřete **▾** a **Členění WBS…** a použijte ukázkovou šablonu (viz
   [Výkaz výměr a náklady](24-quantities-and-cost.md)).
4. V poli ceníku zvolte **Importovat ceník…** a načtěte soubor scénáře `prices.yaml`: ukázkový ceník se třemi
   cenami přidanými na konec, pro svahy, příkopy a zarážedlo, takže žádný řádek rozpočtu nezůstane neoceněný.
5. Stiskněte **Vypočítat výměry**.

Stožáry, troleje a nástupiště, které umísťují pravidla, dostanou etapu svého pravidla, hned i pokaždé, když je
pravidlo umístí znovu, takže při seskupení podle etapy jsou jejich výměry v této etapě. Stožár, kterému potom
dáte vlastní etapu, si ji ponechá, dokud znovu nenastavíte etapu pravidla.

![Karta Rozpočet seskupená podle etapy a WBS: řádky etap Stage 2 a Stage 1 s položkami, množstvími a jednotkami, a vedle panel Vady](../img/32-estimate.png)

## Výkresy

Na kartě **Výkresy** (Drawings) načtěte příkazem **Importovat šablonu…** dvě definice sad výkresů scénáře:
`drawing_set.yaml`, sadu tramvajové trati (titulní list, situace 1:500, podélné profily 1:500/50, příčné řezy
1:100 po 50 m, detaily spojení 1:200 a schéma, na formátu A1), a `profiles.yaml`, jeden list podélného profilu
pro každý další návrh. **Vytvořit sadu…** pak vytvoří sadu pro kolej Track 1 s první definicí a pro každý další
návrh s druhou (viz [Výkresy](25-drawings.md)). Projekt má 23 listů.

Každá sada čísluje své listy s vlastní předponou, takže každá sada profilů začíná na `P-001`. V exportu DXF,
jehož rozvržení přebírají názvy listů, dostane druhé a další z nich příponu „ (2)“ a tak dál.

![Stránka listů se sadou tramvajové trati a listem detailu odbočení 1:200: výhybka, odbočka stáčející se k severu přes kolej Track 2 a stožáry](../img/32-sheet.png)

## Kontroly a výsledky

Stiskněte **Spustit kontroly** ve skupině **Kontroly**. Závěrečná kontrola nenajde žádnou chybu ani varování a
meze zůstávají beze změny. Koleje v křížení se kříží záměrně: kontrola osové vzdálenosti porovnává kolej Track 2
s odbočkou a s větví výhybky, na kterou odbočka navazuje, až od místa, kde jejich osová vzdálenost směrem od
křížení dosáhne 2,8 m podle tramvajového balíčku nebo přestane růst. Dvě koleje, které by za tím místem vedly
příliš blízko sebe, by chybou byly i nadále.

![Karta Kontrola po kontrolách: u Spustit kontroly žádná chyba, žádné varování ani informace a v panelu Vady prázdný seznam](../img/32-checks.png)

Exporty z předpisu a kde je najdete v aplikaci:

- IFC 4.3 bez terénu, s etapami jako úlohami: **Exportovat IFC…** v nabídce **IFC** na kartě **Model** (viz
  [IFC](26-ifc.md)). Jeho validace projde.
- Výměry jako CSV a XLSX: **Exportovat…** v nabídce **▾** skupiny **Výměry**.
- Listy jako PDF a DXF: **Exportovat…** na kartě **Výkresy**.
- Model území glTF k prohlížení jinde: **Exportovat glTF…** v nabídce **IFC** na kartě **Model**.

## Kroky bez nástroje

| Krok | Kde | Jak ho dělá předpis |
|---|---|---|
| Nakreslit návrh jiného druhu dopravy, než má šablona | bloky 3, 7 a 8 | `design.create_from_points` s `template`, nebo `design.create` s `mode` |
| Začít návrh na konci větve spojení | blok 4 | `design.create` s `continues: {leg, end}` |
| Zadat etapě termíny | blok 9 | `stage.create` s `planned_start` a `planned_end` |
| Exportovat model glTF předpisem | výsledky | položka `gltf` v `exports`, s obdélníkem |

---

Předchozí: [Zdvoukolejnění úseku trati](31-doubling-a-section.md) · [Obsah](index.md) · Další:
[Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)
