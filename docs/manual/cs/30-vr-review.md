# 30. Prohlídka ve virtuální realitě

[Obsah](index.md) · [English](../en/30-vr-review.md)

COYPU Builder umí zobrazit svůj 3D pohled v brýlích pro virtuální realitu (VR), takže můžete stát u koleje
ve skutečném měřítku. Toto sestavení obsahuje pohled brýlí do 3D scény, ovladače, nastavení pohodlí,
záznam časování snímků, panel na zápěstí, ukazovátko, jízdu v kabině a chůzi podél trati. Model na stole
a měření přijdou v dalším sestavení. Prohlídka ve VR v projektu nic nemění a 2D panely zůstávají na ploše počítače.

## Co potřebujete

- Brýle pro VR k počítači s **běhovým prostředím OpenXR**, tedy softwarem, který k brýlím patří nebo je součástí
  jejich aplikace pro počítač. Builder pracuje s každým běhovým prostředím, které dodržuje standard OpenXR, ať
  jsou brýle připojené kabelem, nebo přes Wi-Fi. V nastavení tohoto prostředí je zvolte jako aktivní běhové
  prostředí OpenXR v systému.
- Grafickou kartu, která zvládne vykreslit pohled dvakrát, pro každé oko zvlášť, asi 2 000 × 2 000 pixelů,
  s obnovovací frekvencí brýlí.

## Spuštění v režimu VR

VR je způsob spuštění aplikace, ne nastavení: OpenXR se spouští spolu s aplikací, nebo vůbec.

1. Spusťte běhové prostředí OpenXR svých brýlí a položte brýle tam, kde vás vidí.
2. Spusťte Builder v režimu VR. Ve složce `<checkout>` spusťte `tools\run_dev.ps1 -VR`. Skript spustí backend
   i klienta jako obvykle a do příkazového řádku klienta přidá parametr Godotu `--xr-mode on`. Spouštíte-li
   klienta sami, uveďte `--xr-mode on` před oddělovač `--`, za kterým začínají vlastní parametry Builderu.
3. Otevřete projekt jako obvykle, na ploše počítače.
4. Nasaďte si brýle a stiskněte **Enter VR** (vstoupit do VR) na konci skupiny **View** na kartě **Home**.

Dokud VR nelze spustit, je tlačítko **Enter VR** šedé a jeho bublinová nápověda říká proč:

| Nápověda říká | Co udělat |
|---|---|
| VR needs the app started in VR mode (aplikace není spuštěna v režimu VR) | Zavřete Builder a spusťte jej znovu s `-VR` (nebo s `--xr-mode on`). |
| No OpenXR runtime started (neběží žádné prostředí OpenXR) | Spusťte běhové prostředí OpenXR brýlí, zvolte je jako aktivní a spusťte Builder znovu v režimu VR. |
| The headset is not ready (brýle nejsou připravené) | Nasaďte si brýle a probuďte je. Tlačítko se zapne, jakmile jsou brýle připravené. |

Spuštěný bez režimu VR Builder brýle vůbec nehledá a žádné běhové prostředí OpenXR nespouští.

## Ve VR

Po vstupu do VR stojíte tam, kde byla kamera na ploše, a díváte se stejným směrem: oči máte v místě kamery
a podlaha je 1,6 m pod ní. 3D pohled na ploše počítače ukazuje, co vidí vaše levé oko, takže ten, kdo sedí
u počítače, může sledovat totéž. Vzhled se přepne na vzhled pro VR, který zachovává čáry a hrany technického
vzhledu a kreslí je s obnovovací frekvencí brýlí. Vzhled, který jste si zvolili, zůstává pro plochu počítače.

Zpět se vrátíte tlačítkem **Leave VR** (opustit VR) na stejném místě pásu karet. Kamera na ploše, její pohled
i váš vzhled jsou stejné jako před vstupem. Když si brýle sundáte nebo ukončíte běhové prostředí OpenXR,
Builder VR opustí sám.

## Ovladače

Builder čte oba ovladače: jejich polohu ve vašich rukou, spouště, úchopová tlačítka, tlačítka a páčky.

- **Levá ruka**: panel na zápěstí (viz dále). Uvidíte jej, když levou dlaň otočíte k obličeji; tlačítkem menu
  na levém ovladači jej připnete, aby zůstal vidět, a dalším stiskem jej uvolníte.
- **Pravá ruka**: paprsek z ovladače ukazuje na věci. Namířený na panel na zápěstí ovládá jeho tlačítka spouští,
  jako to dělá myš. Namířený do scény ukazuje, na co narazí: na terén, kolej, objekt stavby, nástupiště,
  umístěný objekt, například stožár, budovu nebo výhybkovou konstrukci. Paprsek dosáhne do 200 m.
- **Pravá páčka**: do strany otáčí pohledem (viz Pohodlí). Dopředu při chůzi míří teleport.

## Panel na zápěstí

Panel nad levým zápěstím nabízí ovládání prohlídky:

- **Play** a **Pause** (přehrát, pozastavit), **−** a **+**: přehrávání jízdy a jeho rychlost, stejně jako
  ovládání přehrávání na ploše počítače. Rychlost je uvedena mezi oběma tlačítky.
