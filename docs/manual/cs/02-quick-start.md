# 2. Rychlý start

[Obsah](index.md) · [English](../en/02-quick-start.md)

Tato kapitola provede jedním celým prvním sezením: od prázdného okna až k uloženému projektu, ve kterém jede
vlak po skutečné trati. Používá ukázku, která je součástí zdrojového kódu, trať Kralupy nad Vltavou –
Neratovice:

```text
<checkout>\backend\tests\fixtures\kralupy\kralupy_neratovice_092.coypu
```

Soubor je projekt programu COYPU. Obsahuje trasu (vytvořenou programem COYPU Feeder) a simulovanou jízdu
vlaku (vypočtenou programem COYPU).

Než začnete, dokončete nastavení podle [kapitoly 1](01-installation.md) a vytvořte si mimo složku
`<checkout>` složku pro vlastní data, například `${COYPU_DATA}\Projects`.

## Úvodní karta

Dokud není otevřen žádný projekt, je ve 3D pohledu karta **Začátek**:

![Prázdné okno s kartou Začátek ve 3D pohledu: nový projekt, otevřít, otevřít ukázku a příručka](../img/02-start.png)

- **Nový projekt…** založí projekt ([kapitola 13](13-starting-a-design.md)) a **Otevřít…**
  otevře projekt, který už máte.
- **Otevřít ukázku** otevře ukázkovou jízdu této kapitoly jedním krokem místo kroků 3 až 5
  níže. Tlačítko je tu jen tehdy, když aplikace běží ze zdrojového kódu.
- **Nedávné projekty** uvádí až pět projektů, nejnovější první. Projekt, jehož soubor už
  neexistuje, je označen *(soubor chybí)*; kliknutím ho ze seznamu odeberete.
- **Příručka (F1)** otevře tuto příručku. Klávesa `F1` ji otevře z kteréhokoli okna aplikace. Stavový
  řádek uvede, kde soubor příručky leží, pro případ, že ho žádný program v počítači otevřít neumí.

Klávesou `Tab` přecházíte mezi tlačítky, klávesou `Enter` tlačítko stisknete. Karta zmizí, jakmile je projekt otevřen.

## Otevření ukázkové jízdy

1. Spusťte aplikaci skriptem `tools\run_dev.ps1`.
2. Počkejte, až bude ve stavovém řádku **Backend: připraven**. Dokud není otevřen žádný projekt, jsou příkazy,
   které ho potřebují, zašedlé a důvod uvádí jejich nápověda.
3. Klikněte na **Otevřít jízdu…** ve skupině **Soubor** na pásu karet.
4. V souborovém dialogu **Otevřít jízdu COYPU** přejděte do složky `<checkout>\backend\tests\fixtures\kralupy`.
5. Vyberte soubor `kralupy_neratovice_092.coypu` a potvrďte.
6. Počkejte, dokud je zobrazeno okno *Otevírá se kralupy_neratovice_092…*. Potom 3D pohled ukáže kolej a na ní
   vlak.

![Okno COYPU Builder s otevřenou ukázkovou jízdou: pás karet, panel Vrstvy, 3D pohled s vlakem na koleji, panel Inspektor, časová osa a stavový řádek](../img/02-main-window.png)

