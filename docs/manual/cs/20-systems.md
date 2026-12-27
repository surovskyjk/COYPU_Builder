# 20. Systémy podle pravidla

[Obsah](index.md) · [English](../en/20-systems.md)

**Systém** je sada objektů, které za vás rozmístí **pravidlo**: stožáry a trolejový vodič podél koleje,
nástupiště podél koleje a jeho vybavení, sloupy a vodiče podél silnice, železniční přejezd v místě, kde silnice
kříží kolej, kilometrovníky a hektometrovníky, nebo značky a tabule podél koleje. Vy zvolíte úsek a stranu,
pravidlo určí polohu každého objektu z mezních hodnot aktivního balíčku pravidel (viz
[Kontroly](17-checks.md)). Při úpravě koleje se objekty posunou s ní a při změně balíčku pravidel se pravidlo
spustí znovu.

Pravidla v tomto sestavení jsou **ukázky**, nikoli normy: ukazují, jak pravidlo čte balíček pravidel, a jejich
čísla nepocházejí z předpisů žádné železnice.

## Skupina Systems

Skupina **Systems** (Systémy) je na kartě pásu karet **Equip** (příručka zatím popisuje anglické rozhraní, proto
uvádíme anglické popisky). V rozvržení Engineering má pro každý druh jedno tlačítko, v rozvržení Sandbox je
to jedna nabídka **Systems ▾**.

| Tlačítko | Umístí |
|---|---|
| **Catenary** | Stožáry a v každém poli trolejový vodič a nosné lano s věšáky podél úseku koleje, v roztečích podle mezí balíčku |
| **Platform** | Nástupiště podél úseku koleje, jeho hranu v odsunu a výšce podle balíčku v rovině převýšené koleje |
| **Platform furniture** | Přístřešky, svítidla, hodiny, informační tabule, lavičky a koše podél nástupiště umístěného pravidlem |
| **Trolleybus** | Sloupy a dvojici trolejbusových vodičů podél úseku silnice |
| **Signals** | Návěstidlo před každou výhybkou v úseku koleje, ve vzdálenosti od jejího začátku podle balíčku |
| **Crossing** | Celý železniční přejezd v místě, kde silnice kříží jednu nebo více kolejí: vozovku, výstražné kříže, světla, závory, značky a značení |
| **Posts** | Kilometrovníky a hektometrovníky podél úseku koleje, každý se staničením na své desce |
| **Signs** | Rychlostníky s předvěstmi, sklonovníky a názvy stanic podél úseku koleje, pro oba směry |

**Platform ▾** je nabídka se dvěma položkami, **Platform** (nástupiště) a **Platform furniture** (vybavení).
Tlačítka **Trolleybus** a **Crossing** mají krátké popisky, aby se druhy vešly na kartu Equip při šířce 1280
pixelů; jejich bublinové popisky a titulky dialogů uvádějí celé názvy, **Trolleybus wires** a **Level crossing**.

Tlačítko je šedé, když v projektu ani mezi ukázkami není žádné pravidlo jeho druhu; důvod uvádí jeho popisek.
Ukázky žádné pravidlo pro sloupky nemají, proto **Posts** zůstává šedé, dokud nenaimportujete balíček, který
ho má (viz [Balíčky katalogu a pravidla rozmístění](33-catalogue-packs.md)).

## Umístění systému

1. Klepněte na tlačítko druhu. Otevře se dialog **„<druh> by rule“**.
2. **Rule** nabízí pravidla toho druhu s jejich původem (vestavěná ukázka, nebo vlastní pravidlo projektu),
   režimy a licencí.
3. Klepněte na **Pick a range on a track**. Dialog ustoupí a stavový řádek požádá o začátek. Klepněte na
   začátek na koleji a veďte ukazatel podél ní: průhledný **náhled** (ghost) všech objektů, které by pravidlo
   umístilo, ukazatel sleduje. Klepněte na konec na téže koleji. Dialog se vrátí s úsekem pod **Track
   ranges** v km; staničení můžete přepsat nebo úsek odebrat tlačítkem **Remove**. **Esc** výběr zruší.
