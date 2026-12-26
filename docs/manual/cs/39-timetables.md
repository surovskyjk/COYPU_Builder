# 39. Jízdní řády

[Obsah](index.md) · [English](../en/39-timetables.md)

Karta **Jízdní řád** ve spodním panelu obsahuje spoje linek a výkony vozidel ve dvou tabulkách, jak je tiskne
dopravní podnik:

- **linkový jízdní řád** (karta **Linkový**) má zastávky v řádcích a spoje ve sloupcích, vždy pro jeden směr;
- **vozový jízdní řád** (karta **Vozový**) ukazuje, co dělá každé vozidlo celý den, od výjezdu z vozovny po
  návrat.

Píše se do nich jako v tabulkovém procesoru a spoje z libovolné části dne pak mohou jet ve 3D pohledu jako
[několik vlaků najednou](05-kinematic-playback.md#několik-vlaků-najednou). Jízdní řád je součástí projektu a každá
jeho změna je jeden krok historie.

![Vozový jízdní řád: první výkon se svými spoji, odjezdy, příjezdy a obraty, pod tabulkou souhrn dne](../img/39-timetables.png)

Více místa získáte volbou **Zobrazení ▾ ▸ Vlastní okno**. Stejný příkaz tabulku vrátí zpět.

## Příklad

Tramvajová linka s pěti zastávkami, spoj každých deset minut od 6:00 do 8:00 v obou směrech a vozidla pro ni.

1. Otevřete kartu **Jízdní řád**, klikněte na **Nový jízdní řád…**, zadejte název a klikněte na **Vytvořit**.
   Otevře se dialog **Nová linka**.
2. Zapište číslo `4` a tento seznam zastávek. Za středníkem je jízdní doba od předchozí zastávky v minutách.
   Seznam zkopírovaný ze dvou sloupců tabulkového procesoru lze vložit rovnou.

   ```
   Mlýn
   Tržiště; 2
   Nádraží; 3
   Škola; 1:30
   Pod Lesem; 2
   ```

   Volbu **Spoje jedou zpět přes stejné zastávky** nechte zapnutou a klikněte na **Přidat**.
3. Klikněte na **Přidat spoje…**. Dialog nabídne odjezdy od 6:00 do 8:00 v intervalu 10 minut s čísly 1, 3, 5 a tak
   dále a vypíše 13 spojů, které vzniknou. Klikněte na **Přidat**.
4. V tabulce stiskněte **Ctrl+A** a zvolte **Spoje ▾ ▸ Kopírovat do opačného směru…**. Při obratu 5 minut odjíždí
   spoj 2 ze zastávky Pod Lesem v 6:13:30, pět minut po příjezdu spoje 1.
5. Spoj 7 má odjíždět o dvě minuty později: přejděte na jeho 6:30, napište `632` a stiskněte **Enter**. Ostatní časy
   spoje se posunou s ním.
6. Otevřete kartu **Vozový** a klikněte na **Sestavit výkony…**. Dialog oznámí, kolik vozidel den vyžaduje, ještě než
   se cokoli uloží. Klikněte na **Sestavit výkony**.

Řádek pod tabulkou ukazuje počet spojů, vozidel a výkonů, vozové hodiny a kilometry daného dne.

## Zápis do tabulky

| Klávesa | Co dělá |
|---|---|
| Šipky, Tab, Enter | Pohyb; šipky se Shiftem vybírají oblast |
| Ctrl+šipka, Home, End, Ctrl+A | Přejde na konec vyplněných buněk, do prvního nebo posledního sloupce; vybere vše |
| F2 nebo dvojklik | Upraví text v buňce; psaním se text nahradí |
| Esc | Ponechá buňku, jak byla |
| Ctrl+C, Ctrl+X, Ctrl+V | Kopíruje, vyjme a vloží, i z tabulkového procesoru a do něj |
| Ctrl+D | Vyplní oblast dolů podle prvního řádku, jediný řádek doprava |
| Ctrl+Enter | Zapíše psaný text do celé oblasti |
| Delete | Vyprázdní buňky; u celých sloupců nebo řádků odebere spoje, zastávky nebo výkony |

- Půl sedmé je `630`, `6:30` nebo `6.30`. Po půlnoci se počítá dál: `25:10` je deset minut po jedné následující noci
  a den končí v 30:00.
- `|` znamená, že spoj zastávkou projíždí. Prázdná buňka na konci znamená, že spoj končí před ní.
- `+5` napsané na oblast ji posune o pět minut, `-5` zpět, `+30s` o půl minuty.
- Chybná hodnota zůstane v buňce červeně, důvod je pod tabulkou a nikdy se neuloží.
- Písmena a čísla na okrajích vybírají celý sloupec nebo řádek. Pravé tlačítko nabídne příkazy.

**V linkovém jízdním řádu** jede spoj podle plánovaných časů linky ve sloupcích **min** (od předchozí zastávky) a
**pobyt s**, dokud nezapíšete jiné. Čas první zastávky posune takový spoj celý; jiná buňka změní jen svou zastávku a
spoj má od té chvíle vlastní časy. Čas zapsaný do šedých sloupců vpravo přidá spoj, název v posledním řádku přidá
zastávku. Do řádku **Dny** patří značky typů dnů, například `P So`; mění se v příkazu **Typy dnů…** v nabídce s
názvem jízdního řádu.

**Ve vozovém jízdním řádu** přesunete spoj do jiného výkonu zapsáním jeho čísla do sloupce **Pořadí**, nebo tažením
za úchyt vlevo. Nové číslo založí nový výkon, prázdná buňka spoj z výkonu vyjme. Spoje bez výkonu jsou na konci
tabulky. Do prvního řádku výkonu zapište, kdy vozidlo z vozovny vyjíždí a kdy se vrací.

## Časy z vypočítané jízdy

**Linka ▾ ▸ Časy z jízdy…** převezme zastávky a plánované časy z vypočítané jízdy a zaokrouhlí je nahoru na zvolený
krok, takže žádný spoj není plánován rychleji, než vozidlo dokáže jet. Převzít je může i nová linka: zvolte její
**Jízdu tam**.

**Jako vlaky…** vytvoří plán ze spojů, které odjíždějí v zadané části dne, například od 7:00 do 8:00, a otevře ho na
kartě **Vlaky**. Zobrazit lze jen směr, který má jízdu. Vynechané spoje vypíše stavový řádek.

## Co najde kontrola

**Vady** otevřou seznam vedle tabulky; kliknutím přejdete na buňku, která má v rohu malou značku. Kontrola najde časy,
které jdou zpět, spoj rychlejší než jeho jízda, dva spoje se stejným číslem, spoj bez výkonu a ve výkonu spoje, které
se překrývají, spoj, který začíná jinde, než předchozí skončil, a obrat kratší než nejkratší povolený.

## Soubory

**Exportovat…** a **Importovat…** jsou v nabídce s názvem jízdního řádu.

- **Sešit (XLSX)** a **Tabulka (CSV)** obsahují obě tabulky tak, jak je vidíte. Můžete je upravit v tabulkovém
  procesoru a načíst zpět.
- **GTFS**, otevřený výměnný formát, přenáší jízdní řády do vyhledávačů spojení a jiných programů a z nich.
- **PDF** slouží k tisku.

Po importu dialog vypíše každý řádek, který se nepodařilo načíst, i s důvodem. **Načíst do otevřeného jízdního řádu**
nahradí linky a výkony se stejnými čísly a ostatní ponechá.

---

Předchozí: [Kabely a jejich zapojení](37-cables.md) · Další: [Jak je to přesné?](40-accuracy.md)