*Okno po otevření ukázkové jízdy. Vlak je obecný model vytvořený z rozměrů a barvy vozidla (viz
[kapitola 5](05-kinematic-playback.md#jak-vozidla-vypadají)).*

Zkontrolujte, co okno ukazuje:

- Stavový řádek uvádí **Projekt: Bez názvu**, **Souř. systém: EPSG:5514** a **Trasa: Track 1, 18,18 km**.
- Panel **Vrstvy** (Layers) uvádí **Track 1** pod položkou **Kolej**.
- Panel **Inspektor** (Inspector) ukazuje projekt: jeho název, souřadnicový systém, **Základní bod** a **Obsah**
  (*1 trasa · 2 jízdy · 0 zdrojů*). Pohled přehrává první jízdu.
- Karta **Časová osa** (Timeline) pod 3D pohledem ukazuje jízdu: průběh rychlosti, zastavení jako oranžové
  značky a celkovou dobu jízdy (*19:19,1*).

## Přehrání jízdy

1. Stiskněte mezerník nebo klikněte na tlačítko přehrávání na kartě **Časová osa**. Vlak se
   rozjede a údaje ukazují čas, staničení (*km …*) a rychlost (*km/h*).
2. Otevřete seznam rychlosti přehrávání vedle ovládacích tlačítek (ukazuje **1×**) a zvolte **8×**. Jízda
   se nyní přehrává osmkrát rychleji.
3. Klikněte kamkoli na lištu jízdy pod tlačítky; přehrávání skočí na tento okamžik jízdy.
4. Stiskněte `Ctrl+šipka vpravo` a přehrávání skočí na příští zastávku.
5. Dalším stisknutím mezerníku přehrávání pozastavíte.

## Rozhlédnutí

1. Táhněte ve 3D pohledu levým tlačítkem myši; kamera se otáčí kolem vlaku.
2. Kolečkem myši pohled přibližujete a oddalujete.
3. Tažením prostředním tlačítkem myši posunete pohled do strany.
4. Klikněte na **U trati** ve skupině **Zobrazení** nebo stiskněte `2`. Stojíte teď vedle koleje a
   sledujete projíždějící vlak.
5. Klikněte na **Kabina** nebo stiskněte `3`; sedíte na místě řidiče čelního vozidla. **Čelo**
   (`4`) ukáže tutéž trať bez čehokoli ve výhledu.
6. Klikněte na **Orbit** nebo stiskněte `1` a vrátíte se ke kameře, která se otáčí kolem vlaku.

## Barevné zobrazení geometrie

1. Klikněte na tlačítko režimu ve skupině **Zobrazení**; ukazuje aktuální režim, **Realistický ▾**.
2. V seznamu zvolte **Diagnostika**. Kolej je nyní obarvena podle křivosti a vlevo dole ve 3D pohledu se objeví
   legenda.
3. Otevřete seznam znovu a zvolte **Sklon**; kolej se obarví podle sklonu. (Ukázková trať nemá převýšení,
   takže volba **Převýšení** by ukázala jen poznámku *Trasa nemá převýšení.*)
4. Otevřete seznam ještě jednou a zvolte **Realistický**; vrátíte se k běžnému obrazu.

## Uložení projektu

1. Klikněte na **Uložit jako…** ve skupině **Soubor** nebo stiskněte `Ctrl+Shift+S`.
2. V dialogu **Uložit projekt jako** přejděte do své datové složky, například `${COYPU_DATA}\Projects`. Nevolte
   složku uvnitř `<checkout>`.
3. Zadejte název souboru, například `kralupy`, a potvrďte. Přípona `.coypub` se doplní sama.
4. Počkejte na hlášení **Uloženo: kralupy** ve stavovém řádku.

Výsledkem je soubor `kralupy.coypub`. Obsahuje trasu, jízdu i vlak, takže soubor `.coypu` už k další práci
nepotřebujete. Titulek okna i stavový řádek nyní ukazují název projektu *kralupy*. Příště projekt otevřete
tlačítkem **Otevřít…** (`Ctrl+O`) nebo ze seznamu **Nedávné**.

## Kam dál

- Doplňte krajinu kolem trati: [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md).
- Otevřete vlastní trať: [Projekty, trasy a základní bod projektu](03-projects-and-alignments.md).
- Naučte se ovládat přehrávání: [Přehrávání jízdy vlaku](05-kinematic-playback.md).

---

Předchozí: [Zprovoznění ze zdrojového kódu](01-installation.md) · Další:
[Projekty, trasy a základní bod projektu](03-projects-and-alignments.md)
