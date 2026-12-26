# 40. Jak je to přesné?

[Obsah](index.md) · [English](../en/40-accuracy.md)

Pro inženýry, kteří z COYPU Builderu přebírají čísla. Každé číslo níže změřila druhá metoda, která s programem
nesdílí žádný kód. Úplný seznam je v
[rozpočtu přesnosti](../../data-contracts/accuracy.md) (anglicky).

| Co čtete | Největší nalezená chyba | Stačí pro |
|---|---|---|
| Souřadnice koleje, její staničení a výšky | pod 0,001 mm | vytyčení |
| Poloměr, směrník, převýšení, konec výhybky, hrana nástupiště | pod 0,001 mm | vytyčení |
| Výška v zakružovacím oblouku | program kreslí parabolu: do 0,8 mm od kružnice | vytyčení |
| Trolejový drát u podpěry | 0,4 mm příčně, 7 mm na výšku ve velkém sklonu | návrh; montáž drát seřídí |
| Souběžná kolej v přechodnici | 0,3 mm; 5 mm v tramvajovém oblouku R 25 m | kladení koleje |
| Objemy zemních prací a vrstev | žádná podstatná; rozhoduje model terénu | výkaz výměr |
| Soubory LandXML, IFC, DXF, CSV a glTF | pod 1 mm na kolejnicích, většinou pod 0,001 mm | předání |
| Co ukazuje 3D pohled | pod 1 mm do 30 km od základního bodu | prohlížení a měření |

## Délky v mapě a ve skutečnosti

**Staničení a délky návrhu jsou délky v mapě**, ne ve skutečnosti. Mapové zobrazení je prodlužuje nebo zkracuje a
nadmořská výška také. Když nic nevyberete, ukazuje Inspektor délkové zkreslení projektu (**Map scale**):
−118 mm/km znamená, že kilometr ve skutečnosti je v mapě o 118 mm kratší. V České republice leží zhruba mezi −190 a
0 mm/km. Most dlouhý 300 m je v Praze o 38 mm delší, než říká staničení, ocel proto objednávejte podle
skutečné délky. [Měření](23-measure.md) ukazuje skutečnou délku vedle délky v mapě, když se liší o víc než
1 mm.

## Výšky

Inspektor uvádí i výškový systém projektu (**Height system**). České zobrazení předpokládá Bpv; máte-li výšky
v jiném systému, napište jeho název. Název se zapíše do souborů a výkresů a žádná výška se nezmění. Když
importovaný terén nebo model používá jiný systém, nebo ho neuvádí, program vás upozorní a řekne, o kolik se oba
systémy obvykle liší. Výška z družicového přijímače bez převodu je asi o 45 m větší.

## Vytyčovací tabulka

**IFC ▾ › Setting-out table…** na kartě **Model** zapíše tabulku pro geodeta jako sešit, CSV nebo PDF: hlavní body
směrového řešení, nivelety a převýšení, body v pravidelném kroku, nebo obojí. Vyberte osu, kolejnice nebo
odsazení, například `-2,5; 3` (vlevo kladně), počet desetinných míst a to, zda zapsat E a N, nebo kladné Y a X
Křovákova zobrazení. Výkres zaokrouhluje výšky na centimetr, geodetovi proto dejte tuto tabulku, ne výkres.

![Okno Setting-out table; v Inspektoru délkové zkreslení a výškový systém](../img/40-accuracy.png)

## Na co si dát pozor

- **Souřadnice převedené z GPS (WGS 84) platí asi na 1 m.** To je mez zveřejněného převodu. Terén, snímky a
  zaměření pro návrh mají přijít v národním systému.
- Terén je tak přesný jako jeho zdroj: veřejný model se liší o decimetry, ať s ním program dělá cokoli.
- Souběžná kolej ve velkém sklonu v oblouku přebírá výšku hlavní koleje ve stejném staničení. Při 60 ‰ tramvaje
  může být 0,2 m mimo rovinu první koleje. Dejte tam druhé koleji vlastní niveletu.

---

Předchozí: [Kabely a jejich zapojení](37-cables.md) · [Obsah](index.md)
