# 34. Cíle řezu a výběr v koridoru

[Obsah](index.md) · [English](../en/34-targets-and-picking.md)

Body řezu mohou sledovat čáry, které nejsou součástí návrhu: obrubník z podkladové mapy, hranici pozemku
z vrstvy GIS nebo výšku jiné osy. Svahy úseku mohou končit na jediném zdroji terénu nebo na hotovém koridoru
jiného návrhu. A když je koridor postavený, klepnutí na něj ve 3D pohledu nebo v příčném řezu ukáže, co danou
část koridoru určuje, a dovolí to na místě změnit.

## Body, které sledují čáru

Soubor řezu může bodu dát cíl (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)):

- `target_offset: {to: kerb, side: left}` umístí bod na čáru jménem `kerb`, měřeno napříč návrhem na jeho
  levé straně. Nepovinné `min` a `max` drží vzdálenost v mezích; za nimi zůstane bod na mezi.
- `target_level: {to: platform}` nastaví výšku bodu na výšku čáry.

Jméno se přiřazuje v úseku. V seznamu **Section regions** v Inspektoru má každé jméno, které body řezu
sledují, řádek **Line “kerb”**. Zvolte v něm osu, nebo zdroj s čarami: lomené čáry podkladové mapy DXF, nebo
vrstvu GeoJSON či shapefile. Čára podkladové mapy bez výšek slouží jen pro `target_offset`.

Kde čára chybí, například za svým koncem, zůstanou bodům odsazení, která jim dává řez, a patička panelu
příčného řezu to v každém takovém staničení uvede.

## Kde svahy končí

Každý úsek má řádek **Daylight to**:

- **Terrain (every source)** je výchozí volba: svahy se potkají s terénem jako dosud.
- Jméno zdroje terénu nechá svahy potkat jen tento zdroj, například nové zaměření.
- Jméno jiného návrhu je nechá potkat hotový koridor toho návrhu, například silnici vedle trati. Návrh, jehož
  koridor ještě postavený není, je označen **(not built yet)**; nejprve ho postavte.

Kde zvolená plocha nemá data, zůstane strana otevřená, stejně jako když chybí terén, a patička panelu
příčného řezu uvede **no data in** a jméno plochy.

## Výběr v koridoru

Postavte koridor (**Build corridor** v panelu příčného řezu). Pak najeďte ukazatelem na plochu ve 3D pohledu:
zvýraznění ukáže pás této plochy 10 m na obě strany od ukazatele, na té straně koleje. Klepnutím ho vyberete.

![Vybraný svah v zářezu: Inspektor ukazuje, co ho určuje, a příčný řez spojnici](../img/34-selected-slope.png)

Inspektor ukáže místo, na které jste klepli:

- **Region** (úsek), **Section** (řez), **Station** (staničení) a **Link** (spojnici, její kód a stranu);
- **What shapes it**: parametry řezu, které tuto spojnici určují: `fill_slope` u svahu v násypu,
  `cut_slope` u svahu v zářezu, šířka, hloubka a sklony příkopu, a u pláně parametry, které umísťují její
  body.

Zadejte novou hodnotu, číslo s jednotkou nebo vzorec, a stiskněte **Change**. S volbou **This region only** se
hodnota stane přepisem úseku, stejně jako v seznamu úseků; zadáním vlastní hodnoty řezu přepis odstraníte.
S volbou **Every region of this section** se změní vlastní hodnota řezu. Vestavěný řez se změnit nedá, takže
tam dostane přepis každý úsek, který ho používá. Koridor se postaví znovu a svah se ve 3D pohledu změní.

Panel příčného řezu přejde na staničení, na které jste klepli, a nakreslí spojnici silnou modrou čarou.
Klepnutí na spojnici v příčném řezu vybere stejné místo ve staničení panelu a 3D pohled ho zvýrazní.

Klepnutí na most, tunel nebo zeď vybere tento objekt a Inspektor ho ukáže s otevřenou úpravou, jak ji
otevírá **Edit** v [kapitole 19](19-structures.md). Klepnutí na prázdný terén výběr zruší.

Skryté plochy se nevybírají: skryjte na panelu **Layers** vrstvu **Corridor** nebo jeden z jejích kódů a
klepnete skrz na to, co leží za ní.

---

Předchozí: [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md) · [Obsah](index.md)
