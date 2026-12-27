# 28. Prezentace a výstupy

[Obsah](index.md) · [English](../en/28-presentation-and-output.md)

COYPU Builder dělá obrázky a videa návrhu z živého 3D pohledu: snímky, panoramata 360° a videa po kamerových
drahách. Všechno kreslí v reálném čase tentýž pohled, ve kterém pracujete, takže obrázek ukazuje návrh tak, jak
je právě teď.

## Prezentační vzhled

Pohled má dva vzhledy. **Inženýrský** (engineering) vzhled je pracovní pohled: jednoduché barvy, editační prvky,
světlo, které se nemění. **Prezentační** (presentation) vzhled kreslí scénu k předvedení: oblohu, slunce v místě
a čase projektu s jeho stíny, hladší hrany a terén a okolí kreslené do větší dálky. Vzhled zvolte v nabídce
režimu pohledu (tlačítko režimu ve skupině **View**, **Realistic ▾**) pod **Look**. Volba **Show editing
overlays** v téže nabídce přidá úchyty a popisky ke kterémukoli vzhledu.

V prezentačním vzhledu je každý povrch nakreslen jako to, čím je: kolejové lože jako kameny, tráva se stébly a
skvrnami, asfalt se zrny a ošlapanými místy, beton se spárami a zateklinami, dřevo s léty. Kde terén nemá ortofoto,
je na rovině tráva a na strmých svazích holá zem. S rostoucí vzdáleností vzorky přecházejí v jednolitou barvu.

Stromy okolí se v obou vzhledech kreslí jako několik druhů: z listnatých lípy, duby, javory, břízy a topoly,
z jehličnatých smrky, borovice a jedle. Druh je jen obrázek. Data rozlišují pouze listnaté stromy, jehličnaté stromy
a keře a každý strom si drží svůj tvar, protože ten vychází z jeho místa. V prezentačním vzhledu se stromy mírně
kývají ve větru. Ve VR, na obrázcích a videích, která vytváříte, a při vypnutých animacích ve Windows stojí.

![Prezentační vzhled: domy a stromy několika druhů u koleje na terénu bez ortofota](../img/28-trees-and-surfaces.png)

### Okolí trati

Prezentační vzhled a vzhled pro VR ([kapitola 30](30-vr-review.md)) kreslí krajinu kolem trati tak, jak by ji člověk viděl:

- **Tráva** je někde suchá a jinde svěží, na svazích sušší. Strmá plocha, třeba svah zářezu, je holá zem. Každé
  místo si drží svůj odstín, ať odjedete jakkoli daleko.
- **Budova** má na každé podlaží vysoké asi 3 m jednu řadu oken, dále sokl a dveře v nejdelší stěně. Dům s půdorysem
  blízkým obdélníku má sedlovou nebo valbovou střechu s taškami, každý jiný půdorys má plochou střechu s atikou.
  Barvy a druh střechy vycházejí z čísla budovy, takže se nemění. Data znají jen obrys a výšku: okna, dveře, střechy
  a barvy jsou obrázek, výška vrcholu střechy odpovídá datům. Večer se v některých oknech svítí.
- **Stromy** mají větve a listy, kterými prochází světlo. Vzdálené stromy jsou obrázky týchž stromů. Keř se kreslí
  nejvýše 3,5 m vysoký, ať zdroj uvádí cokoli.
- **Voda** zrcadlí oblohu a pomalu plyne.

Výběr kliknutím, měření, inženýrský vzhled a exporty zůstávají u jednoduchých bloků podle dat.

Leží-li terén nad kolejnicemi a není tam sestavený koridor, zakryl by kolej. Pohled pak terén podél koleje odřízne,
a to v obou vzhledech, a stavový řádek to místo uvede. Samotný terén, podélný profil ani výměry se nezmění.
Terén více než 12 m nad kolejnicemi zůstává, protože tam bude spíše tunel. Skutečný zářez uvidíte, když sestavíte
koridor.

## Slunce

