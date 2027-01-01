# 34. Cíle řezu a výběr v koridoru

[Obsah](index.md) · [English](../en/34-targets-and-picking.md)

Body řezu mohou sledovat čáry, které nejsou součástí návrhu: obrubník z podkladové mapy, hranici pozemku z
vrstvy GIS nebo výšku jiné trasy. Svahy úseku mohou končit na jednom zvoleném zdroji terénu nebo na sestaveném
koridoru jiného návrhu. Když je koridor sestaven, stačí na něj ve 3D pohledu nebo v příčném řezu kliknout:
uvidíte, co danou část koridoru určuje, a můžete to hned změnit.

## Body, které sledují čáru

V souboru řezu lze bodu určit cíl (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)):

- `target_offset: {to: kerb, side: left}` umístí bod na čáru s názvem `kerb`, ve směru kolmém na návrh, na jeho
  levé straně. Nepovinné `min` a `max` vzdálenost omezují; mimo ně zůstane bod na mezi.
- `target_level: {to: platform}` nastaví výšku bodu na výšku čáry.

Čára se názvu přiřazuje v úseku. V seznamu **Úseky řezů** v Inspektoru má každý název, který body řezu sledují,
řádek **Čára „kerb“**. Zvolte v něm trasu, nebo zdroj s čarami: lomené čáry podkladové mapy DXF, nebo vrstvu
GeoJSON či shapefile. Čára podkladové mapy bez výšek slouží jen pro `target_offset`.

Kde čára chybí, například za jejím koncem, zůstanou bodům odsazení daná řezem a patička panelu **Příčný řez** to
v každém takovém staničení uvede. Po sestavení koridoru se každý takový úsek objeví i v panelu **Nálezy** (Issues)
jako **Nesplněné cíle řezu**: jeden řádek na úsek, s názvem čáry a číslem úseku řezu. Kliknutím na řádek
přejdete na první staničení úseku.

## Řezy, které se mění s obloukem

Ve výrazech řezu lze použít tři hodnoty platné ve staničení, pro které se řez počítá:

- `cant_side`: 1, je-li převýšena levá kolejnice, −1, je-li převýšena pravá, 0 bez převýšení;
- `curve_side`: 1 v levotočivém oblouku nebo jeho přechodnici, −1 v pravotočivém, 0 v přímé;
- `cant_m`: převýšení v metrech, se znaménkem `cant_side`.

Například pláň, která má v přímé střechovitý sklon a v oblouku s převýšením se sklání k nižší straně, má výšku
okrajů určenou pomocí `cant_side`:

```yaml
dy: "-depth - fall * (1 - abs(cant_side)) + fall * cant_side"
```

V přímé je `cant_side` 0 a oba okraje klesnou o `fall`; v oblouku jeden okraj stoupne a druhý klesne, takže pláň
je jedna rovina. Ve formuláři parametrů, který žádné staničení nemá, jsou tyto hodnoty 0. Žádný parametr nesmí
mít stejný název. Vestavěné řezy tyto hodnoty nepoužívají.

## Násyp se zlomem

Vysoký násyp bývá nahoře strmější a níže pozvolnější. V pravidle násypu lze místo laviček zadat zlom sklonu:

```yaml
fill:
  slope: "1:1.5"
  break_height: 4 m
  lower_slope: "1:2"
```

Násyp vyšší než 4 m má první 4 m sklon 1:1,5 a níže 1:2; nižší násyp má jeden sklon. Zadejte obě hodnoty, nebo
žádnou; společně s lavičkami je použít nelze a soubor se odmítne s hlášením, které uvede stranu. Dolní svah je
samostatný svah: když na něj kliknete, uvidíte pod nadpisem **Co určuje její tvar** parametry `lower_slope` a
`break_height` a můžete je tam hned změnit.

## Kde svahy končí

Každý úsek má řádek **Svahy k**:

- **Terén (všechny zdroje)** je výchozí volba: svahy sahají k terénu složenému ze všech zdrojů.
- S názvem jednoho zdroje terénu sahají svahy jen k němu, například k novému zaměření.
- S názvem jiného návrhu sahají k jeho sestavenému koridoru, například ke komunikaci vedle trati. Návrh, jehož
  koridor ještě sestaven není, má za názvem *(ještě není sestaven)*; nejdřív ho sestavte.

Kde zvolený povrch nemá data, zůstane strana otevřená, stejně jako když chybí terén, a patička panelu **Příčný
řez** to uvede i s názvem povrchu.

## Výběr v koridoru

Sestavte koridor (**Sestavit koridor** v panelu **Příčný řez**). Pak najeďte ukazatelem na plochu ve 3D pohledu:
zvýrazní se pás této plochy 10 m na obě strany od ukazatele, na příslušné straně koleje. Kliknutím ho vyberete.

![Vybraný svah v zářezu: Inspektor ukazuje, co ho určuje, a příčný řez spojnici](../img/34-selected-slope.png)

Inspektor ukáže údaje o místě, na které jste klikli:

- **Úsek**, **Řez**, **Staničení** a **Spojnice**;
- **Co určuje její tvar**: parametry řezu, které tuto spojnici určují: `fill_slope` u svahu v násypu,
  `cut_slope` u svahu v zářezu, šířka, hloubka a sklony příkopu, a u pláně parametry, které umísťují její
  body.

Pod nadpisem **Změna** zvolte, čeho se změna týká, a zadejte novou hodnotu, číslo s jednotkou nebo vzorec. S
volbou **Jen tento úsek** se hodnota uloží jako přepsaný parametr úseku, stejně jako v seznamu úseků; když
zadáte původní hodnotu řezu, přepsání se zruší. S volbou **Všechny úseky s tímto řezem** se změní hodnota v
samotném řezu. Vestavěný řez změnit nelze, proto se v tom případě hodnota přepíše v každém úseku, který ho
používá. Koridor se sestaví znovu a svah se ve 3D pohledu změní.

Panel **Příčný řez** přejde na staničení, na které jste klikli, a nakreslí spojnici silnou modrou čarou. Když na
spojnici kliknete v příčném řezu, vybere se stejné místo ve staničení panelu a zvýrazní se ve 3D pohledu.

Kliknutím na most, tunel nebo zeď vyberete tento objekt a Inspektor ho ukáže s otevřeným formulářem úprav,
stejným jako po stisknutí **Upravit** (viz [Stavební objekty](19-structures.md)). Uvnitř stavebního objektu
kreslí panel **Příčný řez** i jeho části; kliknutím na kteroukoli z nich objekt také vyberete. Kliknutím na
prázdný terén výběr zrušíte.

Skryté plochy se nevybírají: když v panelu **Vrstvy** (Layers) skryjete vrstvu **Koridor** nebo jeden z jejích
kódů, vyberete kliknutím to, co leží za ní. Terén zakrývá, co leží pod ním: kliknutím tam, kde je terén před
plochou, objektem nebo prvkem, nevyberete nic, protože terén sám se nevybírá. Skryjte vrstvu **Terén** nebo jí
nastavte neprůhlednost pod 50 % a kliknutí projde skrz něj.

---

Předchozí: [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md) · [Obsah](index.md) · Další: [České
balíčky](35-czech-pack.md)
