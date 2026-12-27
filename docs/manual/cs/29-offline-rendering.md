# 29. Vykreslování v Blenderu

[Obsah](index.md) · [English](../en/29-offline-rendering.md)

Obrázky a videa z [kapitoly 28](28-presentation-and-output.md) kreslí 3D pohled v reálném čase. Pro fotorealistický
obrázek umí COYPU Builder předat scénu **Blenderu**, svobodnému 3D programu s otevřeným zdrojovým kódem, a nechat
ji vykreslit jeho sledováním paprsků (Cycles): snímky, panoramata 360° a snímky kamerové dráhy. Blender také umí
převést řadu obrázků PNG na video MP4.

Blender je váš vlastní program: COYPU Builder jej neobsahuje, neinstaluje ani nestahuje. Bez Blenderu funguje
všechno ostatní v COYPU Builderu jako dřív.

## Instalace Blenderu

1. Stáhněte Blender z vlastního webu projektu Blender a nainstalujte jej podle jeho instalátoru. Podporovaná je
   každá verze od **4.2**; vyzkoušeny jsou 4.2 LTS a novější vydání včetně 5.0. Starší verze se najde, ale
   nepoužije, a COYPU Builder řekne, kterou verzi našel.
2. Spusťte COYPU Builder. Ten hledá Blender v tomto pořadí:
   - cesta k Blenderu v **Settings…** (nastavení), pokud jste ji zadali;
   - proměnná prostředí `COYPU_BLENDER`, pokud jmenuje programový soubor Blenderu;
   - `blender` v proměnné `PATH`;
   - obvyklé instalační složky: ve Windows `%ProgramFiles%\Blender Foundation\Blender <verze>\` (nejnovější verze
     první), totéž pod `%LOCALAPPDATA%\Programs` a složka Steamu; v macOS `/Applications`; v Linuxu `/usr/bin`,
     `/usr/local/bin`, Snap, Flatpak a `/opt`.
3. Pokud jste Blender nainstalovali jinam, zadejte jeho cestu v **Settings…**, v části **Rendering**
   (vykreslování): napište ji, nebo stiskněte vedle **Choose…** (zvolit) a zvolte přímo programový soubor, ve
   Windows `blender.exe`. Cesta, která nejmenuje Blender, se tak ohlásí; COYPU Builder pak sám nevybere jiný
   Blender. Vyprázdněte pole a COYPU Builder bude Blender hledat znovu sám. Cesta se ukládá do nastavení tohoto
   počítače, nikdy do projektu.

COYPU Builder spouští jen program, jehož soubor se jmenuje `blender`, takže nastavením nelze spustit jiný
program.

## FFmpeg, pokud jej chcete

Video umí COYPU Builder kódovat i bez Blenderu, programem **FFmpeg**: zadejte jeho cestu v **Settings…**, nebo
dejte `ffmpeg` do proměnné `PATH`, nebo jej jmenujte v proměnné prostředí `COYPU_FFMPEG`. Jsou-li k dispozici
oba, použije se Blender, pokud nezvolíte FFmpeg.

## Vykreslování

Třetí karta režimu Output, **Offline**, ukazuje, zda byl Blender nalezen, jeho verzi a programový soubor;
když na jméno souboru ukážete, přečtete si celou cestu. Když Blender nelze použít, karta řekne proč: nenalezen,
i s místy, kde se hledal, příliš starý, nebo cesta v nastavení, která nejmenuje Blender. **Check again**
(zkontrolovat znovu) hledá ještě jednou; **Settings…** otevře nastavení u cest k Blenderu a FFmpegu. Vykreslení
se nabízejí, jen dokud je nalezen podporovaný Blender; jinak jejich popisky řeknou proč.

Zvolte kvalitu:
- **Draft** (náčrt): 64 vzorků na pixel, pro rychlý pohled;
- **Final** (konečná): 512 vzorků s odšuměním, pro obrázek, který ukážete.

Zvolte zařízení: **Automatic** (automaticky) použije grafickou kartu, kterou Blender umí použít, a jinak
procesor; **GPU** a **CPU** zvolí jedno z nich.

Pak vykreslete:
- **snímek** z aktuálního pohledu ve zvolené velikosti: 1920 × 1080, 3840 × 2160 nebo 7680 × 4320 pixelů;
- **panorama** z aktuální polohy: ekvirektangulární obrázek 360°, dvakrát širší než vyšší, široký 4096 nebo
  8192 pixelů, jehož střed hledí tam, kam hledí pohled;
- **kamerovou dráhu**, tu zvolenou na kartě **Video**: její snímky ve velikosti a frekvenci zvolené zde,
  **All frames** (všechny snímky) nebo snímky od jednoho čísla po druhé (počítáno od 0), jako řadu obrázků PNG
  `frame_000000.png`, `frame_000001.png`, ….

Výstupy se ukládají do složky výsledků z [kapitoly 28](28-presentation-and-output.md); není-li zvolena, COYPU
Builder se na ni nejprve zeptá. Snímek se jmenuje `<projekt>_<varianta>_offline-still_<rrrrmmdd-hhmmss>.png`
a panorama `<projekt>_<varianta>_offline-panorama_<rrrrmmdd-hhmmss>.png`. Snímky kamerové dráhy přijdou do
složky `<projekt>_<varianta>_offline-video_<dráha>`, stejné pro každé vykreslení dráhy, takže rozsah vykreslený
později se připojí ke snímkům, které tam už jsou.

Zatímco Blender pracuje, průběh ukazuje, co dělá (sbírá a zapisuje scénu, pak ji načítá, vykresluje, zapisuje)
a jak daleko je. Stojí pod průběhem výstupů v reálném čase, takže je vidět na každé kartě; najednou běží jedno
vykreslení offline a výstupy v reálném čase lze dělat vedle něj. **Cancel** (zrušit) na jeho řádku Blender ihned
zastaví i s každým programem, který spustil; do vašich výsledků se nic nezapíše.

Blender kreslí nejprve do pracovní složky. COYPU Builder zkontroluje každý obrázek (existuje a má požadovanou
velikost) a teprve pak jej uloží tam, kam jste chtěli, takže selhané nebo zrušené vykreslování nikdy nenechá ve
vašich výsledcích napůl zapsaný obrázek. Existující obrázek se nenahradí, pokud to nepovolíte.

Vykreslování trvá: konečný snímek velkého projektu může trvat minuty a kamerová dráha tolik za každý snímek.
Pokud Blender dvě minuty nic nevypíše, COYPU Builder jej považuje za zaseknutý a zastaví jej.

### Co vykreslení ukazuje

Vykreslení ukazuje tutéž scénu jako export glTF z COYPU Builderu: kolej, těleso, objekty, stavby a okolí
varianty a terén. Slunce stojí tam, kam jej staví prezentační vzhled, v místě a čase slunce projektu, a scénu
osvětluje fyzikální obloha. Materiály si ponechají barvy; štěrk lože, beton, ocel, asfalt, tráva, štěrk, voda a
dřevo dostanou jemnou proměnlivost odstínu jako v prezentačním vzhledu.

## Kódování do MP4

**Encode to MP4** (kódovat do MP4) převede hotovou řadu obrázků PNG na video MP4 (H.264) se snímkovou frekvencí
řady: poslední dokončenou v tomto sezení, buď video kamerové dráhy z kapitoly 28, nebo kamerovou dráhu
vykreslenou na kartě **Offline**. Je na kartě **Video** i na kartě **Offline**. Video se zapíše vedle složky se
snímky jako `<složka>.mp4`. Použije Blender, nebo FFmpeg, když Blender chybí nebo když zaškrtnete **Use FFmpeg**
(použít FFmpeg). Nabízí se jen tehdy, když je nalezen jeden z nich; jinak jeho popisek řekne proč. Snímky musí
tvořit nepřerušenou řadu; chybějící snímek se jmenuje. Existující video se nenahradí, pokud to nepovolíte.

## Když se něco nepovede

| Zpráva | Co dělat |
|---|---|
| Blender nebyl nalezen | Nainstalujte Blender, nebo zadejte jeho cestu v **Settings…**. Zpráva vypíše místa, kde se hledal. |
| Blender je příliš starý | Nainstalujte verzi 4.2 nebo novější. |
| Blender … sekund nic nevypsal | Blender se zasekl a byl zastaven. Zkuste menší obrázek, méně vzorků nebo procesor. |
| Skript pro Blender selhal | Blender scénu nevykreslil. Poslední řádky, které Blender vypsal, jsou v záznamu úlohy (níže). |
| Výstup je neplatný | Blender zapsal obrázek nesprávné velikosti, nebo žádný. Vykreslete znovu; opakuje-li se to, záznam si uschovejte. |

Když vykreslování selže, jeho pracovní složka zůstane i se záznamem `job.log`: ve Windows v
`%LOCALAPPDATA%\COYPU Builder\cache\render-jobs\`, v Linuxu v `~/.cache/coypu-builder/render-jobs/`. Záznam
obsahuje, co Blender vypsal, bez vašeho uživatelského jména a domovské složky.

## Soukromí

Scéna jde do Blenderu na vašem vlastním počítači a nikam jinam: nic se nenahrává a Blender se spouští s
továrním nastavením, takže se vaše vlastní doplňky Blenderu nespustí. Pracovní složka leží v mezipaměti COYPU
Builderu na vašem počítači a po úspěšném vykreslení se smaže.

---

Předchozí: [Prezentace a výstupy](28-presentation-and-output.md) · [Obsah](index.md) · Další: [Prohlídka ve
virtuální realitě](30-vr-review.md)