V prezentačním vzhledu stojí slunce tam, kde stojí v místě projektu v čase slunce projektu. Čas nastavte v
**Settings…** (nastavení) pod **Sun** (slunce): zapište jej v UTC jako rok-měsíc-denThodina:minuta:sekundaZ,
například 2026-06-21T11:00:00Z, a stiskněte **Set**. Dialog ukáže výšku slunce a jeho azimut od severu sítě v
tom čase. Prázdné pole dává výchozí čas, letní slunovrat ve 14:00 místního času. Je-li slunce pod obzorem, scénu
osvětluje jen obloha a stavový řádek to oznámí.

## Režim Output

**Output** (výstup) na kartě **Animate** za skupinou **Runs** otevře režim výstupů: panel v pravém horním rohu
3D pohledu. Má tři karty, **Pictures** (snímky a panoramata), **Video** (kamerové dráhy a video) a **Offline**
(vykreslení v Blenderu, [kapitola 29](29-offline-rendering.md)), a pod nimi složku výsledků a průběh výstupů.

Panel se vyhýbá panelům nad pohledem. Je-li otevřen i panel měření, ten otevřený později se umístí vedle
druhého, takže se nikdy nepřekrývají.

Každý výstup čeká, až se pohled ustálí: až se načte terén, ortofoto, okolí, kolej, těleso, objekty, stavby a
nástupiště v záběru. Neustálí-li se pohled do 10 sekund, výstup skončí a stavový řádek uvede, co se ještě
načítalo. Místo mimo rozsah terénu nemá z terénu nic, na co by se čekalo.

### Složka výsledků

**Choose…** (zvolit) vybere složku, do které se výstupy zapisují. Zůstane uložena pro příští spuštění. První
**Render** bez složky si o ni řekne. Snímek nebo panorama dostane název
`<projekt>_<varianta>_<druh>_<rrrrmmdd-hhmmss>.png`; druhý výstup v téže sekundě dostane za časem `-2`, `-3`.
Soubory se zapisují pod dočasným názvem a přejmenují se, až jsou celé, takže zrušený výstup nezanechá žádný
soubor.

### Fronta

Výstupy vznikají jeden po druhém v pořadí, v jakém byly zadány. Pruh pod složkou ukazuje, kolik je hotovo;
**Cancel** (zrušit) zastaví ten, který právě vzniká, a zahodí čekající.

## Snímky

Na kartě **Pictures** pod **Still** (snímek):

- velikost: 1920 × 1080, 3840 × 2160 nebo 7680 × 4320 pixelů;
- **Supersample 2×**: snímek se nakreslí ve dvojnásobné velikosti a zmenší, pro hladší hrany;
- vzhled, ve kterém se snímek kreslí. Pohled ten vzhled převezme, dokud snímek vzniká, a pak se vrátí.

**Render** udělá snímek ze současné kamery. Velikost, kterou grafická karta neudrží, se odmítne dřív, než se
cokoli kreslí, se zprávou, která velikost uvede; na referenčním počítači se snímek 7680 × 4320 vykreslí a týž
snímek se supersamplingem se odmítne. Zvolte menší velikost nebo bez supersamplingu.

## Panoramata 360°

Pod **360° panorama**: velikost (4096 × 2048 nebo 8192 × 4096) a vzhled. **Render** udělá vodorovné
ekvirektangulární panorama z místa současné kamery, natočené ve směru jejího azimutu. Prohlížeče panoramat a
většina fotografických webů je čtou jako obrázek 360°.

## Kamerové dráhy

Kamerová dráha říká, kudy se kamera v čase pohybuje. Dráhy patří k variantě: každá varianta má své a nová
varianta je zkopíruje. Otevřete kartu **Video** režimu Output. Seznam ukazuje dráhy aktivní varianty s jejich
délkou v sekundách.

**New** (nová) vytvoří dráhu:

- **Fly-through from the view** (průlet z pohledu) — dva klíčové snímky v současném pohledu, 5 sekund od sebe.
  Pohněte pohledem a přidejte další.
