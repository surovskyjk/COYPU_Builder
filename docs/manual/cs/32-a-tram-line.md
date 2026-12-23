# 32. Tramvajová trať od prázdného projektu

[Obsah](index.md) · [English](../en/32-a-tram-line.md)

Tato kapitola staví v novém projektu tramvajovou trať, blok po bloku: dvoukolejnou trať dlouhou 1,165 km se
zastávkou, výhybku do odbočky, která kříží druhou kolej, příčnou ulici, kterou obě koleje kříží, trolejové vedení,
trolejbusovou spojku s trolejemi a obslužnou komunikaci. Potom práci rozdělí do etap, ocení ji, vykreslí a
vyexportuje. Projekt je scénář 2 repozitáře a každá hodnota níže je hodnota scénáře: souřadnice v EPSG:5514
(S-JTSK / Krovak East North), staničení v metrech. Pravidla, rodiny, příčné řezy a ceny jsou dodané příklady:
zaokrouhlená čísla vymyšlená pro vyzkoušení Builderu, nepřevzatá z žádné normy.

Scénář je zároveň stavební předpis (*recipe*), `backend/tests/fixtures/scenarios/scenario_2/recipe.yaml`, který
příkazový řádek sestaví asi za minutu (viz [Nástroje backendu pro příkazový řádek](08-command-line-tools.md)). Soubor
`README.md` v jeho složce uvádí důvod každé volby. Několik kroků předpisu zatím v aplikaci nástroj nemá. Každý
blok to řekne tam, kde na takový krok narazí, a uvede postup předpisu; [poslední oddíl](#kroky-bez-nástroje) je
shrnuje.

![Půdorys celého území: dvě tramvajové koleje vedoucí od západu k východu jako S, příčná ulice a odbočka, které je kříží blízko západního konce, trolejbusová spojka na severovýchodě a obslužná komunikace na jihu](../img/32-plan.png)

| Návrh | Režim | Délka (m) | Začátek (E, N) | Konec (E, N) |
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
mezipaměť je uchová pro další sestavení. Soubory projektu se zapíšou do složky `exports/` vedle projektu.
Otevřete soubor příkazem **Open** a kapitolu můžete sledovat v hotovém projektu.

## Blok 1: projekt a jeho terén

1. Stiskněte **New** (Ctrl+N) a zvolte **From a template** (ze šablony), pak `tram` (viz
   [Začátek návrhu](13-starting-a-design.md)). Projekt převezme EPSG:5514 a z tramvajové šablony rozchod, osovou
   vzdálenost kolejí a výchozí hodnoty oblouků.
2. Klepněte na **Import…** ve skupině **Import**, zvolte online zdroj **ČÚZK DMR 5G** a v kroku **Settings**
   nastavte **Clip** na **Bounding box**: **Min E** −746 200, **Min N** −1 026 300, **Max E** −744 650, **Max N**
   −1 024 900, s **Download limit** 500 MB. Výškový systém je EPSG:5705. Viz
   [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md).
3. Na kartě **Review** ve skupině **Checks** zvolte příkladový balík pravidel tramvajového režimu (viz
   [Kontroly](17-checks.md)). Později vyberte trolejbusový návrh a zvolte příkladový balík pro trolejbus,
   a pro obslužnou komunikaci její balík. Pravidla zastávky, trolejového vedení a trolejí čtou své limity z těchto
   balíků, proto je předpis aktivuje tady, dřív než je cokoli umístěno.

Předpis také přináší prvek zarážedla (`items/buffer_stop_simple.yaml`) a dvě pravidla,
`rules/tram_platform.yaml` a `rules/tram_catenary.yaml`: dodaná pravidla nástupiště a trolejového vedení
s režimem nastaveným na tramvaj. **Bez nástroje:** knihovna importuje modely glTF, ale ne soubor prvku ani soubor
pravidla. Předpis používá pro každý soubor svůj krok `catalogue.import`.

## Blok 2: tramvajová trať

1. Na kartě **Construct** stiskněte **Draw design** a klepněte do půdorysu na čtyři body koleje Track 1, od
   západu k východu: (−745 990, −1 025 700), (−745 380, −1 025 720), (−745 080, −1 025 540) a
   (−744 870, −1 025 530). Stiskněte Enter a v Inspectoru pojmenujte návrh `Track 1`.
2. V režimu úprav vyberte každý z obou bodů PI a nastavte jeho **Radius** na 200 m a každou přechodnici na
   klotoidu 20 m (viz [Úprava trasy](12-editing-an-alignment.md)). Při poloměru šablony 100 m by oblouk
   potřeboval rozšíření rozchodu, na které jsou přechodnice 10 m příliš krátké, a souběžná kolej by tam byla
   odmítnuta.
3. Na kartě Profile nastavte výšku prvního bodu VPI na 180,096 m a druhého na 178,935 m (viz
   [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)): jeden sklon, na každém konci 1,2 m nad terénem.
4. Stiskněte **Parallel track…**, zvolte levou stranu, ponechte 3,0 m ze šablony a stiskněte **Add**. Novou
   kolej pojmenujte `Track 2` (viz [Souběžné koleje](16-parallel-tracks.md)).
5. V oddílu **Section regions** (úseky příčných řezů) v Inspectoru u každé koleje dejte úseku od 0 do 900 m řez
   `tram_embedded` a zbytku `tram_grass`: **Add region**, pak **Split at cursor** na 900 m (viz
   [Příčné řezy a zemní práce](22-sections-and-earthworks.md)).

## Blok 3: příčná ulice

Příčná ulice je trolejbusový návrh z (−745 659,411, −1 025 805,360) do (−745 579,533, −1 025 352,348), dlouhý
460 m, který kříží tramvajovou trať pod úhlem 81,9°. Její profil vede od 179,893 m do 179,414 m a její řez je
`trolleybus_road`.

**Bez nástroje:** **Draw design** kreslí návrh v šabloně projektu, tady tramvajový. Aplikace v tramvajovém
projektu trolejbusový návrh nakreslit neumí. Předpis jej kreslí krokem `design.create_from_points`
s `template: trolleybus`.

Tam, kde každá kolej kříží ulici, umístěte křížení s ulicí: na kartě **Junctions** zvolte `tram_street_crossing`,
klepněte na **Diamond** a umístěte ho na kolej Track 1 v 347 m s příčnou ulicí jako druhou kolejí, potom na kolej
Track 2 v 347 m (viz [Výhybky a křížení](21-junctions.md)). Každé vede kolejnice své koleje přes 7,0 m širokou
vozovku ulice, 3,535 m na každou stranu od křížení pod úhlem 81,9°. Pás ulice je ve 3D pohledu přerušen tam, kde
leží kolejnice, podél ulice 1,269 m na každou stranu od každého křížení. Přerušení bližší než 1 m se spojí, takže
zde mají obě koleje jedno společné. Je vykresleno jako zpevněný panel ve výšce hlavy kolejnice, takže kolejnice
jsou vidět přes celou ulici. Křížení s ulicí nemá výhybku ani srdcovku, a kontrola vzdálenosti spojení ho proto
vynechává; chybou je, jen kde se na své koleji překrývá s jiným spojením. Dvě ulice, které se kříží navzájem,
spojení nedostanou: hlavní kolej rodiny musí být tramvajová, takže silnici tam odmítne s `junction.mode_mismatch`.

![Křížení s ulicí zblízka: koleje Track 1 a Track 2 křížící příčnou ulici, jejich kolejnice nad zpevněným panelem v místě, kde je pás ulice přerušen](../img/32-crossing.png)

## Blok 4: odbočení do ulice

1. Na kartě **Junctions** zvolte `tram_turnout_r50_1in5`, klepněte na **Turnout** a umístěte výhybku na kolej
   Track 1 na 300 m, s odbočnou větví vlevo, hledící ke stoupajícímu staničení (viz
   [Výhybky a křížení](21-junctions.md)). Její odbočná větev je kolej dlouhá 14,968 m, kterou výhybka vytvoří.
2. Odbočka navazuje na konec větve: přímá 0,5 m, oblouk R 30 m stáčející se k severu a přímá až ke konci 12 m
   západně od příčné ulice, celkem 296,221 m. Její profil vede od výšky konce větve do 179,506 m na 296 m.
   **Bez nástroje:** aplikace nemá příkaz, který by začal návrh na konci větve. Předpis používá
   `design.create` s jeho body PI a VPI a s `continues: {leg: $turnout#2, end: end}`, které odbočku k větvi
   připojí.
3. Zvolte `tram_branch_crossing`, klepněte na **Diamond** a umístěte křížení tam, kde odbočka kříží kolej
   Track 2, na jejích 318 m. Obě koleje se kříží pod úhlem 18,3°, uvnitř rozsahu rodiny 15° až 90°.
4. Dejte odbočce řez `tram_embedded` a na její konec umístěte zarážedlo příkazem **Place** v knihovně (viz
   [Knihovna a umísťování objektů](18-library-and-placement.md)): na 296,220701 m, mikrometr před koncem, protože
   staničení se umisťuje uvnitř návrhu.

![Odbočení shora: výhybka na koleji Track 1, její větev a odbočka stáčející se k severu přes kolej Track 2 křížením, vedle příčné ulice, a stožáry trolejového vedení](../img/32-junction.png)

## Blok 5: zastávka

Na kartě **Model** ve skupině **Systems** zvolte **Platform ▾** a **Platform** a vyberte pravidlo `tram_platform` (viz
[Systémy podle pravidla](20-systems.md)). Vyberte úsek 760 až 820 m na koleji Track 1, zvolte pravou stranu a stiskněte
**Place**. Totéž udělejte na koleji Track 2 s levou stranou. Každé nástupiště je dlouhé 60 m, na vnější straně své
koleje.

## Blok 6: trolejové vedení

Klepněte na **Catenary**, zvolte pravidlo `tram_catenary` a nastavte jeho parametr **mast offset** (odsazení
stožárů) na 6 m, aby stožáry stály za nástupišti. Dejte mu na koleji Track 1 dva úseky, 0 až 300 m a 380 až
1165 m, vpravo. Druhé umístěte na koleji Track 2, 0 až 290 m a 380 až 1164 m, vlevo, a třetí na odbočce, 40 až
290 m, vlevo. Odbočení a příčná ulice jsou vynechány, takže žádný stožár nestojí mezi kolejemi spojení ani
v ulici.

![Zastávka na 790 m od jihu: dvě nástupiště na vnějších stranách kolejí a za nimi stožáry trolejového vedení](../img/32-stop.png)

## Blok 7: trolejbusová spojka

Spojka je trolejbusový návrh od bodu 5 m za koncem příčné ulice do (−744 990, −1 025 500), přes
(−745 280, −1 025 352,348): jeden oblouk R 150 m s klotoidami 30 m. Její profil vede od 179,408 m do 179,016 m
a její řez je `trolleybus_road`. Začíná pod úhlem 80° k ulici, ne v jejím prodloužení, protože kontrola osové
vzdálenosti páruje návrhy jednoho režimu.

**Bez nástroje:** stejně jako příčnou ulici ji předpis kreslí krokem `design.create_from_points`
s `template: trolleybus`. V aplikaci se pak poloměr a přechodnice nastaví jako v bloku 2.

Silnici i trolejbusovou ulici kreslí 3D pohled jako silnici: šedý pás vozovky tak široký, jak udává vozovka jejího
řezu, na jejím profilu a bez kolejnic. Ulice bez řezu a importovaná ulice mají vozovku řezu svého režimu:
vlastního řezu projektu pro ten režim, jinak dodaného příkladu, tady `trolleybus_road`. Pevnou šířku, 7,0 m u
trolejbusové ulice a 6,0 m u obslužné komunikace, má jen režim, jehož žádný řez neoznačuje okraje vozovky. Jakmile
sestavíte její koridor, nahradí pás povrchy koridoru. Ulice jsou v panelu Layers vrstvou **Road**, takže je můžete
skrýt odděleně od kolejí.

Klepněte na **Trolleybus wires**, zvolte pravidlo `example_trolleybus` a vyberte úsek od 10 m do konce spojky,
vlevo. Při poloměru šablony R 50 m by pole trolejí byla kratší než 10 m, které pravidlo žádá.

## Blok 8: obslužná komunikace

Obslužná komunikace vede od začátku příčné ulice na jih k okraji území, (−745 400, −1 026 100), s jedním
obloukem R 100 m a klotoidami 20 m, s profilem od 179,893 m do 179,925 m. Její řez je `trolleybus_road`
s parametrem `lane_width` 2,25 m jen pro tento úsek: jedna vozovka 4,5 m.

**Bez nástroje:** ani návrh obslužné komunikace nejde v tramvajovém projektu nakreslit a úsek nemůže změnit
parametr svého řezu jen pro sebe. Předpis používá `design.create` s `mode: road_service`, jejím bodem PI a body
VPI, a `section.assign` s `parameter_overrides: {lane_width: 2.25 m}`. V aplikaci je nejblíž **Duplicate to
edit** (zkopírovat k úpravě) u řezu a změna parametru v kopii, kterou převezme každý úsek, který kopii používá
(viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)).

