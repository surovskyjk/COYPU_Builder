# 20. Systémy podle pravidla

[Obsah](index.md) · [English](../en/20-systems.md)

**Systém** je sada objektů, které za vás rozmístí **pravidlo**: stožáry a trolejový vodič podél koleje,
nástupiště podél koleje a jeho vybavení, sloupy a vodiče podél komunikace, železniční přejezd v místě, kde
komunikace kříží kolej, kilometrovníky a hektometrovníky, nebo značky a tabule podél koleje. Vy zvolíte úsek a
stranu, pravidlo určí polohu každého objektu podle mezních hodnot aktivního balíčku pravidel (viz
[Kontroly](17-checks.md)). Při úpravě koleje se objekty posunou s ní a při změně balíčku pravidel se rozmístí
znovu.

Pravidla v tomto sestavení jsou **ukázky**, nikoli normy: ukazují, jak pravidlo pracuje s balíčkem pravidel, a
jejich čísla nepocházejí z předpisů žádné železnice.

## Příkazy

Systémy jsou na kartě pásu karet **Model**. **Nástupiště**, **Návěstidla**, **Trakční vedení** a **Přejezd** mají své tlačítko.
Šipka vedle tlačítka obsahuje druhy, které k němu patří.

| Tlačítko | Umístí |
|---|---|
| **Trakční vedení** | Stožáry a v každém poli trolejový vodič a nosné lano s věšáky podél úseku koleje, s rozpětím podle mezí balíčku |
| **Nástupiště** | Nástupiště podél úseku koleje, s hranou v odsazení a výšce podle balíčku v rovině převýšené koleje |
| **Vybavení nástupiště** | Přístřešky, svítidla, hodiny, informační tabule, lavičky a koše podél nástupiště umístěného pravidlem |
| **Trolejbus** | Sloupy a dvojici trolejbusových vodičů podél úseku komunikace |
| **Návěstidla** | Návěstidlo před každou výhybkou v úseku koleje, ve vzdálenosti od jejího začátku podle balíčku |
| **Přejezd** | Celý železniční přejezd v místě, kde komunikace kříží jednu nebo více kolejí: vozovku, výstražné kříže, světla, závory, značky a značení |
| **Sloupky** | Kilometrovníky a hektometrovníky podél úseku koleje, každý se svým staničením na desce |
| **Návěsti** | Rychlostníky s předvěstmi, sklonovníky a názvy stanic podél úseku koleje, pro oba směry |

**Vybavení nástupiště** je vedle **Nástupiště**, **Návěsti** a **Sloupky** vedle **Návěstidla** a **Trolejbus** vedle
**Trakční vedení**. **Trolejbus** a **Přejezd** jsou krátké názvy; nápovědy a titulky dialogů uvádějí celé, **Trolejbusové vedení** a **Železniční přejezd**.

Tlačítko je šedé, když v projektu ani mezi ukázkami není žádné pravidlo jeho druhu; důvod uvádí jeho nápověda.
Ukázky žádné pravidlo pro sloupky nemají, proto **Sloupky** zůstává šedé, dokud nenaimportujete balíček, který
ho má (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)).

## Umístění systému

1. Klikněte na tlačítko druhu. Otevře se dialog **<druh> podle pravidla**.
2. **Pravidlo** nabízí pravidla toho druhu s jejich původem (vestavěná ukázka, nebo vlastní pravidlo projektu),
   druhy dopravy a licencí.
3. Klikněte na **Vybrat úsek na koleji**. Dialog se skryje a stavový řádek vás vyzve k volbě začátku. Klikněte
   na začátek na koleji a veďte ukazatel podél ní: ukazatel sleduje průhledný **náhled** všech objektů, které
   pravidlo umístí. Klikněte na konec na téže koleji. Dialog se vrátí s úsekem v km pod nadpisem **Úseky
   kolejí**; staničení můžete přepsat nebo úsek odebrat tlačítkem **Odebrat**. `Esc` výběr zruší.
4. V poli **Strana** zvolte stranu, vlevo nebo vpravo od koleje ve směru rostoucího staničení. **Celý návrh**
   přidá celou délku vybraného návrhu jako jeden úsek. Není-li pro druh dopravy návrhu žádné pravidlo, dialog to
   oznámí hned při otevření a tlačítko **Umístit** je zašedlé. Vestavěná pravidla umístí nástupiště a trolejové
   vedení na železnici i na tramvajové trati.
