# 39. Jízdní řády

[Obsah](index.md) · [English](../en/39-timetables.md)

Karta **Jízdní řád** ve spodním panelu ukazuje spoje linek a výkony vozidel ve dvou tabulkách, uspořádaných
jako tištěné jízdní řády dopravních podniků:

- **linkový jízdní řád** (přepínač **Linkový**) má zastávky v řádcích a spoje ve sloupcích, vždy pro jeden směr;
- **vozový jízdní řád** (přepínač **Vozový**) ukazuje, co dělá každé vozidlo celý den, od výjezdu z vozovny po
  návrat.

Do tabulek se píše jako v tabulkovém procesoru. Spoje z libovolné části dne pak můžete pustit ve 3D pohledu
jako [několik vlaků najednou](05-kinematic-playback.md#několik-vlaků-najednou). Jízdní řád je součástí
projektu a každá jeho změna je jeden krok historie.

![Vozový jízdní řád: první výkon se svými spoji, odjezdy, příjezdy a obraty, pod tabulkou souhrn dne](../img/39-timetables.png)

Vedle přepínače zvolíte linku, směr a dny, všechny ostatní příkazy jsou v nabídce **⋯** na konci řádku. Víc místa
získáte tlačítkem **V okně** v řádku karet. Zavřením okna se tabulka vrátí do panelu.

## Příklad

Příklad sestaví jízdní řád tramvajové linky s pěti zastávkami: spoje každých deset minut od 6:00 do 8:00 v
obou směrech a vozidla pro ně.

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
4. V tabulce stiskněte `Ctrl+A` a zvolte **⋯ ▸ Spoje ▸ Kopírovat do opačného směru…**. Při obratu 5 minut
   odjíždí spoj 2 ze zastávky Pod Lesem v 6:13:30, pět minut po příjezdu spoje 1.
5. Spoj 7 má odjíždět o dvě minuty později: přejděte na jeho čas 6:30, napište `632` a stiskněte `Enter`.
   Ostatní časy spoje se posunou stejně.
6. Přepněte na **Vozový** a klikněte na **Sestavit výkony…**. Ještě než se cokoli uloží, dialog oznámí,
   kolik vozidel je na daný den potřeba. Klikněte na **Sestavit výkony**.

Řádek pod tabulkou ukazuje počet spojů a vozidel a vozové hodiny daného dne. Když na něj ukážete, uvidíte i
výkony a kilometry.

## Zápis do tabulky

| Klávesa | Co dělá |
|---|---|
| Šipky, `Tab`, `Enter` | Pohyb v tabulce; šipky se stisknutou klávesou `Shift` vybírají oblast |
| `Ctrl`+šipka, `Home`, `End`, `Ctrl+A` | Přejde na konec vyplněných buněk, do prvního nebo posledního sloupce; `Ctrl+A` vybere vše |
| `F2` nebo dvojklik | Upraví text v buňce; začnete-li rovnou psát, text se nahradí |
| `Esc` | Ponechá buňku, jak byla |
| `Ctrl+C`, `Ctrl+X`, `Ctrl+V` | Kopíruje, vyjme a vloží, i z tabulkového procesoru a do něj |
| `Ctrl+D` | Vyplní oblast dolů podle prvního řádku, jediný řádek doprava |
| `Ctrl+Enter` | Zapíše psaný text do celé oblasti |
| `Ctrl+S` | Převezme text z otevřené buňky a uloží projekt, i ve vlastním okně tabulky |
| `Delete` | Vyprázdní buňky; u celých sloupců nebo řádků odebere spoje, zastávky nebo výkony |

- Půl sedmé je `630`, `6:30` nebo `6.30`. Po půlnoci se počítá dál: `25:10` je deset minut po jedné následující noci
  a den končí v 30:00. Spoji, který odjel ve 23:50, můžete u další zastávky napsat i `0:02`; zapíše se 24:02.
- Znak `|` znamená, že spoj zastávkou projíždí. Prázdná buňka na konci znamená, že spoj končí před ní.
- Vyberte oblast a napište `+5`: časy se posunou o pět minut. `-5` je posune zpět, `+30s` o půl minuty.
- Chybná hodnota zůstane v buňce s červenou značkou a neuloží se. Důvod je pod tabulkou.
- Kliknutím na písmeno nebo číslo na okraji vyberete celý sloupec nebo řádek. Příkazy nabídne pravé tlačítko
  myši.

V linkovém jízdním řádu jede spoj podle plánovaných časů linky ve sloupcích **min** (od předchozí zastávky) a
**pobyt s**, dokud nezapíšete jiné. Změníte-li u takového spoje čas první zastávky, posune se celý. Změna v
jiné buňce platí jen pro její zastávku a spoj má od té chvíle vlastní časy. Časem zapsaným do šedých sloupců
vpravo přidáte spoj, názvem v posledním řádku zastávku. Do řádku **Dny** patří značky typů dnů, například `P
So`; mění se v příkazu **⋯ ▸ Jízdní řád ▸ Typy dnů…**.

Jízdní řád z tabulkového procesoru zkopírujte i s názvy zastávek v prvním sloupci a s čísly spojů v prvním řádku.
Každý čas se pak vloží ke své zastávce a svému spoji, ať vkládáte kamkoli, a nové číslo přidá spoj. Na velikosti
písmen a diakritice v názvech nezáleží. Když linka některou zastávku nemá, nevloží se nic a stavový řádek ji
vypíše. Než vložení přidá zastávky, program se zeptá.

Ve vozovém jízdním řádu přesunete spoj do jiného výkonu tak, že číslo výkonu zapíšete do sloupce **Pořadí**,
nebo tažením za úchyt vlevo. Nové číslo založí nový výkon, prázdná buňka spoj z výkonu vyjme. Spoje bez výkonu
jsou na konci tabulky. Do prvního řádku výkonu zapište, kdy vozidlo z vozovny vyjíždí a kdy se vrací.

## Časy z vypočítané jízdy

**⋯ ▸ Linka ▸ Časy z jízdy…** převezme zastávky a plánované časy z vypočítané jízdy a zaokrouhlí je nahoru na
zvolený krok, takže žádný spoj není plánován rychleji, než vozidlo dokáže jet. Převzít je může i nová linka:
zvolte pro ni **Jízda tam**.

**⋯ ▸ Jako vlaky…** vytvoří plán ze spojů, které odjíždějí v zadané části dne, například od 7:00 do 8:00, a otevře ho na
kartě **Vlaky**. Zobrazit lze jen směr, který má jízdu. Vynechané spoje vypíše stavový řádek:
zvlášť ty, které nemají jízdu, a ty, které jedou jen po části linky.

## Co najde kontrola

Když kontrola něco najde, tlačítko **Nálezy** pod tabulkou otevře seznam vedle ní; kliknutím přejdete na buňku, která má v rohu malou značku. Kontrola
najde časy, které jdou pozpátku, spoje rychlejší než jejich vypočítaná jízda, dva spoje se stejným číslem a
spoje bez výkonu. Ve výkonu najde spoje, které se překrývají, spoj, který začíná jinde, než předchozí skončil,
a obrat kratší než nejkratší povolený.

## Soubory

**Exportovat…** a **Importovat…** jsou v nabídce **⋯ ▸ Jízdní řád**.

- **Sešit (XLSX)** a **Tabulka (CSV)** obsahují obě tabulky tak, jak je vidíte. Můžete je upravit v tabulkovém
  procesoru a načíst zpět.
- **Otevřený výměnný formát (GTFS)** používají vyhledávače spojení a jiné programy k výměně jízdních řádů.
- **PDF** slouží k tisku.

Volba **Načíst do otevřeného jízdního řádu** je zapnutá, když je soubor exportem tohoto jízdního řádu. Spoje a výkony
ze souboru nahradí ty se stejnými čísly. Co v souboru není, zůstane: jiné linky, druhý směr i jiné dny. Dialog
vypíše, kolik spojů, zastávek, linek a výkonů se přidalo, změnilo a smazalo. **Než import něco smaže, zeptá se** a
vypíše, co to bude.

- Buňka, kterou nelze přečíst, ponechá v jízdním řádu původní hodnotu. Dialog ji uvede s listem, řádkem a sloupcem.
  Kdyby se kvůli ní měl smazat spoj, zastávka nebo výkon, neimportuje se nic, dokud ji neopravíte.
- V tabulkovém procesoru můžete čas psát jako tady: `630`, `6:30` nebo `7.05`. Jízdní doba je v minutách: `2` nebo
  `0:02:00`. Celé číslo zapsané jako pobyt jsou sekundy.
- Časy měňte v listu **linky**. Čas změněný jen v listu **vozového jízdního řádu** nic nezmění a dialog takové
  spoje vypíše.

---

Předchozí: [Práce v týmu](38-working-in-a-team.md) · [Obsah](index.md) · Další: [Jak je to
přesné?](40-accuracy.md)
