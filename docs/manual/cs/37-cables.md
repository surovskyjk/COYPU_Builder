# 37. Kabely a jejich zapojení

[Obsah](index.md) · [English](../en/37-cables.md)

Návěstidla, svítidla, mazníky i trakční vedení potřebují kabely. V COYPU Builderu jednou nakreslíte, kudy kabely
vedou, a pak určíte, co který rozvaděč napájí. Z toho plynou délky, výkop v příčném řezu, výměry i schéma
zapojení. Když posunete kolej, posunou se s ní.

Skupina **Kabely** je na kartě **Vybavení** (Equip): **Nakreslit trasu**, **Připojit…**, **Schéma** a
**Tabulka kabelů**. Ve stylu **Sandbox**, a když se do okna nevejdou, jsou všechny čtyři v jedné nabídce
**Kabely**.

## Kreslení trasy

Stiskněte **Nakreslit trasu** a klikejte na body trasy ve 3D pohledu nebo v půdorysu. Okénko vedle panelu
**Vrstvy** ukazuje, kde je ukazatel, a zadává se v něm název trasy a její dva typy uložení.

- Dva body vedle jedné koleje vytvoří úsek podél ní v odsazení prvního bodu. Tento úsek kolej sleduje.
- Dva body na dvou stranách jedné koleje vytvoří přechod pod ní v místě prvního bodu, typem z pole
  **Přechody**.
- Bod vzdálený od všech kolejí víc než 20 m se připojí přímým úsekem v terénu.

`Enter`, dvojité kliknutí nebo **Dokončit** trasu vytvoří. `Backspace` odebere poslední bod, `Esc` kreslení zruší.

![Vrstva Kabely: výkop vedle koleje, chráničky pod ní a žlab na druhé straně](../img/37-cables.png)

K dispozici jsou výkopy tří velikostí s pískovým ložem, krycími deskami a výstražnou fólií, chráničky,
betonový žlab, trubky pod kolejí a vedení na sloupech. Jejich rozměry jsou příklady. V Inspektoru má každý úsek
trasy svůj **Typ**, **Odsazení** a **Hloubka od**: úroveň koleje pro výkop v zemním tělese trati, nebo terén pro
výkop dál od ní. **Použít** trasu změní v jednom kroku.

Výkop leží v zemi. Vidíte ho i s chráničkami a kabely, jen když je v panelu **Vrstvy** zapnutá vrstva
**Kabely**, nebo v zobrazení **Rentgen**. Při kreslení trasy se vrstva zapne sama. Žlaby a sloupy jsou vidět
vždy. Kliknutím na trasu ve 3D pohledu ji vyberete: ukáže ji Inspektor a tabulka vyznačí její řádek.

## Rozvaděče, šachty a co napájejí

Knihovna obsahuje napájecí rozvaděč, skříň zabezpečovacího zařízení, rozvaděč ohřevu výhybek, kabelovou šachtu,
označník, svítidlo a mazník. Umísťují se jako každá jiná položka (viz [Knihovna a umísťování
objektů](18-library-and-placement.md)).

## Připojení

**Připojit…** vytvoří kabely mezi jedním rozvaděčem a sadou objektů:

1. Zvolte rozvaděč, trasu a soustavu.
2. Zvolte, co připojit: návěstidla, svítidla, mazníky, stožáry nebo jiné objekty, a také návrh a rozsah
   staničení, kde stojí. Dialog uvede jejich počet.
3. **Jeden ke každému objektu** vytvoří kabel ke každému z nich. **Jedna smyčka přes všechny** vytvoří smyčku z
   rozvaděče přes všechny objekty a zpět.
4. Zadejte typ kabelu (volný text), počet žil, rezervu na každém konci a přídavek délky v procentech.

Jedno `Ctrl+Z` je všechny zase odebere. Po umístění dalších objektů připojení zopakujte: kde už na trase kabel
téže soustavy vede, druhý se nepřidá.

Délka kabelu je délka jeho části trasy, rezerva na obou koncích a přídavek v procentech. Proud je hodnota,
kterou zadáte. Aplikace nepočítá zatížení, úbytky napětí ani jištění.

## Tabulka a co najdou kontroly

**Tabulka kabelů** uvádí trasy s jejich kabely, konci, žilami a délkami. Kliknutím na řádek ukážete trasu nebo
kabel v Inspektoru, kde je změníte nebo smažete. Pod tabulkou je, co našly kontroly:

- krytí menší než nejmenší hloubka, v zemi nebo pod kolejí;
- silové a zabezpečovací nebo sdělovací kabely příliš blízko sebe;
- trasa příliš blízko koleje nebo základu stožáru, návěstidla či svítidla;
- kabel s volným koncem, trasa, jejíž kolej byla smazána, a výkop procházející mostem nebo tunelem.

Nejmenší hloubky a vzdálenosti pocházejí z aktivního balíčku pravidel (viz [Kontroly](17-checks.md)). Ty,
které v něm nejsou, se nekontrolují a tabulka to uvádí.

## Ve výkresech

Panel **Příčný řez** i příčné řezy na listu ukazují v daném staničení výkop s ložem, deskami, fólií a kabely.
Na situaci má každá soustava kabelů v trase svou barvu a typ čáry, popisek a řádek v legendě: silové kabely
červeně, sdělovací oranžově, zabezpečovací modře.

**Schéma** ukáže schéma zapojení na listu: vlevo rozvaděče a z každého jeho kabely k tomu, co napájejí, s názvy,
počty žil a délkami. Pokud takový list ještě není, vytvoří se. Chcete-li schéma na vlastním listu, zvolte tam
**Nový výřez ▸ Schéma zapojení**.

Výměry (viz [Výkaz výměr a náklady](24-quantities-and-cost.md)) uvádějí výkop, písek, desky, fólii, chráničky, žlaby
a sloupy tras a uložené kabely podle soustav.

---

Předchozí: [Materiály a textury](36-materials-and-textures.md) · [Obsah](index.md) · Další: [Práce v
týmu](38-working-in-a-team.md)
