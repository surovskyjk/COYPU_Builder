# 29. Vykreslování v Blenderu

[Obsah](index.md) · [English](../en/29-offline-rendering.md)

Obrázky a videa z [kapitoly 28](28-presentation-and-output.md) kreslí 3D pohled v reálném čase. Pro
fotorealistický obrázek umí COYPU Builder předat scénu programu **Blender**, svobodnému 3D programu s otevřeným
zdrojovým kódem, a nechat ji vykreslit sledováním paprsků (Cycles): snímky, panoramata 360° a snímky kamerové
dráhy. Blender také umí převést řadu snímků PNG na video MP4.

Blender si instalujete sami: COYPU Builder ho neobsahuje, neinstaluje ani nestahuje. Bez Blenderu funguje
všechno ostatní v COYPU Builderu beze změny.

## Instalace Blenderu

1. Stáhněte Blender z webu projektu Blender a nainstalujte ho. Podporovaná je každá verze od **4,2**; vyzkoušeny
   jsou 4.2 LTS a novější vydání včetně 5.0. Starší verze se nepoužije a COYPU Builder uvede, kterou verzi
   našel.
2. Spusťte COYPU Builder. Ten hledá Blender v tomto pořadí:
   - cesta k Blenderu v **Nastavení…**, pokud jste ji zadali;
   - proměnná prostředí `COYPU_BLENDER`, pokud obsahuje cestu ke spustitelnému souboru Blenderu;
   - `blender` v proměnné `PATH`;
   - obvyklé instalační složky: ve Windows `%ProgramFiles%\Blender Foundation\Blender <verze>\` (nejnovější verze
     první), totéž pod `%LOCALAPPDATA%\Programs` a složka Steamu; v macOS `/Applications`; v Linuxu `/usr/bin`,
     `/usr/local/bin`, Snap, Flatpak a `/opt`.
3. Pokud jste Blender nainstalovali jinam, zadejte jeho cestu v **Nastavení…**, na stránce **Další programy**:
   napište ji, nebo stiskněte vedle **Zvolit…** a zvolte přímo spustitelný soubor, ve Windows `blender.exe`.
   Pokud na zadané cestě Blender není, COYPU Builder to ohlásí a jiný už nehledá. Když pole vyprázdníte, bude
   Blender hledat znovu sám. Cesta se ukládá do nastavení tohoto počítače, nikdy do projektu.

COYPU Builder spouští jen program, jehož soubor se jmenuje `blender`, takže nastavením nelze spustit jiný
program.

## FFmpeg (nepovinný)

Video umí COYPU Builder kódovat i bez Blenderu, programem **FFmpeg**: zadejte jeho cestu v **Nastavení…**, nebo
přidejte jeho složku do proměnné `PATH`, nebo cestu uveďte v proměnné prostředí `COYPU_FFMPEG`. Jsou-li k
dispozici oba, použije se Blender, pokud nezvolíte FFmpeg.

## Vykreslování

Třetí karta panelu **Výstup** (Output), **Offline**, ukazuje, zda byl Blender nalezen, jeho verzi a spustitelný
soubor; celou cestu ukáže nápověda u názvu souboru. Když Blender nelze použít, karta uvede důvod: nenalezen, i s
místy, kde se hledal, příliš starý, nebo cesta v nastavení, na které Blender není. **Zkontrolovat znovu** hledá
ještě jednou; **Nastavení…** otevře nastavení u cest k Blenderu a FFmpegu. Vykreslovat lze, jen když je nalezen
podporovaný Blender; jinak důvod uvádí nápověda tlačítek.

Zvolte kvalitu:
- **Náčrt: 64 vzorků** na pixel, pro rychlé prohlédnutí;
- **Konečná: 512 vzorků, s odšuměním**, pro obrázek, který budete ukazovat.

Zvolte zařízení: **Automaticky** použije grafickou kartu, kterou Blender umí použít, a jinak
procesor; **GPU** a **CPU** určí jedno z nich pevně.

Pak vykreslete:
- **snímek** ze současného pohledu ve zvolené velikosti: 1920 × 1080, 3840 × 2160 nebo 7680 × 4320 pixelů;
- **panorama** ze současné polohy: ekvirektangulární obrázek 360°, dvakrát širší než vyšší, široký 4096 nebo
  8192 pixelů, jehož střed je ve směru současného pohledu;
- **kamerovou dráhu**, tu zvolenou na kartě **Video**: její snímky ve velikosti a frekvenci zvolené zde, buď
  **Všechny snímky**, nebo snímky od jednoho čísla po druhé (počítáno od 0), jako řadu snímků PNG
  `frame_000000.png`, `frame_000001.png`, ….

Výstupy se ukládají do složky výsledků z [kapitoly 28](28-presentation-and-output.md); není-li zvolena, COYPU
Builder se na ni nejprve zeptá. Snímek se jmenuje `<projekt>_<varianta>_offline-still_<rrrrmmdd-hhmmss>.png` a
panorama `<projekt>_<varianta>_offline-panorama_<rrrrmmdd-hhmmss>.png`. Snímky kamerové dráhy se ukládají do
složky `<projekt>_<varianta>_offline-video_<dráha>`, stejné pro každé vykreslení dráhy, takže později vykreslený
rozsah doplní snímky, které tam už jsou.

Zatímco Blender pracuje, ukazatel průběhu uvádí, co se děje (scéna se shromažďuje a zapisuje, načítá,
vykresluje) a kolik je hotovo. Je pod průběhem výstupů v reálném čase, takže je vidět na každé kartě; najednou
běží jen jedno vykreslení offline a výstupy v reálném čase lze vytvářet současně s ním. **Zrušit** na jeho řádku
Blender ihned zastaví i s každým programem, který spustil; do složky výsledků se nic nezapíše.

Blender kreslí nejprve do pracovní složky. COYPU Builder zkontroluje každý obrázek (existuje a má požadovanou
velikost) a teprve pak ho uloží tam, kam jste chtěli, takže po neúspěšném nebo zrušeném vykreslování nikdy
nezůstane ve vašich výsledcích napůl zapsaný obrázek. Existující obrázek se nenahradí, pokud to nepovolíte.

Vykreslování je pomalé: konečný snímek velkého projektu může trvat minuty a kamerová dráha tolik za každý snímek.
Pokud Blender dvě minuty nic nevypíše, COYPU Builder ho považuje za zaseknutý a zastaví ho.

### Co vykreslení ukazuje

Vykreslení ukazuje tutéž scénu jako export glTF z COYPU Builderu: kolej, zemní těleso, objekty, stavební
objekty, okolí a terén dané varianty. Slunce je ve stejné poloze jako v prezentačním vzhledu, podle místa
projektu a času slunce, a scénu osvětluje fyzikální model oblohy. Materiály si ponechají barvy; kolejové lože,
beton, ocel, asfalt, tráva, štěrk, voda a dřevo mají jemně proměnlivý odstín jako v prezentačním vzhledu.

## Kódování do MP4

**Kódovat do MP4** převede hotovou řadu snímků PNG na video MP4 (H.264) se snímkovou frekvencí řady: poslední
dokončenou v tomto sezení, buď video kamerové dráhy z kapitoly 28, nebo kamerovou dráhu vykreslenou na kartě
**Offline**. Je na kartě **Video** i na kartě **Offline**. Video se zapíše vedle složky se snímky jako
`<složka>.mp4`. Použije Blender, nebo FFmpeg, když Blender chybí nebo když zaškrtnete **Použít FFmpeg**. Nabízí
se jen tehdy, když je nalezen jeden z nich; jinak důvod uvádí nápověda tlačítka. Snímky musí tvořit nepřerušenou
řadu; chybí-li některý, hlášení ho uvede. Existující video se nenahradí, pokud to nepovolíte.

## Když se něco nepovede

| Hlášení | Co dělat |
|---|---|
| Blender nebyl nalezen | Nainstalujte Blender, nebo zadejte jeho cestu v **Nastavení…**. Hlášení vypíše místa, kde se hledal. |
| Blender je příliš starý | Nainstalujte verzi 4.2 nebo novější. |
| Blender … sekund nic nevypsal | Blender přestal pracovat a byl zastaven. Zkuste menší obrázek, méně vzorků nebo procesor. |
| Skript pro Blender selhal | Blender scénu nevykreslil. Poslední řádky, které Blender vypsal, jsou v záznamu úlohy (níže). |
| Výstup je neplatný | Blender zapsal obrázek nesprávné velikosti, nebo žádný. Zkuste to znovu; opakuje-li se to, záznam si uschovejte. |

Když vykreslování selže, jeho pracovní složka zůstane i se záznamem `job.log`: ve Windows v
`%LOCALAPPDATA%\COYPU Builder\cache\render-jobs\`, v Linuxu v `~/.cache/coypu-builder/render-jobs/`. Záznam
obsahuje, co Blender vypsal, bez vašeho uživatelského jména a domovské složky.

## Soukromí

Scéna se předává jen Blenderu na vašem vlastním počítači: nic se nenahrává a Blender se spouští s
továrním nastavením, takže se vaše vlastní doplňky Blenderu nespustí. Pracovní složka leží v mezipaměti COYPU
Builderu na vašem počítači a po úspěšném vykreslení se smaže.

---

Předchozí: [Prezentace a výstupy](28-presentation-and-output.md) · [Obsah](index.md) · Další: [Prohlídka ve
virtuální realitě](30-vr-review.md)
