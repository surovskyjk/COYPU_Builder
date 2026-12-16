# 30. Prohlídka ve virtuální realitě

[Obsah](index.md) · [English](../en/30-vr-review.md)

COYPU Builder umí zobrazit svůj 3D pohled v brýlích pro virtuální realitu (VR), takže můžete stát u koleje
ve skutečném měřítku. Toto sestavení obsahuje základ prohlídky ve VR: pohled brýlí do 3D scény, ovladače,
nastavení pohodlí a záznam časování snímků. Jízda v kabině, chůze podél trati a model na stole přijdou v dalším
sestavení. Prohlídka ve VR v projektu nic nemění a 2D panely zůstávají na ploše počítače.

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

Builder čte oba ovladače: jejich polohu ve vašich rukou, spouště, úchopová tlačítka, tlačítka a páčky. V tomto
sestavení otáčí pohledem pravá páčka (viz dále); zobrazení ovladačů, ukazování, vybírání a pohyb podél trati
přijdou s režimy prohlídky v dalším sestavení.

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
V tomto sestavení sledování spouštějí testovací nástroje; jeho panel v brýlích přijde s režimy prohlídky.

## Bez brýlí

Pro vývoj nahradí parametr `--xr-mock` mezi vlastními parametry Builderu (za `--`) prostředí OpenXR simulovanými
brýlemi: hlásí dvě oči o 2 064 × 2 208 pixelech a běžící relaci, takže **Enter VR** funguje a plocha počítače
ukazuje levé oko tak, jak by je dostaly brýle. Nepotřebuje žádné běhové prostředí OpenXR.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```
