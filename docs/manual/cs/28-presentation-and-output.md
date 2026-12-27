# 28. Prezentace a výstupy

[Obsah](index.md) · [English](../en/28-presentation-and-output.md)

COYPU Builder vytváří obrázky a videa návrhu přímo z 3D pohledu: snímky, panoramata 360° a videa po kamerových
drahách. Všechno kreslí v reálném čase tentýž pohled, ve kterém pracujete, takže obrázek ukazuje návrh v
současném stavu.

## Prezentační vzhled

Pohled má dva vzhledy. **Technický** vzhled je pracovní pohled: jednoduché barvy, úchyty a popisky úprav a
neměnné světlo. **Prezentační** vzhled kreslí scénu k předvedení: oblohu, slunce v místě a čase projektu s jeho
stíny, hladší hrany a terén a okolí kreslené do větší dálky. Vzhled zvolte v nabídce režimu zobrazení (tlačítko
režimu ve skupině **Zobrazení**, **Realistický ▾**) pod **Vzhled**. Volba **Zobrazit pomocné kresby
úprav** v téže nabídce přidá úchyty a popisky ke kterémukoli vzhledu.

V prezentačním vzhledu vypadá každý povrch jako skutečný materiál: kolejové lože jako kameny, tráva se stébly a
skvrnami, asfalt se zrny a ošlapanými místy, beton se spárami a zatečenými místy, dřevo s letokruhy. Kde terén
nemá ortofoto, je na rovině tráva a na strmých svazích holá zem. S rostoucí vzdáleností vzorky přecházejí v
jednolitou barvu.

Stromy okolí se v obou vzhledech kreslí jako několik druhů: z listnatých lípy, duby, javory, břízy a topoly, z
jehličnatých smrky, borovice a jedle. Druh stromu je jen ilustrační: data rozlišují pouze listnaté stromy,
jehličnaté stromy a keře. Tvar stromu vychází z jeho polohy, proto se nemění. V prezentačním vzhledu se stromy
mírně kývají ve větru. Ve VR, na vytvářených obrázcích a videích a při vypnutých animacích ve Windows se
nehýbou.

![Prezentační vzhled: domy a stromy několika druhů u koleje na terénu bez ortofota](../img/28-trees-and-surfaces.png)

### Okolí trati

Prezentační vzhled a vzhled pro VR ([kapitola 30](30-vr-review.md)) kreslí krajinu kolem trati tak, jak by ji člověk viděl:

- **Tráva** je někde suchá a jinde svěží, na svazích sušší. Na strmých plochách, například na svahu zářezu, je
  holá zem. Odstín každého místa zůstává stejný z jakékoli vzdálenosti.
- **Budova** má na každé podlaží vysoké asi 3 m jednu řadu oken, dále sokl a dveře v nejdelší stěně. Dům s
  půdorysem blízkým obdélníku má sedlovou nebo valbovou střechu s taškami, každý jiný půdorys má plochou
  střechu s atikou. Barvy a druh střechy vycházejí z čísla budovy, takže se nemění. Data obsahují jen obrys a
  výšku. Okna, dveře, tvar střechy a barvy jsou ilustrační, výška hřebene odpovídá datům. Večer se v některých
  oknech svítí.
- **Stromy** mají větve a listy, kterými prochází světlo. Ve větší vzdálenosti je nahrazují jejich obrázky.
  Keř se kreslí nejvýše 3,5 m vysoký, i když zdroj uvádí víc.
- **Voda** odráží oblohu a pomalu plyne.

Výběr kliknutím, měření, technický vzhled a exporty dál pracují s jednoduchými bloky podle dat.

Leží-li terén nad kolejnicemi a není tam sestavený koridor, zakryl by kolej. Pohled pak terén podél koleje odřízne,
a to v obou vzhledech, a stavový řádek to místo uvede. Samotný terén, podélný profil ani výměry se nezmění.
Terén více než 12 m nad kolejnicemi zůstává, protože tam bude spíše tunel. Skutečný zářez uvidíte, když sestavíte
koridor.

