# 20. Systémy podle pravidla

[Obsah](index.md) · [English](../en/20-systems.md)

**Systém** je sada objektů, které za vás rozmístí **pravidlo**: stožáry a trolejový vodič podél koleje,
nástupiště podél koleje, sloupy a vodiče podél silnice nebo železniční přejezd v místě, kde silnice kříží
kolej. Vy zvolíte úsek a stranu, pravidlo určí polohu každého objektu z mezních hodnot aktivního balíčku
pravidel (viz [Kontroly](17-checks.md)). Při úpravě koleje se objekty posunou s ní a při změně balíčku
pravidel se pravidlo spustí znovu.

Pravidla v tomto sestavení jsou **ukázky**, nikoli normy: ukazují, jak pravidlo čte balíček pravidel, a jejich
čísla nepocházejí z předpisů žádné železnice.

## Skupina Systems

Skupina **Systems** (Systémy) je na kartě pásu karet **Model** (aplikace je zatím jen anglicky, proto
uvádíme anglické popisky). V rozvržení Engineering má pro každý druh jedno tlačítko, v rozvržení Sandbox je
to jedna nabídka **Systems ▾**.

| Tlačítko | Umístí |
|---|---|
| **Catenary** | Stožáry a trolejový vodič v každém poli podél úseku koleje, v roztečích podle mezí balíčku |
| **Platform** | Nástupiště podél úseku koleje, jeho hranu v odsunu a výšce podle balíčku v rovině převýšené koleje |
| **Trolleybus wires** | Sloupy a dvojici trolejbusových vodičů podél úseku silnice |
| **Signals** | Návěstidlo před každou výhybkou v úseku koleje, ve vzdálenosti od jejího začátku podle balíčku |
| **Level crossing** | Vozovku přejezdu v místě, kde silnice kříží kolej, a závoru na každé straně |

Tlačítko je šedé, když v projektu ani mezi ukázkami není žádné pravidlo jeho druhu; důvod uvádí jeho popisek.

## Umístění systému

1. Klepněte na tlačítko druhu. Otevře se dialog **„<druh> by rule“**.
2. **Rule** nabízí pravidla toho druhu s jejich původem (vestavěná ukázka, nebo vlastní pravidlo projektu),
   režimy a licencí.
3. Klepněte na **Pick a range on a track**. Dialog ustoupí a stavový řádek požádá o začátek. Klepněte na
   začátek na koleji a veďte ukazatel podél ní: průhledný **náhled** (ghost) všech objektů, které by pravidlo
   umístilo, ukazatel sleduje. Klepněte na konec na téže koleji. Dialog se vrátí s úsekem pod **Track
   ranges** v km; staničení můžete přepsat nebo úsek odebrat tlačítkem **Remove**. **Esc** výběr zruší.
4. Zvolte stranu **Side**, vlevo nebo vpravo od koleje ve směru rostoucího staničení.
5. U přejezdu (**Level crossing**) zvolte silnici **Road**: návrh v režimu účelové komunikace, tramvaje nebo
   trolejbusu, který kříží kolej v rámci úseku. Silnici nejprve nakreslete (viz
   [Začátek návrhu](13-starting-a-design.md)); bez ní to seznam oznámí.
6. **Parameters** jsou vlastní čísla pravidla, například odsun stožáru nebo šířka nástupiště.
7. **Limits from the rule pack** jmenuje meze, které pravidlo čte, a balíček, ze kterého je čte: aktivní
   balíček režimu návrhu.
8. Klepněte na **Place**. Všechny objekty se umístí jako jeden krok, který **Undo** zase odebere.

Když pravidlo zadání odmítne, dialog zůstane otevřený a jeho věta stojí u pole, kterého se týká: úsek kratší
než nejkratší pole u úseku, silnice, která kolej nekříží, u silnice, záporná hodnota u daného parametru.

**Žádný balíček pravidel.** Když pro režim návrhu není aktivní žádný balíček, dialog to oznámí a pro každý
ukázkový balíček toho režimu nabídne **Use the example pack „…“**; klepnutím jej aktivujete.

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
- **vstupy** (úseky, strana a u přejezdu silnice) a **parametry** pravidla. Změňte hodnotu a stiskněte Enter:
  pravidlo proběhne znovu a jeho objekty se posunou jedním krokem. Hodnota, kterou pravidlo odmítne, se
  vrátí a důvod stojí u pole;
- kolik objektů pravidlo umístilo a **neobsazená místa**: každé místo, které pravidlo nemohlo obsadit,
  například závora, která by stála mimo konec silnice, s důvodem a tlačítkem **Go to**. **Go to** přesune
  kurzor na to místo a zobrazí je ve 3D pohledu i v půdorysu.

---

Předchozí: [Objekty](19-structures.md) · [Obsah](index.md) · Další: [Výhybky a křížení](21-junctions.md)
