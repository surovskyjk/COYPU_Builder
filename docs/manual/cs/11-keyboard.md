# 11. Klávesnice

[Obsah](index.md) · [English](../en/11-keyboard.md)

Celé okno lze ovládat z klávesnice. Okno se dělí na oblasti a klávesy přijímá vždy jen jedna z nich: ta, která
má **fokus**. Výchozí je pohled.

| Oblast | Jak se do ní dostanete | Co obsahuje |
|---|---|---|
| **Pohled** | `Esc`, nebo kliknutí do 3D pohledu | Přehrávání, klávesy kamer a klávesy pohledu |
| **Vrstvy** | `F6` | Strom vrstev a posuvníky neprůhlednosti |
| **Inspektor** | `F6` | Pole a tlačítka vybraného objektu |
| **Jízda** | `F6` | Karty pod pohledem a na kartě **Jízda** tlačítka přehrávání, rychlost, tlačítko s volbou vlaku a pás trati |
| **Mapa** | `F6` | Tlačítka mapy a údajů, dokud je vidět mapa nebo její tlačítko |
| **Začátek** | `F6` | Tlačítka [úvodní karty](02-quick-start.md#úvodní-karta), dokud není otevřen projekt |

`F6` přesune fokus do další oblasti a `Shift+F6` do předchozí; za poslední oblastí následuje zase první. Oblast
s fokusem má tenký obrys, i pohled, když přijímá klávesy.

`Tab` přechází mezi ovládacími prvky oblasti, která má fokus, a za posledním pokračuje zase prvním; oblast nikdy
neopustí. `Esc` vrátí fokus do pohledu z kterékoli oblasti, stejně jako kliknutí do 3D pohledu.

## Klávesy podle oblasti

**Pohled.** Klávesy fungují, jen když má fokus pohled.

| Klávesa | Co dělá |
|---|---|
| Mezerník | Spustí jízdu, nebo ji pozastaví |
| Šipka vlevo, šipka vpravo | Posune jízdu zpět nebo vpřed o 1 s |
| `Shift+šipka vlevo`, `Shift+šipka vpravo` | Přeskočí zpět nebo vpřed o 10 s |
| `Ctrl+šipka vlevo`, `Ctrl+šipka vpravo` | Přejde na předchozí nebo na další zastavení |
| `Home`, `End` | Přejde na začátek nebo na konec jízdy |
| `[`, `]` | Zpomalí nebo zrychlí přehrávání |
| `1`, `2`, `3`, `4` | Kamera **Volně**, **Od trati**, **Z kabiny**, **Čelo** |
| `F` | Kamera sleduje vlak; v kabině a před vlakem vrátí pohled dopředu |
| `V` | Přepíná režim zobrazení (**Realistický**, **Drátový model**, **Rentgen**, **Diagnostika**, **Kontroly**) |
| `B` | Zobrazí nebo skryje hranice zdrojů |
| `N` | Zobrazí nebo skryje [mapu a údaje o trati](04-viewport-and-navigation.md#mapa-a-údaje-o-trati) |
| Klávesa Nabídka, `Shift+F10` | Otevře [kruhovou nabídku](#kruhová-nabídka) pro vybraný prvek |

`Delete` a `Ctrl+Shift+D` fungují i z oblasti Vrstvy (viz níže). Šipky posouvají jízdu jen v pohledu. V panelech
**Vrstvy** a **Inspektor** posouvají výběr nebo fokus uvnitř oblasti.

**Vrstvy.**

| Klávesa | Co dělá |
|---|---|
| Šipka nahoru, šipka dolů | Vybere řádek; vybraný prvek ukáže Inspektor |
| `Enter`, dvojklik | U řádku trasy přeletí kamera na její začátek; u ostatních řádků se nic nestane |
| Mezerník | Přepne ikonu oka: zobrazí nebo skryje vrstvu, terén nebo snímky na řádku |
| `Shift+Enter` | U řádku s výstražnou značkou otevře seznam nálezů tohoto objektu |
| Šipka vlevo | Sbalí otevřenou skupinu; u řádku pod skupinou vybere tuto skupinu |
| Šipka vpravo | Rozbalí sbalenou skupinu |
| `Delete` | Odstraní vybraný zdroj, až po potvrzení |
| `Ctrl+Shift+D` | Otevře okno **Zdroje dat**, když je ve stavovém řádku jeho tlačítko |
| Písmena | Hledání podle písmen: vybere další řádek, jehož název začíná daným písmenem |

Sbalená skupina zůstane sbalená, i když se strom znovu sestaví. Klávesy, které v pohledu ovládají přehrávání
(šipky a mezerník), v oblasti **Vrstvy** přehrávání neovládají.

**Inspektor.** `Tab` přechází mezi poli a tlačítky. `Enter` potvrdí textové pole. `Esc` zruší rozpracovanou
úpravu a vrátí fokus do pohledu. `F6` opustí textové pole a zahodí, co jste do něj napsali; chcete-li změnu
zachovat, stiskněte nejdřív `Enter`.

**Jízda.** `Tab` přechází mezi tlačítky přehrávání, seznamem rychlostí, tlačítkem **Vlak, opakování a přejezdy** a pásem trati. Na
pásu posunete šipkou vlevo a vpravo jízdu o 1 s. `Enter` na tlačítku otevře volbu vlaku, filtr a opakování; `Tab` mezi nimi
přechází a `Esc` je zavře. Ve
výběru jízdy otevřete klávesou `Enter` seznam, šipkami nahoru a dolů zvolíte jízdu a klávesou `Enter` volbu
potvrdíte. Tabulky na kartě **Jízdní řád** mají
[vlastní klávesy](39-timetables.md#zápis-do-tabulky) jako tabulkový procesor.

## Zkratky pro soubory, vrácení změn a nastavení

Fungují v každé oblasti, pokud nemá fokus textové pole a není otevřený dialog ani nabídka. `Ctrl+K` funguje i z textového pole.

| Klávesa | Co dělá |
|---|---|
| `F1` | [Příručka](02-quick-start.md#úvodní-karta), z kteréhokoli okna |
| `Ctrl+K` | [Pole příkazů](04-viewport-and-navigation.md#pole-příkazů): najde příkazy, objekty, zastavení a staničení |
| `Ctrl+N` | Nový projekt |
| `Ctrl+O` | Otevřít projekt |
| `Ctrl+S` | Uložit projekt |
| `Ctrl+Shift+S` | Uložit projekt jako |
| `Ctrl+Z` | Vrátí poslední změnu |
| `Ctrl+Y`, `Ctrl+Shift+Z` | Provede vrácenou změnu znovu |
| `Ctrl+I` | Importovat zdroje |
| `Ctrl+E` | Exportovat obálku |
| `Ctrl+,` | Nastavení |
| `M` | Nástroj měření (viz [Měření](23-measure.md)) |
| `Ctrl+Shift+P` | Ukáže stránku listů, nebo opět 3D pohled (viz [Výkresy](25-drawings.md)) |

Na stránce listů `Ctrl+0` ukáže celý list a `Ctrl+=` a `Ctrl+-` přibližují a oddalují. Kolečkem myši
přibližujete k ukazateli a prostředním tlačítkem, nebo mezerníkem s levým tlačítkem, list posouváte.

Dokud je otevřený dialog nebo nabídka, `F6` fokus nepřesune a klávesy pohledu nedělají nic. Nejdřív
dialog nebo nabídku zavřete.

## Kruhová nabídka

Otevřete ji pravým tlačítkem ve 3D pohledu, klávesou **Nabídka** nebo `Shift+F10` ([kapitola
4](04-viewport-and-navigation.md#kruhová-nabídka-pravého-tlačítka)). Dokud je otevřená, patří jí všechny
klávesy.

| Klávesa | Co dělá |
|---|---|
| Šipka vpravo, šipka dolů | Další ikona po směru hodinových ručiček |
| Šipka vlevo, šipka nahoru | Předchozí ikona |
| `Enter`, mezerník | Zvolí ikonu, nebo otevře její vlastní kruh |
| `1` až `8` | Zvolí první až osmou ikonu, po směru hodinových ručiček od horní |
| `Backspace` | Vrátí se z druhého kruhu |
| `Esc` | Kruh zavře |

## Dobré vědět

- Po kliknutí na tlačítko přehrávání nebo na pás trati zůstane fokus v pohledu, takže šipky a mezerník dál
  ovládají jízdu.
- Kliknutím na řádek nebo oko v panelu **Vrstvy**, nebo na ovládací prvek v **Inspektoru**, přesunete fokus do
  dané oblasti. Kliknutím do 3D pohledu nebo klávesou `Esc` ho vrátíte do pohledu.

---

Předchozí: [Řešení problémů](10-troubleshooting.md) · [Obsah](index.md) · Další:
[Úprava trasy](12-editing-an-alignment.md)