## Koridory

Vyberte postupně každý návrh a klepněte na **Build corridor** (viz
[Příčné řezy a zemní práce](22-sections-and-earthworks.md)). Předpis sestaví šest koridorů až po umístění všech
řezů a spojení, s rozestupem 5 m. Každá pláň leží v násypu, protože každý profil vede na koncích 1,2 m nad
terénem.

![Vybraná odbočka: její jediný sklon nad terénem na kartě Profile, s výškami, výkopem a násypem u kurzoru, a v Inspectoru její etapa, Stage 1](../img/32-profile.png)

## Blok 9: etapy, WBS a ceny

1. Otevřete dialog etap tlačítkem **Stages…** v řádku **Stage** v Inspectoru a přidejte `Stage 1` a `Stage 2`
   (viz [Historie, varianty a stavební etapy](14-history-and-variants.md)).
   **Bez nástroje:** dialog etapu pojmenuje, ale nemá data. Krok předpisu `stage.create` dává etapě Stage 1
   termín od 2027-04-01 do 2028-03-31 a etapě Stage 2 od 2028-04-01 do 2028-10-31; export IFC je zapíše jako své
   úlohy.
2. Vyberte tramvajové koleje, odbočku, příčnou ulici, všechna čtyři spojení, zarážedlo, nástupiště a trolejové
   vedení a nastavte jejich **Stage** na `Stage 1`. Spojku, její troleje a obslužnou komunikaci nastavte na
   `Stage 2`. Příčná ulice je v etapě Stage 1, protože odbočka vede podél ní.
