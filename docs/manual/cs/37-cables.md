# 37. Kabely a jejich zapojení

[Obsah](index.md) · [English](../en/37-cables.md)

Návěstidla, svítidla, mazníky i trakční vedení napájejí kabely. V COYPU Builderu nakreslíte jednou, kudy kabely
vedou, a pak určíte, který rozvaděč co napájí. Z toho plynou délky, výkop v příčném řezu, výměry i schéma
zapojení. Když posunete kolej, posunou se s ní.

Skupina **Cables** je na kartě **Equip**: **Draw route**, **Connect…**, **Scheme** a **Cable table**.
V rozvržení Sandbox, a když se do okna nevejdou, jsou všechny čtyři v jedné nabídce **Cables**.

## Kreslení trasy

Stiskněte **Draw route** a klepejte na body trasy ve 3D pohledu nebo v půdorysu. Karta vedle panelu Layers
ukazuje, kde je ukazatel, a zadává se v ní název trasy a její dva typy.

- Dva body vedle jedné koleje vytvoří úsek podél ní v odsazení prvního bodu. Úsek kolej sleduje.
- Dva body na dvou stranách jedné koleje vytvoří přechod pod ní v místě prvního bodu, typem z pole
  **Crossings**.
- Bod dál než 20 m od všech kolejí se připojí přímkou po terénu.

**Enter**, dvojklepnutí nebo **Finish** trasu vytvoří. **Backspace** odebere poslední bod, **Esc** kreslení zruší.

![Vrstva Cables: výkop vedle koleje, chráničky pod ní a žlab na druhé straně](../img/37-cables.png)

Vestavěné typy jsou výkopy tří velikostí s pískovým ložem, krycími deskami a výstražnou fólií, chráničky,
betonový žlab, trubky pod kolejí a vedení na sloupech. Jejich rozměry jsou příklady. V Inspektoru má každý úsek
trasy svůj **Type**, **Offset** a **Depth from**: úroveň koleje pro výkop v zemním tělese trati, nebo terén pro
výkop dál od ní. **Apply** trasu změní v jednom kroku.

Výkop leží v zemi. Vidíte ho i s chráničkami a kabely, jen když je v panelu Layers zapnutá vrstva **Cables**,
nebo v zobrazení **X-ray**. Kreslení trasy vrstvu zapne. Žlaby a sloupy jsou vidět vždy.
Kliknutím na trasu ve 3D pohledu ji vyberete: ukáže ji Inspektor a tabulka vyznačí její řádek.

## Rozvaděče, šachty a co napájejí

Knihovna obsahuje napájecí rozvaděč, skříň zabezpečovacího zařízení, rozvaděč ohřevu výhybek, kabelovou šachtu,
označník, svítidlo a mazník. Umísťují se jako každý jiný prvek (viz
[Knihovna a umísťování objektů](18-library-and-placement.md)).

## Připojení

**Connect…** vytvoří kabely mezi jedním rozvaděčem a sadou objektů:

1. Zvolte rozvaděč, trasu a soustavu.
2. Zvolte, co připojit: návěstidla, svítidla, mazníky, stožáry nebo jiné objekty, a rozsah návrhu, na kterém
   stojí. Dialog je spočítá.
3. **One to each object** vytvoří kabel ke každému z nich. **One loop through all** vytvoří smyčku z rozvaděče
   přes všechny objekty a zpět.
4. Zadejte typ kabelu jako text, počet žil, rezervu na každém konci a přídavek délky v procentech.

Jedno **Ctrl+Z** je všechny vezme zpět. Po umístění dalších objektů připojení zopakujte: dvojice, kterou na trase
už spojuje kabel téže soustavy, druhý nedostane.

Délka kabelu je jeho část trasy, k ní rezerva na obou koncích a přídavek v procentech. Proud je ten, který
zadáte. Aplikace nepočítá zatížení, úbytky napětí ani jištění.

## Tabulka a co najdou kontroly

**Cable table** uvádí trasy s jejich kabely, konci, žilami a délkami. Klepnutí na řádek ukáže trasu nebo kabel
v Inspektoru, kde je změníte nebo smažete. Pod tabulkou je, co našly kontroly:

- krytí menší než nejmenší hloubka, v zemi nebo pod kolejí;
- silové a zabezpečovací nebo sdělovací kabely příliš blízko sebe;
- trasa příliš blízko koleji nebo základu stožáru, návěstidla či svítidla;
- kabel s volným koncem, trasa, jejíž kolej byla smazána, a výkop skrz most nebo tunel.

Nejmenší hloubky a vzdálenosti pocházejí z aktivního balíčku pravidel (viz [Kontroly](17-checks.md)). Ty,
které v něm nejsou, se nekontrolují a tabulka to uvádí.

## Ve výkresech

Panel příčného řezu i příčné řezy na listu ukazují v daném staničení výkop s ložem, deskami, fólií a kabely.
Půdorys kreslí každou soustavu trasy její barvou a typem čáry, s popiskem a řádkem v legendě: silové kabely
červeně, sdělovací oranžově, zabezpečovací modře.

**Scheme** ukáže schéma zapojení na listu: vlevo rozvaděče a z každého jeho kabely k tomu, co napájejí,
s názvy, počty žil a délkami. Poprvé pro něj list vytvoří. Chcete-li schéma na vlastním listu, zvolte tam
**New viewport ▸ Wiring scheme**.

Výměry (viz [Výkaz výměr a náklady](24-quantities-and-cost.md)) uvádějí výkop, písek, desky, fólii, chráničky, žlaby
a sloupy tras a uložené kabely podle soustav.

---

Předchozí: [Materiály a textury](36-materials-and-textures.md) · [Obsah](index.md)
· Další: [Jak je to přesné?](38-accuracy.md)