5. U přejezdu (**Železniční přejezd**) zvolte v poli **Komunikace** návrh obslužné komunikace, tramvaje nebo
   trolejbusu, který v daném úseku kříží kolej. Komunikaci nejprve nakreslete (viz [Začátek
   návrhu](13-starting-a-design.md)); chybí-li, seznam to uvede.
6. **Parametry** jsou vlastní čísla pravidla, například odsazení stožáru nebo šířka nástupiště.
7. **Meze z balíčku pravidel** uvádí meze, které pravidlo používá, a balíček, ze kterého je čte: aktivní balíček
   pro druh dopravy návrhu.
8. Klikněte na **Umístit**. Všechny objekty se umístí jako jeden krok, který **Zpět** zase odebere.

Když pravidlo zadání odmítne, dialog zůstane otevřený a důvod se objeví u pole, kterého se týká: například u
úseku, je-li kratší než nejmenší rozpětí, u komunikace, která kolej nekříží, nebo u parametru se zápornou
hodnotou.

### Železniční přejezd

![Dialog Železniční přejezd vedle označeného křížení komunikace se dvěma kolejemi a náhled vozovky, světel a závor](../img/20-level-crossing.png)

1. Na kartě **Model** klikněte na **Přejezd**. Místa, kde komunikace projektu kříží kolej, jsou ve 3D
   pohledu označena kroužky.
2. Vyberte místo v seznamu **Přejezd**, nebo klikněte na **Vybrat v pohledu** a pak na kroužek, ve 3D pohledu
   nebo v půdorysu. Koleje, komunikace a její šířka se vyplní. Koleje blízko sebe tvoří jeden přejezd.
3. **Zabezpečení** je **Jen výstražné kříže**, **Světla**, **Světla a poloviční závory**, **Světla a celé
   závory** nebo **Branky pro pěší**. **Vozovka** je **Pryžové panely**, **Betonové panely**, **Dřevo** nebo
   **Asfalt se žlábky**.
4. Zkontrolujte náhled a klikněte na **Umístit**.

Pravidlo umístí vozovku přes každou kolej, zpevnění mezi kolejemi, nájezd na každé straně a na každém příjezdu
výstražný kříž, světlo, závoru, příčnou čáru, čáru zákazu předjíždění, výstražnou značku a tři návěstní desky,
dále technologický domek vedle koleje. Značka, pro kterou je komunikace příliš krátká, se neumístí a Inspektor
ji uvede mezi neobsazenými místy. Žádný sloupek ani závora nestojí blíž krajní koleji, než dovoluje balíček
pravidel.

Klikněte na kteroukoli část: Inspektor ukáže celý přejezd. Po změně polí **Zabezpečení** nebo **Vozovka** se
přejezd rozmístí znovu, jako jeden krok. V panelu **Vrstvy** (Layers) jsou všechny části pod položkou
**Přejezdy**.

**Rozhledový trojúhelník.** Dokud je přejezd vybraný, ukazuje pohled i půdorys, kam až musí uživatel
komunikace vidět vlak: od oka vedle koleje podél koleje do vzdálenosti, kterou vlak ujede traťovou rychlostí
návrhu za **dobu vyklizení vozidlem** z pravidla. Část zakrytá terénem je červená. Budovy, stromy a objekty se
neposuzují. U koleje bez traťové rychlosti se trojúhelník neukáže.

**Při přehrávání** se přejezd před vlakem zavře a za ním otevře: světla střídavě blikají, potom klesnou závory.
Časy jsou parametry pravidla. Vypnete to volbou **Přejezdy se před vlakem zavírají** za posledním
tlačítkem karty **Jízda** (Ride) pod pohledem; je tam, když jízda vede přes přejezd. Projekt se tím nemění.

### Sloupky

Dialog **Sloupky** rozmístí kilometrovníky a hektometrovníky podle pravidla druhu `posts`:

- **Sloupky** určuje, které se umístí: **Kilometrovníky a hektometrovníky**, **Kilometrovníky** nebo
  **Hektometrovníky**.
- **Položka kilometrovníku** a **Položka hektometrovníku** určují, jaká položka se použije: **Vlastní položka
  pravidla**, nebo jiná položka knihovny určená k umístění podél koleje, například vyšší sloupek z balíčku.