4. Zvolte stranu **Side**, vlevo nebo vpravo od koleje ve směru rostoucího staničení.
   **Whole design** přidá celou délku vybraného návrhu jako jeden úsek.
   Když režimu návrhu žádné pravidlo neslouží, dialog to oznámí hned při otevření a **Place** nejde použít.
   Vestavěná pravidla umístí nástupiště a trolejové vedení na železnici i na tramvajové trati.
5. U přejezdu (**Level crossing**) zvolte silnici **Road**: návrh v režimu účelové komunikace, tramvaje nebo
   trolejbusu, který kříží kolej v rámci úseku. Silnici nejprve nakreslete (viz
   [Začátek návrhu](13-starting-a-design.md)); bez ní to seznam oznámí.
6. **Parameters** jsou vlastní čísla pravidla, například odsun stožáru nebo šířka nástupiště.
7. **Limits from the rule pack** jmenuje meze, které pravidlo čte, a balíček, ze kterého je čte: aktivní
   balíček režimu návrhu.
8. Klepněte na **Place**. Všechny objekty se umístí jako jeden krok, který **Undo** zase odebere.

Když pravidlo zadání odmítne, dialog zůstane otevřený a jeho věta stojí u pole, kterého se týká: úsek kratší
než nejkratší pole u úseku, silnice, která kolej nekříží, u silnice, záporná hodnota u daného parametru.

### Železniční přejezd

![Dialog Level crossing vedle označeného křížení silnice se dvěma kolejemi a náhled vozovky, světel a závor](../img/20-level-crossing.png)

1. Na kartě Equip klepněte na **Crossing**. Místa, kde silnice projektu kříží kolej, označí ve 3D pohledu kroužky.
2. Vyberte místo v seznamu **Crossing**, nebo klepněte na **Pick in the view** a pak na kroužek, ve 3D pohledu nebo v
   půdorysu. Koleje, silnice a šířka silnice se vyplní. Koleje blízko sebe tvoří jeden přejezd.
3. **Protection** (zabezpečení) je **Warning crosses only** (jen výstražné kříže), **Lights** (světla), **Lights and half
   barriers** (světla a poloviční závory), **Lights and full barriers** (světla a celé závory) nebo **Gates of a footpath**
   (branky pro pěší). **Deck** (vozovka) je **Rubber panels** (pryžové panely), **Concrete panels** (betonové panely),
   **Timber** (dřevo) nebo **Asphalt with flange grooves** (asfalt se žlábky).
4. Zkontrolujte náhled a klepněte na **Place**.

Pravidlo umístí vozovku přes každou kolej, zpevnění mezi kolejemi, nájezd na každé straně a na každém příjezdu kříž, světlo,
závoru, příčnou čáru, čáru zákazu předjíždění, výstražnou značku a tři návěstní desky, dále technologický domek vedle koleje.
Značka, na kterou je silnice krátká, se neumístí a Inspektor ji uvede mezi neobsazenými místy. Žádný sloupek ani závora
nestojí blíž krajní koleji, než dovoluje balíček pravidel.

Klepněte na kteroukoli část: Inspektor ukáže celý přejezd. Změna **Protection** nebo **Deck** v něm spustí pravidlo znovu
jedním krokem. V panelu Layers jsou všechny části pod položkou **Level crossings**.

**Rozhledový trojúhelník.** Dokud je přejezd vybraný, ukazuje pohled i půdorys, odkud musí uživatel silnice vidět vlak: od
oka vedle koleje podél koleje na vzdálenost, kterou vlak ujede traťovou rychlostí návrhu za dobu **Road vehicle's
clearing time** z pravidla. Část zakrytá terénem je červená. Budovy, stromy a objekty se neposuzují. Kolej bez traťové rychlosti
trojúhelník nemá.

**Při přehrávání** se přejezd před vlakem zavře a za ním otevře: světla střídavě blikají, potom klesnou závory. Časy jsou
parametry pravidla. Tlačítko se závorou na liště přehrávání (je tam, když jízda přejezd potká), **Level crossings close for the train**, to vypne. Projekt se
nemění.

### Sloupky

Dialog **Posts** rozmístí kilometrovníky a hektometrovníky podle pravidla druhu `posts`:

- **Posts** volí které: **Kilometre and hectometre posts** (oba druhy), **Kilometre posts** nebo
  **Hectometre posts**.