## Slunce

V prezentačním vzhledu odpovídá poloha slunce místu projektu a času slunce projektu. Čas nastavte v
**Nastavení…** pod **Slunce**: zapište ho v UTC ve tvaru `rok-měsíc-denThodina:minuta:sekundaZ`, například
`2026-06-21T11:00:00Z`, a stiskněte **Nastavit**. Dialog ukáže výšku slunce a jeho azimut od severu souřadnicové
sítě v daném čase. Prázdné pole znamená výchozí čas, letní slunovrat ve 14:00 místního času. Je-li slunce pod
obzorem, scénu osvětluje jen obloha a stavový řádek to oznámí.

## Panel Výstup

**Výstup** (Output) na kartě **Animace** za skupinou **Jízdy** otevře panel v pravém horním rohu 3D
pohledu. Má tři karty, **Snímky** (Pictures), **Video** a **Offline** ([kapitola 29](29-offline-rendering.md)),
a pod nimi složku výsledků a průběh výstupů.

Panel se vyhýbá panelům nad pohledem. Je-li otevřen i panel **Měření**, umístí se ten později otevřený vedle
druhého, takže se nikdy nepřekrývají.

Každý výstup čeká, až se pohled ustálí: až se načte terén, ortofoto, okolí, kolej, zemní těleso, objekty,
stavební objekty a nástupiště v záběru. Neustálí-li se pohled do 10 sekund, výstup skončí a stavový řádek uvede,
co se ještě načítalo. Mimo rozsah terénu se na terén nečeká.

### Složka výsledků

**Zvolit…** vybere složku, do které se výstupy zapisují. Zůstane uložena i pro příští spuštění. Pokud ji ještě
nemáte zvolenou, první **Vykreslit** si ji vyžádá. Snímek nebo panorama dostane název
`<projekt>_<varianta>_<druh>_<rrrrmmdd-hhmmss>.png`; druhý výstup v téže sekundě dostane za časem `-2`, `-3`.
Soubory se zapisují pod dočasným názvem a přejmenují se, až jsou celé, takže zrušený výstup nezanechá žádný
soubor.

### Fronta

Výstupy vznikají jeden po druhém v pořadí, v jakém byly zadány. Pruh pod složkou ukazuje, kolik je hotovo;
**Zrušit** zastaví ten, který právě vzniká, a čekající zahodí.

## Snímky

Na kartě **Snímky** pod **Snímek**:

- velikost: 1920 × 1080, 3840 × 2160 nebo 7680 × 4320 pixelů;
- **Převzorkování 2×**: snímek se nakreslí ve dvojnásobné velikosti a zmenší, pro hladší hrany;
- vzhled, ve kterém se snímek kreslí. Pohled se do něj přepne, dokud snímek vzniká, a pak se vrátí.

**Vykreslit** vytvoří snímek ze současné kamery. Velikost, kterou grafická karta nezvládne, se odmítne dřív, než
se cokoli kreslí, a hlášení ji uvede; na referenčním počítači se snímek 7680 × 4320 vykreslí a týž snímek s
převzorkováním se odmítne. V tom případě zvolte menší velikost nebo převzorkování vypněte.

## Panoramata 360°

Pod **Panorama 360°**: velikost (4096 × 2048 nebo 8192 × 4096) a vzhled. **Vykreslit** vytvoří vodorovné
ekvirektangulární panorama z místa současné kamery, natočené ve směru jejího pohledu. Prohlížeče panoramat a
většina fotografických webů je čtou jako obrázek 360°.

## Kamerové dráhy

Kamerová dráha určuje, kudy se kamera v čase pohybuje. Dráhy patří k variantě: každá varianta má své a do nové
varianty se zkopírují. Otevřete kartu **Video** panelu **Výstup**. Seznam ukazuje dráhy aktivní varianty s
jejich délkou v sekundách.

**Nová** vytvoří dráhu:

