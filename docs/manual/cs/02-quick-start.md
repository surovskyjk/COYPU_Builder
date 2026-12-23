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

Dokud není otevřen žádný projekt, je ve 3D pohledu karta **Start** (začátek):

![Prázdné okno s kartou Start ve 3D pohledu: nový projekt, otevřít, otevřít ukázku a příručka](../img/02-start.png)

- **New project…** (nový projekt) založí projekt ([kapitola 13](13-starting-a-design.md)) a **Open…** (otevřít)
  otevře projekt, který už máte.
- **Open the sample** (otevřít ukázku) otevře ukázkovou jízdu této kapitoly jedním krokem místo kroků 3 až 5
  níže. Tlačítko je tu jen tehdy, když aplikace běží ze zdrojového kódu.
- **Recent projects** (nedávné projekty) uvádí až pět projektů, nejnovější první. Projekt, jehož soubor už
  neexistuje, je označen *(file missing)* (soubor chybí); klik ho ze seznamu odebere.
- **Manual (F1)** (příručka) otevře tuto příručku. Klávesa **F1** to udělá z kteréhokoli okna aplikace. Stavový
  řádek uvede, kde soubor příručky leží, pro případ, že ho žádný program v počítači neotevře.

Tab přechází mezi tlačítky a Enter tlačítko stiskne. Karta zmizí, jakmile je projekt otevřen.

## Otevření ukázkové jízdy

1. Spusťte aplikaci skriptem `tools\run_dev.ps1`.
2. Počkejte, až bude ve stavovém řádku **Backend: ready** (backend: připraven). Není-li otevřen žádný projekt,
   jsou příkazy, které ho potřebují, zašedlé a řekne to i jejich nápověda.
3. Klikněte na **Open run…** (otevřít jízdu) ve skupině **File** (soubor) na pásu karet.
4. V souborovém dialogu **Open a COYPU run** (otevřít jízdu COYPU) přejděte do složky
   `<checkout>\backend\tests\fixtures\kralupy`.
5. Vyberte soubor `kralupy_neratovice_092.coypu` a potvrďte.
6. Počkejte, dokud je zobrazeno okno *Opening kralupy_neratovice_092…* (otevírá se kralupy_neratovice_092).
   Potom 3D pohled ukáže kolej a na ní vlak.

![Okno COYPU Builder s otevřenou ukázkovou jízdou: pás karet, panel Layers, 3D pohled s vlakem na koleji, panel Inspector, časová osa a stavový řádek](../img/02-main-window.png)

*Okno po otevření ukázkové jízdy. Vlak je obecný model vytvořený z rozměrů a barvy vozidla (viz
[kapitola 5](05-kinematic-playback.md#jak-vozidla-vypadají)).*

Zkontrolujte, co okno ukazuje:

- Stavový řádek uvádí **Project: Untitled** (projekt: bez názvu), **CRS: EPSG:5514** (souřadnicový
  systém) a **Alignment: Track 1, 18.18 km** (trasa: Track 1, 18,18 km).
- Panel **Layers** (vrstvy) uvádí **Track 1** pod položkou **Track** (kolej).
- Panel **Inspector** (inspektor) ukazuje projekt: jeho název, souřadnicový systém, **Base point**
  (základní bod) a **Contents** (obsah) (*1 alignment · 2 runs · 0 sources*, tj. 1 trasa · 2 jízdy ·
  0 zdrojů). Pohled přehrává první jízdu.
- Karta **Timeline** (časová osa) pod 3D pohledem ukazuje jízdu: průběh rychlosti, zastavení jako oranžové
  značky a celkovou dobu jízdy (*19:19.1*).

## Přehrání jízdy

1. Stiskněte **Space** (mezerník) nebo klikněte na tlačítko přehrávání na kartě **Timeline**. Vlak se
   rozjede a údaje ukazují čas, staničení (*km …*) a rychlost (*km/h*).
2. Otevřete seznam rychlosti přehrávání vedle ovládacích tlačítek (ukazuje **1×**) a zvolte **8×**. Jízda
   se nyní přehrává osmkrát rychleji.
3. Klikněte kamkoli do posuvného řádku pod tlačítky; přehrávání skočí na tento okamžik jízdy.
4. Stiskněte **Ctrl+Right** (Ctrl+šipka vpravo) a přehrávání skočí na další zastavení.
5. Opětovným stisknutím **Space** přehrávání pozastavíte.

## Rozhlédnutí

1. Táhněte ve 3D pohledu levým tlačítkem myši; kamera se otáčí kolem vlaku.
2. Kolečkem myši pohled přibližujete a oddalujete.
3. Tažením prostředním tlačítkem myši posunete pohled do strany.
4. Klikněte na **Wayside** (u trati) ve skupině **View** (pohled) nebo stiskněte **2**. Stojíte nyní vedle
   koleje a díváte se, jak vlak projíždí.
5. Klikněte na **Cab** (stanoviště strojvedoucího) nebo stiskněte **3**; uvidíte pohled strojvedoucího
   z čelního vozidla.
6. Klikněte na **Orbit** (oběžná kamera) nebo stiskněte **1** a vrátíte se k volné kameře.

## Barevné zobrazení geometrie

1. Klikněte na tlačítko režimu ve skupině **View**; ukazuje aktuální režim, **Realistic ▾** (realistický).
2. V seznamu zvolte **Diagnostics** (diagnostika). Kolej je nyní obarvena podle křivosti a v levém dolním
   rohu 3D pohledu se objeví legenda.
3. Otevřete seznam znovu a zvolte **Gradient** (sklon); kolej se místo toho obarví podle sklonu. (Ukázková
   trať nemá převýšení, takže volba **Cant** (převýšení) by ukázala jen poznámku *This line has no cant.*,
   tj. tato trať nemá převýšení.)
4. Otevřete seznam ještě jednou a zvolte **Realistic**; vrátíte se k běžnému obrazu.

## Uložení projektu

1. Klikněte na **Save As…** (uložit jako) ve skupině **File** nebo stiskněte **Ctrl+Shift+S**.
2. V dialogu **Save the project as** (uložit projekt jako) přejděte do své datové složky, například
   `${COYPU_DATA}\Projects`. Nevolte složku uvnitř `<checkout>`.
3. Zadejte název souboru, například `kralupy`, a potvrďte. Přípona `.coypub` se doplní sama.
4. Počkejte na hlášení **Saved kralupy** (uloženo kralupy) ve stavovém řádku.

Výsledkem je soubor `kralupy.coypub`. Obsahuje trasu, jízdu i vlak, takže soubor `.coypu` už k další práci
nepotřebujete. Titulek okna i stavový řádek nyní ukazují název projektu *kralupy*. Příště projekt otevřete
tlačítkem **Open…** (otevřít, **Ctrl+O**) nebo ze seznamu **Recent** (naposledy otevřené).

## Kam dál

- Doplňte krajinu kolem trati: [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md).
- Otevřete vlastní trať: [Projekty, trasy a základní bod projektu](03-projects-and-alignments.md).
- Seznamte se s ovládáním přehrávání: [Přehrávání jízdy vlaku](05-kinematic-playback.md).

---

Předchozí: [Zprovoznění ze zdrojového kódu](01-installation.md) · Další:
[Projekty, trasy a základní bod projektu](03-projects-and-alignments.md)