- **Along the track** (podél koleje) — kamera jede podél osy, kterou ukazuje přehrávání (nebo první osy), 3 m nad
  kolejí, od místa vlaku 1 km rychlostí 20 m/s, a dívá se 50 m dopředu.
- **With the run, in the cab** (s jízdou, v kabině) — kamera jede v kabině přehrávané jízdy od jejího času 30
  sekund.

Dráhu, se kterou chcete pracovat, zvolte v seznamu. Nový název napište do pole vedle **New** a stiskněte Enter;
**Delete** (smazat) dráhu odstraní. Každá změna je jeden krok historie, takže ji **Ctrl+Z** vrátí.

### Klíčové snímky a časová osa

Pruh pod seznamem je časová osa dráhy. Značky jsou její klíčové snímky a modrá čára je ukazatel času; klepnutím
nebo tažením po pruhu ukazatel posunete. **Add keyframe** (přidat klíčový snímek) vezme současný pohled (jeho
polohu, azimut, sklon, náklon a zorný úhel) jako klíčový snímek v místě ukazatele, nebo 5 sekund za posledním
klíčovým snímkem, stojí-li ukazatel na klíčovém snímku nebo na začátku. **Remove** (odebrat) odebere klíčový
snímek nejblíže ukazateli; dráha si ponechá nejméně dva.

Mezi klíčovými snímky jde kamera po hladké křivce, která jimi prochází, a otáčí se rovnoměrně od směru jednoho
klíčového snímku ke směru dalšího.

### Náhled

**Preview** (náhled) ukáže pohled z dráhy v místě ukazatele. Posunem ukazatele dráhu projdete. Náhled ukazuje
snímky, které ukáže video, tak jak je spočítal backend. Vypnutím **Preview** dostanete zpět svou kameru.

Dráha, jejíž osa nebo jízda byla smazána, v seznamu zůstane, ale nejde ji zobrazit ani vykreslit; stavový řádek
uvede proč. Smažte ji, nebo ji vytvořte znovu.

## Video

Pod **Video** na téže kartě:

- velikost snímku: 1280 × 720, 1920 × 1080 nebo 3840 × 2160 pixelů;
- snímková frekvence: 24, 25, 30, 50 nebo 60 snímků za sekundu;
- vzhled.

**Render** zapíše zvolenou dráhu jako řadu obrázků PNG, `frame_000000.png`, `frame_000001.png` a tak dál, do
složky `<projekt>_<varianta>_video_<dráha>` ve složce výsledků, se souborem `manifest.json`, který zaznamená
dráhu, její verzi, velikost, snímkovou frekvenci, vzhled a počet snímků. Dráha dlouhá 10 sekund při 30 snímcích
za sekundu dá 301 snímků. Každý snímek se zapíše, až se pohled ustálí, takže video vzniká pomaleji než v reálném
čase; počítejte se dvěma a více snímky za sekundu při 1920 × 1080.

Dráha, která sleduje jízdu, jízdu přehrává s sebou: ve snímku `k` je vlak tam, kde jej má jízda `k / fps`
sekund po začátku dráhy. U jiné dráhy se přehrávaná jízda posouvá od místa, kde stála.

**Cancel** zastaví video po snímku, který právě vzniká, a zapsané snímky ponechá. Další **Render** téže dráhy
pokračuje chybějícími snímky. Pokud se dráha mezitím změnila nebo se liší velikost, snímková frekvence či vzhled,
vykreslení se odmítne; zvolte jinou složku výsledků, nebo starou složku smažte.

Řadu obrázků PNG převeďte na video MP4 příkazem **Encode to MP4** ([kapitola 29](29-offline-rendering.md)),
který použije Blender nebo FFmpeg, nebo nástrojem pro video podle svého výběru.

---

Předchozí: [Připomínky k revizi](27-review-topics.md) · [Obsah](index.md) · Další: [Vykreslování v
Blenderu](29-offline-rendering.md)