- **Kilometre post item** a **Hectometre post item** volí, čím každý sloupek je: vlastním prvkem pravidla
  (**The rule's own**), nebo jiným prvkem knihovny stojícím u koleje, například vyšším sloupkem z balíčku.
- **Side** a parametr pravidla **offset** určují, kde sloupky stojí vedle koleje.

Pravidlo postaví sloupek v každém kulatém staničení úseku: kilometrovník každých 1000 m, hektometrovník v
každém dalším stu metrů. Deska každého sloupku ukazuje jeho staničení v kilometrech, `1.2` v 1200 m.

### Vybavení nástupiště

![Nástupiště s přístřešky, lavičkami, koši, svítidly, hodinami a informačními tabulemi umístěnými pravidlem](../img/20-platform-furniture.png)

Nejprve umístěte nástupiště. Potom v nabídce **Platform ▾** zvolte **Platform furniture**, vyberte úsek kdekoli na tomto nástupišti, zvolte
stejnou stranu (**Side**) a stiskněte **Place**. Vybavení se rozloží po celém nástupišti:

- **Shelter every**, **Bench every** a podobná pole určují rozteč. Každý druh se rozloží rovnoměrně, s polovinou
  rozteče na obou koncích, a vždy se umístí aspoň jeden kus. Prvek, jehož místo zabírá jiný prvek, stožár, schody,
  zábradlí nebo návěst, se posune podél nástupiště, nejvýš o polovinu rozteče.
- **Shelter from the edge** a podobná pole určují vzdálenost nejbližší části prvku od hrany nástupiště.
  **Clear of the edge** je nejmenší vzdálenost pro všechny.
- **Clear of the ends** nechává volné oba konce nástupiště.

Vybavení patří ke svému nástupišti. Když nástupiště prodloužíte, posunete, změníte jeho výšku nebo upravíte kolej,
vybavení se v tomtéž kroku rozmístí znovu. Prvek, který jste posunuli ručně, zůstane, kde je. Když nástupiště
smažete, vybavení zůstane a Inspektor uvede, že jeho nástupiště chybí.

Prvek, který se nevejde na šířku nástupiště nebo nenajde volné místo, se neumístí a Inspektor ho uvede mezi nevyplněnými místy.

### Značky a tabule

![Tlačítko Signs vedle ostatních systémů a tramvajová zastávka s názvem, který umístilo pravidlo](../img/20-street-signs.png)

Dialog **Signs** rozmístí tabule, které čte řidič, pro oba směry podle pravidla druhu `signs`:

- **Boards** určuje, co se umístí, z druhů, pro které má pravidlo prvek. **Speed boards** (rychlostníky) stojí
  při každé změně rychlosti. **Speed warning boards** (předvěstní štíty) stojí v předvěstní vzdálenosti před
  nižší rychlostí. **Gradient boards** (sklonovníky) stojí při každé změně sklonu; pravidlo může
  vynechat sklony menší než nejmenší označovaný (**Least gradient signed**, výška ku délce: 0,005 je 5 ‰).
  **Station name boards** (názvy stanic) stojí na obou koncích každého nástupiště.
- **Station name** je text tabulí s názvem. Prázdné pole použije název generátoru každého nástupiště.
- **Side** je strana koleje, jak ji vidí řidič v každém směru. Na začátku je zvoleno **Right** (vpravo).
- **Warning distance** (předvěstní vzdálenost), **Speed step** (krok rychlosti) a další parametry patří
  pravidlu; rychlost je v km/h.

Rychlosti vyplývají z návrhu: z oblouků a převýšení, z největšího nedostatku převýšení v aktivním balíčku
pravidel a z traťové rychlosti návrhu. Když některou z těchto hodnot nebo nástupiště změníte, tabule se
přizpůsobí ve stejném kroku. Tabuli, kterou pravidlo umístit nemůže, například předvěst před začátkem koleje,
uvádí Inspektor i s důvodem.

Vestavěné pravidlo `example_signs` se hodí pro tramvajovou trať. Knihovna má také dopravní značky pro ulici,
zastávku a přejezd. Umístěte je ručně a jejich **text** nastavte v Inspektoru.

### Volby trolejového vedení

Dialog **Catenary** má pod stranou dvě další části:

- **Mast offsets by station range**: **Add an offset range** přidá řádek s návrhem, **from**, **to** a
  **offset m**. Mezi těmi staničeními stojí stožáry v tomto odsunu od osy koleje místo **mast offset**
  pravidla. **Remove** řádek odebere.
- **Keep masts off platforms and structures**: stožár, který by stál na nástupišti nebo objektu u své koleje,
  například na protihlukové stěně nebo mostě, nebo blíž k nim než **Clearance [m]**, se posune podél koleje.

**Žádný balíček pravidel.** Když pro režim návrhu není aktivní žádný balíček, dialog to oznámí a pro každý
ukázkový balíček toho režimu nabídne **Use the example pack „…“**; klepnutím jej aktivujete.

**Výšky a vyložení.** Výložník každého stožáru končí u trolejového vodiče při každém odsunu **Mast offset** a každé
výšce **Contact wire height**. Horní plocha základu leží o **Ground below the rail** pod temenem kolejnice,
zpočátku 0,6 m (u tramvaje 0,2 m). Pravidlo terén nečte: stojí-li stožáry u paty náspu, zadejte jeho výšku a
stožáry se o ni prodlouží.

### Vedle nástupiště

Návěstidla, rychlostníky a sklonovníky, předvěstní značky a sloupky nikdy nestojí uvnitř nástupiště ani na jeho
výstražném pruhu:

- vedle nástupiště užšího než 6 m stojí za jeho zadní hranou;
- vedle širšího stojí za bližším koncem nástupiště;
- kilometrovníky a hektometrovníky stojí vždy za ním, protože ukazují právě své staničení.

Inspektor vypíše každý objekt, který se posunul, i s důvodem.

## Jak se kreslí

Stožáry, sloupy, závory a vozovky přejezdů se kreslí jako objekty knihovny (viz
[Knihovna a umísťování objektů](18-library-and-placement.md)). **Nástupiště** sleduje oblouk a převýšení
koleje, proto se kreslí jako jeden tažený tvar, který backend vytvoří podél hrany nástupiště, a ne jako řada
rovných dílů.

## Systém v Inspektoru

Vyberte kterýkoli objekt, který umístilo pravidlo. Pod vlastními poli objektu ukáže Inspektor oddíl
**Systems** pro jeho pravidlo:

- pravidlo, jeho druh a režim;
- **příznak**, když pravidlo nemůže proběhnout tak, jak je, slovy: například balíček pravidel bez meze, kterou
  pravidlo čte („The active rule pack of Heavy rail lacks the limit “Stagger” …“). Příznak zmizí, jakmile
  pravidlo znovu proběhne bez potíží, například když aktivujete úplný balíček;
- **Out of date** (zastaralé) a co se od posledního spuštění pravidla změnilo: kolej vedle, nástupiště nebo
  stavební objekt. Objekty zůstanou, kde jsou, dokud pravidlo neproběhne znovu. **Run outdated rules again**
  spustí všechna taková pravidla projektu jedním krokem; totéž dělá tlačítko **Rerun** ve skupině **Systems**. Je
  tam jen tehdy, když je některé pravidlo zastaralé, a jeho popisek pravidla jmenuje. Ručně posunutý objekt zůstane
  na svém místě;
- **vstupy** (úseky, strana a u přejezdu silnice) a **parametry** pravidla. Změňte hodnotu a stiskněte Enter:
  pravidlo proběhne znovu a jeho objekty se posunou jedním krokem. Hodnota, kterou pravidlo odmítne, se
  vrátí a důvod stojí u pole;
- **Edit…** otevře dialog pravidla na generátoru, s jeho úseky, stranou, parametry a volbami popsanými výše.
  **Apply** je změní jedním krokem, který **Undo** vrátí;
- kolik objektů pravidlo umístilo a **neobsazená místa**: každé místo, které pravidlo nemohlo obsadit,
  například závora, která by stála mimo konec silnice, s důvodem a tlačítkem **Go to**. **Go to** přesune
  kurzor na to místo a zobrazí je ve 3D pohledu i v půdorysu.

---

Předchozí: [Objekty](19-structures.md) · [Obsah](index.md) · Další: [Výhybky a křížení](21-junctions.md)