3. Na kartě **Review** otevřete **▾** a **Work breakdown…** a použijte příkladovou šablonu (viz
   [Výkaz výměr a náklady](24-quantities-and-cost.md)).
4. V poli ceníku zvolte **Import price list…** a načtěte soubor scénáře `prices.yaml`: příkladový ceník se
   třemi cenami přidanými na konec, pro svahy, příkopy a zarážedlo, takže žádný řádek rozpočtu nezůstane
   neoceněný.
5. Stiskněte **Compute quantities**.

Stožáry, troleje a nástupiště, které umísťují pravidla, dostanou etapu svého pravidla, hned i pokaždé, když je
pravidlo umístí znovu, takže jejich výměry jsou při seskupení podle etapy v této etapě. Stožár, kterému potom
dáte vlastní etapu, si ji ponechá, dokud znovu nenastavíte etapu pravidla.

![Karta Estimate seskupená podle etapy a WBS: řádky etap Stage 2 a Stage 1 s položkami, množstvími a jednotkami, a vedle panel Issues](../img/32-estimate.png)

## Výkresy

Na kartě **Drawings** načte **Import template…** dvě definice sad výkresů scénáře: `drawing_set.yaml`, sadu
tramvajové trati (titulní list, situace 1:500, podélné profily 1:500/50, příčné řezy 1:100 po 50 m, detaily
spojení 1:200 a schéma, na formátu A1), a `profiles.yaml`, jeden list podélného profilu pro každý další návrh.
**Generate set…** pak vytvoří sadu pro kolej Track 1 s první definicí a pro každý další návrh s druhou (viz
[Výkresy](25-drawings.md)). Projekt má 23 listů.