- **Strana** a parametr pravidla **Odsazení** určují, kde sloupky stojí vedle koleje.

Pravidlo umístí sloupek v každém kulatém staničení úseku: kilometrovník každých 1000 m, hektometrovník v každém
dalším násobku 100 m. Deska sloupku ukazuje jeho staničení v kilometrech, `1.2` v 1200 m.

### Vybavení nástupiště

![Nástupiště s přístřešky, lavičkami, koši, svítidly, hodinami a informačními tabulemi umístěnými pravidlem](../img/20-platform-furniture.png)

Nejprve umístěte nástupiště. Potom v nabídce **Nástupiště ▾** zvolte **Vybavení nástupiště**, vyberte úsek
kdekoli na tomto nástupišti, zvolte stejnou stranu (**Strana**) a stiskněte **Umístit**. Vybavení se rozloží po
celém nástupišti:

- **Přístřešek po**, **Lavička po** a podobná pole určují rozteč. Každý druh se rozloží rovnoměrně, s polovinou
  rozteče na obou koncích, a vždy se umístí aspoň jeden kus. Prvek, na jehož místě už stojí jiný prvek, stožár,
  schody, zábradlí nebo návěst, se posune podél nástupiště, nejvýš o polovinu rozteče.
- **Přístřešek od hrany** a podobná pole určují vzdálenost nejbližší části prvku od hrany nástupiště.
  **Odstup od hrany** je nejmenší vzdálenost pro všechny.
- **Odstup od konců** nechává volné oba konce nástupiště.

Vybavení patří ke svému nástupišti. Když nástupiště prodloužíte, posunete, změníte jeho výšku nebo upravíte kolej,
vybavení se v tomtéž kroku rozmístí znovu. Prvek, který jste posunuli ručně, zůstane, kde je. Když nástupiště
smažete, vybavení zůstane a Inspektor uvede, že jeho nástupiště chybí.

Prvek, který se nevejde na šířku nástupiště nebo nenajde volné místo, se neumístí a Inspektor ho uvede mezi
neobsazenými místy.

### Značky a tabule

![Tlačítko Návěsti vedle ostatních systémů a tramvajová zastávka s názvem, který umístilo pravidlo](../img/20-street-signs.png)

Dialog **Návěsti** rozmístí návěstní tabule pro strojvedoucího nebo řidiče, pro oba směry, podle pravidla druhu
`signs`:

- **Tabule** určuje, které druhy se umístí; na výběr jsou ty, pro které má pravidlo položku. **Rychlostníky**
  stojí při každé změně rychlosti. **Předvěstníky** stojí v předvěstní vzdálenosti před nižší rychlostí.
  **Sklonovníky** stojí při každé změně sklonu; menší sklony lze vynechat parametrem **Nejmenší označený sklon
  (výškový rozdíl/délka)**: 0,005 je 5 ‰. **Tabule s názvem stanice** stojí na obou koncích každého
  nástupiště.
- **Název stanice** je text tabulí s názvem. Je-li pole prázdné, použije se vlastní název každého nástupiště.
- **Strana** je strana koleje ve směru jízdy, v každém směru zvlášť. Výchozí volba je **Vpravo**.
- **Předvěstní vzdálenost**, **Krok rychlosti** a další parametry patří pravidlu; rychlost je v km/h.

Rychlosti vyplývají z návrhu: z oblouků a převýšení, z největšího nedostatku převýšení v aktivním balíčku
pravidel a z traťové rychlosti návrhu. Když některou z těchto hodnot nebo nástupiště změníte, tabule se
přizpůsobí ve stejném kroku. Tabuli, kterou pravidlo umístit nemůže, například předvěstník před začátkem koleje,
uvádí Inspektor i s důvodem.

Vestavěné pravidlo `example_signs` se hodí pro tramvajovou trať. Knihovna má také dopravní značky pro ulici,
zastávku a přejezd. Umístěte je ručně a jejich text nastavte v Inspektoru.

### Volby trolejového vedení

Dialog **Trakční vedení** má pod stranou dvě další části:

- **Odsazení stožárů podle úseků**: **Přidat úsek odsazení** přidá řádek s návrhem, **od**, **do** a **odsazení
  m**. Mezi těmito staničeními stojí stožáry v tomto odsazení od osy koleje místo hodnoty **Odsazení stožáru** z
  pravidla. **Odebrat** řádek odebere.
