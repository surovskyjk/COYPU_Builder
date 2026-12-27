# 40. Jak je to přesné?

[Obsah](index.md) · [English](../en/40-accuracy.md)

Tato kapitola je pro inženýry, kteří z COYPU Builderu přebírají čísla. Každá chyba uvedená níže byla zjištěna
druhou, nezávislou metodou, která s programem nesdílí žádný kód. Úplný seznam je v [rozpočtu
přesnosti](../../data-contracts/accuracy.md) (anglicky).

| Co čtete | Největší nalezená chyba | Stačí pro |
|---|---|---|
| Souřadnice koleje, její staničení a výšky | pod 0,001 mm | vytyčení |
| Poloměr, směrník, převýšení, konec výhybky, hrana nástupiště | pod 0,001 mm | vytyčení |
| Výška ve výškovém oblouku | program počítá s parabolou: do 0,8 mm od kružnice | vytyčení |
| Trolejový vodič u podpěry | 0,4 mm příčně, 7 mm na výšku ve velkém sklonu | návrh; vodič se seřídí při montáži |
| Souběžná kolej v přechodnici | 0,3 mm; 5 mm v tramvajovém oblouku R 25 m | kladení koleje |
| Výška souběžné koleje proti výchozí koleji | 1 mm | kladení koleje |
| Objemy zemních prací a vrstev | žádná podstatná; rozhoduje model terénu | výkaz výměr |
| Soubory LandXML, IFC, DXF, CSV a glTF | pod 1 mm na kolejnicích, většinou pod 0,001 mm | předání |
| Co ukazuje 3D pohled | pod 1 mm do 30 km od základního bodu | prohlížení a měření |

## Délky v mapě a ve skutečnosti

**Staničení a délky návrhu jsou délky v mapě**, ne ve skutečnosti. Délku v mapě mění mapové zobrazení i
nadmořská výška. Když není nic vybráno, ukazuje Inspektor **Délkové zkreslení** projektu: −118 mm/km znamená,
že skutečný kilometr je v mapě o 118 mm kratší. V České republice je zkreslení zhruba od −190 do 0 mm/km.
Most, který má podle staničení 300 m, je v Praze ve skutečnosti o 38 mm delší; ocelovou konstrukci proto
objednávejte podle skutečné délky. [Měření](23-measure.md) ukazuje skutečnou délku vedle délky v mapě, když se
liší o víc než 1 mm.

## Výšky

Inspektor uvádí i **Výškový systém** projektu. U českých souřadnicových systémů předpokládá Bpv; máte-li výšky
v jiném systému, napište jeho název. Název se zapíše do souborů a výkresů, výšky samotné se nemění. Když
importovaný terén nebo model používá jiný systém, nebo ho neuvádí, program na to upozorní a uvede, o kolik se
oba systémy obvykle liší. Nepřevedená výška z družicového přijímače je asi o 45 m větší.

## Vytyčovací tabulka

**IFC ▾ › Vytyčovací tabulka…** na kartě **Model** zapíše tabulku pro geodeta jako sešit Excelu, CSV nebo PDF.
V poli **Body** zvolte **Hlavní body** (směrového řešení, nivelety a převýšení), body **V pravidelném kroku**,
nebo **Hlavní body a pravidelný krok**. Zaškrtněte osu nebo kolejnice, případně zadejte odsazení, například
`-2,5; 3` (vlevo kladně). Zvolte také počet desetinných míst a v projektu v Křovákově zobrazení i to, zda zapsat souřadnice E a N, nebo
kladné Y a X. Výkres zaokrouhluje výšky na centimetry, geodetovi proto předejte tuto tabulku, ne
výkres.

![Okno Vytyčovací tabulka; v Inspektoru délkové zkreslení a výškový systém](../img/40-accuracy.png)

## Na co si dát pozor

- **Souřadnice převedené z GPS (WGS 84) platí asi na 1 m.** To je mez přesnosti zveřejněného převodu. Terén,
  snímky a zaměření pro návrh proto importujte v národním souřadnicovém systému.
- Terén je jen tak přesný jako jeho zdroj: veřejně dostupný model se od skutečnosti liší o decimetry a program
  to zlepšit nemůže.
- Souběžná kolej ze staršího projektu se může v oblouku ve sklonu výškou lišit od výchozí koleje o několik
  centimetrů. Projekt ji při otevření vyjmenuje; [odvoďte ji znovu](16-parallel-tracks.md#kolej-ze-staršího-projektu).

---

Předchozí: [Jízdní řády](39-timetables.md) · Další: [Průvodce](41-walkthrough.md)