Každá sada čísluje své listy od vlastní předpony, takže sady profilů začínají každá na `P-001`. V exportu DXF,
jehož rozvržení (*layouts*) přebírají názvy listů, dostanou druhé a další z nich „ (2)“ a tak dál.

![Stránka Sheets se sadou tramvajové trati a listem detailu odbočení 1:200: výhybka, odbočka stáčející se k severu přes kolej Track 2 a stožáry](../img/32-sheet.png)

## Kontroly a výsledky

Stiskněte **Run checks** ve skupině **Checks**. Závěrečný běh nedá žádnou chybu ani varování a limity zůstávají
beze změny. Koleje samotného křížení se kříží záměrně: kontrola osové vzdálenosti porovnává kolej Track 2 s
odbočkou a s větví výhybky, na kterou odbočka navazuje, až od místa, kde jejich osová vzdálenost směrem od
křížení dosáhne 2,8 m tramvajového balíku nebo přestane růst. Dvě koleje, které by za tím místem vedly příliš
blízko, by chybou zůstaly.

![Karta Review po kontrolách: u Run checks žádná chyba, žádné varování ani informace a v panelu Issues prázdný seznam](../img/32-checks.png)

Exporty předpisu a kde je má aplikace:

- IFC 4.3 bez terénu, s etapami jako úlohami: **Export IFC…** v nabídce **IFC** na kartě **Model** (viz
  [IFC](26-ifc.md)). Jeho validace projde.
- Výměry jako CSV a XLSX: **Export report…** v nabídce **▾** skupiny Quantities.
- Listy jako PDF a DXF: **Export…** na kartě **Drawings**.
- Model území glTF k prohlížení jinde. **Bez nástroje:** aplikace export glTF nemá; seznam `exports` předpisu má
  položku `gltf` s obdélníkem území.

## Kroky bez nástroje

| Krok | Kde | Postup předpisu |
|---|---|---|
| Import souboru prvku nebo pravidla | blok 1 | `catalogue.import` se souborem |
| Nakreslit návrh v jiném režimu, než má šablona | bloky 3, 7 a 8 | `design.create_from_points` s `template`, nebo `design.create` s `mode` |
| Začít návrh na konci větve spojení | blok 4 | `design.create` s `continues: {leg, end}` |
| Změnit parametr řezu v jednom úseku | blok 8 | `section.assign` s `parameter_overrides` |
| Dát etapě termíny | blok 9 | `stage.create` s `planned_start` a `planned_end` |
| Export modelu glTF | výsledky | položka `gltf` v `exports`, s obdélníkem |

---

Předchozí: [Zdvoukolejnění úseku trati](31-doubling-a-section.md) · [Obsah](index.md) · Další:
[Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)