- **Číselná klávesnice** a **Go** (přejít): napište staničení v kilometrech, například 13,45, a stiskněte **Go**.
  V kabině se tam přesune vlak, při chůzi se ocitnete vedle koleje v tomto místě.
- **Cab** a **Walk** (kabina, chůze): kde stojíte (viz dále). **Cab** je šedé, dokud na ploše počítače není
  načtena jízda se soupravou. **Table**, **Measure** a **Markup** (stůl, měření, poznámky) přijdou v dalším
  sestavení.
- **Recentre** (vycentrovat): v kabině vrátí vaše oči do místa očí strojvedoucího, pohledem dopředu.
- **Leave VR**: totéž jako **Leave VR** na pásu karet.
- Dole časování snímků za poslední sekundu, pro grafickou kartu a pro procesor.

## Jízda v kabině

**Cab** vás posadí na místo strojvedoucího v čelním voze jízdy, do stejného místa očí, jaké má kamera kabiny
na ploše počítače. Jedete s vozem: oblouky, převýšení i sklon se ukazují tak, jak jsou, a vinětace (viz
Pohodlí) ztmavuje okraje, když vlak zrychluje nebo brzdí. Hlavou v kabině pohybujete volně. Pokud jste se
naklonili nebo otočili, **Recentre** vrátí vaše oči do místa očí, pohledem ve směru jízdy. Páčka vás otáčí
na sedadle. Skříň vlastního vozu kolem vás vykreslena není, stejně jako v pohledu z kabiny na ploše.

## Chůze podél trati

**Walk** vás postaví na zem pod místem, kde jste; z kabiny 3,5 m vpravo od koleje vedle vlaku. Chcete-li se
přesunout, vychylte pravou páčku dopředu a držte ji: z pravé ruky vyletí oblouk a ukáže, kam byste dopadli,
modře tam, kde lze stát, a červeně tam, kde ne. Pusťte páčku a přenesete se tam. Dopadnout lze na terén,
těleso trati, objekt stavby, například mostovku, nebo na nástupiště, pokud není strmější než 30°; stěna
nebo strmý svah oblouk zastaví a je červený. Dopadnete vlastníma nohama na místo, kam jste mířili, a díváte se
stejným směrem jako předtím; pohled na desetinu sekundy ztmavne. Staničení na panelu vás přenese ke koleji
v tomto místě, 3,5 m vpravo od ní, pohledem podél trati.

## Pohodlí

Builder nikdy neotáčí ani neposouvá pohled bez vás: otáčí jím jen vaše hlava a páčka ovladače.

- **Otáčení po skocích** (výchozí): vychýlením pravé páčky do strany se otočíte o pevný úhel, 30°, pokud
  nezvolíte 15° nebo 45°. Otáčíte se kolem vlastní hlavy, takže zůstáváte stát na místě. Před dalším otočením
  nechte páčku vrátit do středu.
- **Plynulé otáčení**: dokud pravou páčku držíte do strany, otáčíte se rovnoměrně o 90° za sekundu. Ve výchozím
  stavu je vypnuté; někomu je méně příjemné.
- **Vinětace**: když se pohled podél země zrychluje nebo zpomaluje, okraje zorného pole ztmavnou, a to tím víc,
  čím prudší je změna rychlosti. Při stálé rychlosti a v klidu se vinětace neobjevuje. Ve výchozím stavu je
  zapnutá.

Nastavení pohodlí se ukládá spolu s ostatními nastaveními klienta, v oddílu `[xr]` souboru `settings.cfg`
(kde jej najdete, popisuje [Zprovoznění ze zdrojového kódu](01-installation.md)). Toto sestavení pro ně zatím
nemá stránku v **Settings** (nastavení): chcete-li je změnit, zavřete Builder a upravte tyto řádky.

```ini
[xr]
snap_deg=30
smooth_turn=false
vignette=true
```

`snap_deg` je 15, 30 nebo 45. Jiná hodnota nebo poškozený řádek dá výchozí hodnotu.

## Záznam časování snímků

VR je pohodlná, jen když je každý snímek hotový včas. Sledování časování snímků zaznamenává pro každý snímek
čas grafické karty, čas vykreslovacího a hlavního vlákna, čas mezi snímky, počet volání vykreslení, počet
primitiv a obsazenou videopaměť. Na konci zaznamenané trasy zapíše záznam
`xr_timing\<trasa>-<datum>-<čas>.json` vedle souboru `settings.cfg`. Záznam uvádí u každé veličiny medián (p50),
p90, p99 a maximum, počet snímků, počet snímků delších než 22,2 ms (dvě obnovení při 90 Hz) a počet snímků nad
rozpočtem, spolu s přepínači vzhledu, velikostí obrazu pro každé oko, obnovovací frekvencí brýlí a verzí sestavení.
V tomto sestavení sledování spouštějí testovací nástroje; v brýlích ukazuje panel na zápěstí jeho poslední sekundu.

## Bez brýlí

Pro vývoj nahradí parametr `--xr-mock` mezi vlastními parametry Builderu (za `--`) prostředí OpenXR simulovanými
brýlemi: hlásí dvě oči o 2 064 × 2 208 pixelech a běžící relaci, takže **Enter VR** funguje a plocha počítače
ukazuje levé oko tak, jak by je dostaly brýle. Nepotřebuje žádné běhové prostředí OpenXR.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```