- **Nestavět stožáry na nástupiště a stavební objekty**: stožár, který by stál na nástupišti nebo stavebním
  objektu u své koleje, například na protihlukové stěně nebo mostě, nebo blíž k nim než **Odstup [m]**, se
  posune podél koleje.

**Žádný balíček pravidel.** Když pro druh dopravy návrhu není aktivní žádný balíček, dialog to oznámí a pro
každý vhodný ukázkový balíček nabídne **Použít ukázkový balíček „…“**; kliknutím ho aktivujete.

**Výšky a vyložení.** Výložník každého stožáru sahá až k trolejovému vodiči, ať je **Odsazení stožáru** a
**Výška trolejového vodiče** jakákoli. Horní plocha základu leží pod temenem kolejnice o hodnotu **Terén pod
kolejnicí**, na začátku 0,6 m (u tramvaje 0,2 m). Pravidlo skutečný terén nezjišťuje: stojí-li stožáry u paty
násypu, zadejte jeho výšku a stožáry se o ni prodlouží.

### Vedle nástupiště

Návěstidla, rychlostníky a sklonovníky, předvěstní značky a sloupky nikdy nestojí uvnitř nástupiště ani na jeho
výstražném pruhu:

- vedle nástupiště užšího než 6 m stojí za jeho zadní hranou;
- vedle širšího stojí za bližším koncem nástupiště;
- kilometrovníky a hektometrovníky stojí vždy za ním, protože ukazují právě své staničení.

Inspektor vypíše každý objekt, který se posunul, i s důvodem.

## Jak se kreslí

Stožáry, sloupy, závory a vozovky přejezdů se kreslí jako objekty knihovny (viz [Knihovna a umísťování
objektů](18-library-and-placement.md)). **Nástupiště** sleduje oblouk a převýšení koleje, proto se kreslí jako
jedno těleso, které backend vytvoří tažením podél hrany nástupiště, a ne jako řada rovných dílů.

## Systém v Inspektoru

Vyberte kterýkoli objekt, který umístilo pravidlo. Pod tlačítkem **Další vlastnosti** ukáže Inspektor oddíl **Systémy**
s jeho pravidlem; u přejezdu, a když pravidlo něco nemohlo provést, stojí oddíl hned mezi řádky:

- pravidlo, jeho druh a druh dopravy;
- **upozornění**, když pravidlo nelze použít tak, jak je: například když v balíčku pravidel chybí mez, kterou
  pravidlo potřebuje (*Aktivnímu balíčku pravidel (Železnice) chybí mez „Klikatost“, kterou pravidlo čte. …*).
  Upozornění zmizí, jakmile pravidlo znovu proběhne bez potíží, například když aktivujete úplný balíček;
- **Neaktuální** a co se od posledního spuštění pravidla změnilo: sousední kolej, nástupiště nebo stavební objekt.
  Objekty zůstanou, kde jsou, dokud pravidlo neproběhne znovu. **Znovu spustit neaktuální pravidla** spustí všechna
  taková pravidla projektu jedním krokem; totéž dělá tlačítko pro neaktuální pravidla na konci systémů na kartě **Model**. Je tam, jen
  když je některé pravidlo neaktuální, a jeho popisek pravidla vypíše. Ručně posunutý objekt zůstane na svém místě;
- **vstupy** (úseky, strana a u přejezdu komunikace) a **parametry** pravidla. Změňte hodnotu a stiskněte
  `Enter`: objekty se jedním krokem rozmístí znovu. Odmítne-li pravidlo hodnotu, pole ukáže zase tu původní a
  vedle ní důvod;
- **Upravit…** otevře dialog pravidla pro tento systém, s jeho úseky, stranou, parametry a volbami popsanými výše.
  **Použít** je změní jedním krokem, který **Zpět** vrátí;
- kolik objektů pravidlo umístilo a **neobsazená místa**: každé místo, které pravidlo nemohlo obsadit,
  například závora, která by stála mimo konec komunikace, s důvodem a tlačítkem **Přejít**. **Přejít** přesune
  kurzor na dané místo a ukáže je ve 3D pohledu i v půdorysu.

---

Předchozí: [Stavební objekty](19-structures.md) · [Obsah](index.md) · Další: [Výhybky a křížení](21-junctions.md)