- **Průlet z pohledu** — dva klíčové snímky v současném pohledu, 5 sekund od sebe. Změňte pohled a přidejte další.
- **Podél koleje** — kamera jede podél trasy, kterou ukazuje přehrávání (nebo podél první trasy), 3 m nad
  kolejí, od místa vlaku 1 km rychlostí 20 m/s, a dívá se 50 m dopředu.
- **S jízdou, v kabině** — kamera jede v kabině přehrávané jízdy od jejího času 30
  sekund. Náhled i exportovaný obraz ukazují trať bez vlaku.

Dráhu, se kterou chcete pracovat, zvolte v seznamu. Nový název napište do pole vedle **Nová** a stiskněte
`Enter`; **Smazat** dráhu odstraní. Každá změna je jeden krok historie, takže ji `Ctrl+Z` vrátí.

### Klíčové snímky a časová osa

Pruh pod seznamem je časová osa dráhy. Značky jsou její klíčové snímky a modrá čára je ukazatel času; kliknutím
nebo tažením po pruhu ukazatel posunete. **Přidat klíčový snímek** uloží současný pohled (jeho polohu, azimut,
sklon, náklon a zorný úhel) jako klíčový snímek v místě ukazatele, nebo 5 sekund za posledním klíčovým snímkem,
stojí-li ukazatel na klíčovém snímku nebo na začátku. **Odebrat** odebere klíčový snímek nejblíže ukazateli; dva
v dráze zůstanou vždy.

Mezi klíčovými snímky se kamera pohybuje po hladké křivce, která jimi prochází, a otáčí se rovnoměrně od směru jednoho
klíčového snímku ke směru dalšího.

### Náhled

**Náhled** ukáže pohled z dráhy v místě ukazatele. Posunem ukazatele dráhu projdete. Náhled ukazuje stejné
snímky, jaké budou ve videu. Vypnutím **Náhled** se vrátíte ke své kameře.

Dráha, jejíž trasa nebo jízda byla smazána, v seznamu zůstane, ale nejde ji zobrazit ani vykreslit; stavový
řádek uvede důvod. Smažte ji, nebo ji vytvořte znovu.

## Video

Pod **Video** na téže kartě:

- velikost snímku: 1280 × 720, 1920 × 1080 nebo 3840 × 2160 pixelů;
- snímková frekvence: 24, 25, 30, 50 nebo 60 snímků za sekundu;
- vzhled.

**Vykreslit** zapíše zvolenou dráhu jako řadu snímků PNG, `frame_000000.png`, `frame_000001.png` a tak dál, do
složky `<projekt>_<varianta>_video_<dráha>` ve složce výsledků, se souborem `manifest.json`, který zaznamená
dráhu, její verzi, velikost, snímkovou frekvenci, vzhled a počet snímků. Dráha dlouhá 10 sekund při 30 snímcích
za sekundu dá 301 snímků. Každý snímek se zapíše, až se pohled ustálí, takže video vzniká pomaleji než v reálném
čase; počítejte se dvěma a více snímky za sekundu při 1920 × 1080.

S dráhou, která sleduje jízdu, se přehrává i jízda: ve snímku `k` je vlak tam, kde je v jízdě `k / fps` sekund
po začátku dráhy. U jiné dráhy se přehrávaná jízda posouvá od místa, kde stála.

**Zrušit** zastaví video po snímku, který právě vzniká, a zapsané snímky ponechá. Další **Vykreslit** téže dráhy
pokračuje chybějícími snímky. Pokud se dráha mezitím změnila nebo se liší velikost, snímková frekvence či vzhled,
vykreslení se odmítne; zvolte jinou složku výsledků, nebo starou složku smažte.

Řadu snímků PNG převeďte na video MP4 příkazem **Kódovat do MP4** ([kapitola 29](29-offline-rendering.md)),
který použije Blender nebo FFmpeg, nebo nástrojem pro video podle svého výběru.

---

Předchozí: [Připomínky k revizi](27-review-topics.md) · [Obsah](index.md) · Další: [Vykreslování v
Blenderu](29-offline-rendering.md)
