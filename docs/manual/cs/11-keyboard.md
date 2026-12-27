# 11. Klávesnice

[Obsah](index.md) · [English](../en/11-keyboard.md)

Celé okno lze ovládat z klávesnice. Okno má tyto **oblasti zaostření** a v daném okamžiku přijímá klávesy
jedna z nich. Výchozí je pohled.

| Oblast | Jak se do ní dostanete | Co obsahuje |
|---|---|---|
| **Pohled** | Escape, nebo klik do 3D pohledu | Přehrávání, klávesy kamer a klávesy pohledu |
| **Vrstvy** | F6 | Strom vrstev a posuvník průhlednosti |
| **Inspektor** | F6 | Pole a tlačítka vybraného objektu |
| **Časová osa** | F6 | Pruh časové osy: tlačítka přehrávání, řádek posuvníku, rychlost a výběr běhu |
| **Start** | F6 | Tlačítka [úvodní karty](02-quick-start.md#úvodní-karta), dokud není otevřen projekt |

F6 přesune zaostření na další oblast a Shift+F6 na předchozí; pořadí se na obou koncích obtéká. Zaostřená
oblast má tenký obrys a stavový řádek ukazuje **View**, když mají klávesy pohledy.

Tab se přesouvá mezi ovládacími prvky oblasti, ve které je zaostření, a na konci se obtéká. Tab oblast
nikdy neopustí. Escape vrátí zaostření do pohledu z kterékoli oblasti, stejně jako klik do 3D pohledu.

## Klávesy podle oblasti

**Pohled.** Působí jen tehdy, když má pohled zaostření.

| Klávesa | Co dělá |
|---|---|
| Mezerník | Spustí běh, nebo ho pozastaví |
| Vlevo, Vpravo | Posune běh zpět nebo vpřed o 1 s |
| Shift+Vlevo, Shift+Vpravo | Přeskočí zpět nebo vpřed o 10 s |
| Ctrl+Vlevo, Ctrl+Vpravo | Přejde na předchozí nebo na další zastávku |
| Home, End | Přejde na začátek nebo na konec běhu |
| `[`, `]` | Zpomalí nebo zrychlí rychlost přehrávání |
| 1, 2, 3 | Kamera Orbit, Wayside, Cab |
| F | Kamera sleduje vlak |
| V | Přepíná režim zobrazení (Realistic, Wireframe, X-ray, Diagnostics, Checks) |
| B | Zobrazí nebo skryje hranice zdrojů |
| Klávesa Nabídka, Shift+F10 | Otevře [kruhovou nabídku](#kruhová-nabídka) pro vybraný prvek |

Delete a Ctrl+Shift+D fungují i z oblasti Vrstvy (viz níže). Šipky posouvají běh jen v pohledu. Ve vrstvách a v inspektoru posouvají výběr nebo zaostření uvnitř oblasti.

**Vrstvy.**

| Klávesa | Co dělá |
|---|---|
| Nahoru, Dolů | Vybere řádek; volba se stane výběrem, který ukazuje inspektor |
| Enter, dvojklik | U řádku osy zaletí kamera na začátek osy; u ostatních řádků se nic nestane |
| Mezerník | Zobrazí nebo skryje oko řádku (vrstvu, nebo zdroj terénu či ortofota) |
| Vlevo | Sbalí otevřenou skupinu; u řádku pod skupinou vybere tuto skupinu |
| Vpravo | Rozbalí sbalenou skupinu |
| Delete | Odstraní vybraný zdroj, až po potvrzení |
| Ctrl+Shift+D | Otevře panel datových zdrojů, když stavový řádek ukazuje jeho tlačítko |
| Písmena | Hledání podle písmen: vybere další řádek, jehož název začíná daným písmenem |

Sbalená skupina zůstane sbalená, i když se strom znovu sestaví. Klávesy, které posouvají běh v pohledu (šipky
a mezerník jako přehrávání), v oblasti Vrstvy nic nedělají.

**Inspektor.** Tab se přesouvá mezi poli a tlačítky. Enter potvrdí textové pole. Escape zruší rozpracovanou
úpravu a vrátí zaostření do pohledu. F6 opustí textové pole a zahodí to, co se v něm napsalo; chcete-li
změnu zachovat, stiskněte nejdřív Enter.

**Časová osa.** Tab se přesouvá mezi tlačítky přehrávání, řádkem posuvníku, ovládáním rychlosti a výběrem
běhu. Na řádku posuvníku posunou Vlevo a Vpravo běh o 1 s. Přepínač smyčky je jedno z tlačítek přehrávání. Ve výběru běhu otevře Enter seznam, Nahoru
a Dolů vyberou běh a Enter volbu potvrdí. Tabulky na kartě **Jízdní řád** mají
[vlastní klávesy](39-timetables.md#zápis-do-tabulky) jako tabulkový procesor.

## Zkratky souborů, kroku zpět a nastavení

Fungují v každé oblasti, kromě případu, kdy má zaostření textové pole nebo je otevřený dialog či nabídka.

| Klávesa | Co dělá |
|---|---|
| F1 | [Příručka](02-quick-start.md#úvodní-karta), z kteréhokoli okna |
| Ctrl+N | Nový projekt |
| Ctrl+O | Otevřít projekt |
| Ctrl+S | Uložit projekt |
| Ctrl+Shift+S | Uložit projekt jako |
| Ctrl+Z | Vrátí poslední změnu |
| Ctrl+Y, Ctrl+Shift+Z | Provede vrácenou změnu znovu |
| Ctrl+I | Importovat zdroje |
| Ctrl+E | Exportovat obálku |
| Ctrl+, | Nastavení |
| M | Nástroj měření (viz [Měření](23-measure.md)) |
| Ctrl+Shift+P | Ukáže stránku listů, nebo opět 3D pohled (viz [Výkresy](25-drawings.md)) |

Na stránce listů Ctrl+0 ukáže celý list a Ctrl+= a Ctrl+- přibližují a oddalují. Kolečko myši přibližuje kolem
ukazatele a prostřední tlačítko, nebo mezerník s levým tlačítkem, list posouvá.

Dokud je otevřený dialog nebo nabídka, F6 zaostření nepřesune a klávesy pohledu nedělají nic. Nejdřív
dialog nebo nabídku zavřete.

## Kruhová nabídka

Otevřete ji pravým tlačítkem ve 3D pohledu, klávesou **Nabídka** nebo **Shift+F10**
([kapitola 4](04-viewport-and-navigation.md#kruhová-nabídka-pravého-tlačítka)). Dokud je otevřená, patří jí všechny klávesy.

| Klávesa | Co dělá |
|---|---|
| Vpravo, Dolů | Další ikona po směru hodinových ručiček |
| Vlevo, Nahoru | Předchozí ikona |
| Enter, Mezerník | Zvolí ikonu, nebo otevře její vlastní kruh |
| 1 až 8 | Zvolí první až osmou ikonu, po směru hodinových ručiček od horní |
| Backspace | Vrátí se z druhého kruhu |
| Escape | Kruh zavře |

## Dobré vědět

- Klik na tlačítko přehrávání nebo na řádek posuvníku nevezme klávesy pohledu. Šipky a mezerník pak dál
  působí na běh.
- Klik na řádek nebo oko ve vrstvách, nebo na ovládací prvek v inspektoru, přesune zaostření do dané oblasti.
  Klik do 3D pohledu nebo Escape vrátí klávesy do pohledu.

---

Předchozí: [Řešení problémů](10-troubleshooting.md) · [Obsah](index.md) · Další:
[Úprava trasy](12-editing-an-alignment.md)
