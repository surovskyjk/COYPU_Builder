# 41. Průvodce

<!-- written by tools/gen_walkthrough.py from the tutorial's lessons — do not edit by hand -->

[Obsah](index.md) · [English](../en/41-walkthrough.md)

Tady jsou lekce průvodce, který je přímo v aplikaci, stejnými slovy. V aplikaci stojí malá karta vedle prvku,
kterého se krok týká, a jakmile krok uděláte, průvodce sám pokračuje.

**Lekci spustíte** tlačítkem **Průvodce** na úvodní kartě nebo v nabídce **Nápověda ▾** na pravém konci pásu
karet. Dokončené lekce mají v nabídce zatržítko.

První lekce pracuje v ukázce. Ostatní pracují ve cvičném projektu, krátké tramvajové trati, který aplikace
vytvoří, když ho nemáte. Vašeho otevřeného projektu se průvodce nedotkne: než ho aplikace zavře, zeptá se na
neuložené změny.

**Když si nevíte rady**, tlačítko **Ukázat** udělá krok za vás, **Přeskočit tento krok** pokračuje bez něj a
**Zpět** se vrátí. Esc kartu schová a malé tlačítko v rohu pohledu ji zase ukáže.

## 1. Rozhlédněte se

Otevřete ukázkovou trať, pohnete pohledem, spustíte vlak a svezete se v kabině. (asi 3 min)

1. **Otevřete ukázkovou trať.** Ukázka je skutečná železniční trať dlouhá 18 km s jedním vlakem. Stiskněte
   **Otevřít ukázku**. Otevře se jako nový projekt, takže nemůžete nic pokazit.
2. **Otočte pohled.** Podržte v pohledu levé tlačítko myši a táhněte. Pohled se otáčí kolem vlaku.
3. **Přibližte se.** Otáčejte nad pohledem kolečkem myši. Jedním směrem se přiblížíte, druhým oddálíte.
4. **Posuňte pohled.** Stiskněte kolečko myši, podržte je a táhněte. Pohled se posouvá do stran, nahoru a
   dolů.
5. **Rozjeďte vlak.** Stiskněte tlačítko přehrávání pod pohledem, nebo mezerník. Pod ním je trať: modrá křivka
   je rychlost vlaku a kroužky jsou jeho zastavení.
6. **Jízda v kabině.** Stiskněte **Z kabiny**. Trať vidíte jako strojvedoucí.
7. **Vystupte z kabiny.** Stiskněte **Volně**. To je pohled, se kterým jste začínali a který budete používat
   nejčastěji.
8. **Vyberte vzhled.** Otevřete nabídku vedle kamer a pod nadpisem **Vzhled** vyberte **Prezentační**. Přidá
   oblohu, slunce a skutečné povrchy. Pro práci se vraťte k volbě **Technický**, která je jednoduchá a rychlá.

![Lekce 1: karta kroku „Otočte pohled“ vedle prvku, kterého se týká](../img/41-look-around.png)

Umíte se pohybovat, přehrát jízdu a změnit vzhled. Až tuto kartu opustíte, vrátí se pohledu vzhled, který měl
před lekcí. Příště si nakreslíte vlastní trasu.

## 2. Vlastní trasa

Začnete projekt na zvoleném místě, nakreslíte trasu, nastavíte poloměr, přečtete podélný profil a sestavíte
těleso trati. (asi 5 min)

1. **Začněte projekt.** Každá trasa patří do projektu, a projekt je jeden soubor. Stiskněte **Nový**. Máte-li
   otevřený projekt, aplikace se nejdřív zeptá na neuložené změny.
2. **Řekněte, co a kde.** Vyberte začátek ze šablony a šablonu jménem tram, která má poloměry vhodné pro
   tramvaje. Do řádku **Poloha** napište E 740000 a N 1040000, což je místo v Praze. Pak stiskněte
   **Vytvořit**.
3. **Nakreslete trasu.** Klikněte v pohledu na čtyři místa zleva doprava tak, aby se trasa dvakrát zalomila.
   Na konci klikněte dvakrát. Backspace vrátí poslední bod.
4. **Vyberte oblouk.** Z bodů, na které jste klikli, jsou úchyty a do každého zalomení aplikace vložila
   oblouk. Klikněte na úchyt prvního oblouku. Jeho hodnoty se ukážou v panelu **Inspektor**.
5. **Nastavte poloměr.** Do pole s poloměrem napište 80 a stiskněte Enter: oblouk se hned zostří. Každou změnu
   vrátí Ctrl+Z.
6. **Přečtěte si podélný profil.** **Podélný profil** ukazuje výšky podél trasy od začátku do konce. Pohybujte
   nad ním myší: značka na koleji ukáže, které místo právě čtete.
7. **Sestavte těleso trati.** Zatím je trasa jen kolej ve vzduchu. Co je pod ní a vedle ní, říká řez.
   Stiskněte **Sestavit koridor**: aplikace zjistí, že trasa řez nemá, a nějaký nabídne.
8. **Přijměte řez.** Nabídnutý řez ponechte a stiskněte **Přidat úsek řezu**. Úsek je část trasy s jedním
   řezem, tento zabere celou trasu. Aplikace pak podél ní sestaví celé těleso.
9. **Prohlédněte si, co jste sestavili.** Díváte se shora. Stiskněte levé tlačítko vedle trasy a tažením dolů
   pohled nakloňte. Kolečkem se přiblížíte.

![Lekce 2: karta kroku „Nastavte poloměr“ vedle prvku, kterého se týká](../img/41-own-line.png)

Nakreslili jste trasu a sestavili její těleso. Do souboru ji uloží **Uložit**. Další lekce pokračují v tomto
projektu, dokud je otevřený.

## 3. Řez a objemy

Přečtete příčný řez, v části trasy ho změníte, znovu sestavíte koridor a spočítáte materiál. (asi 4 min)

1. **Dejte trase terén.** Zatím není co kopat: projekt nemá terén. Stiskněte **Ukázat**: aplikace položí pod
   trasu kousek vymyšleného terénu a trasu znovu sestaví. Do vlastního projektu přidáte skutečný terén
   tlačítkem **Importovat**.
2. **Podívejte se na příčný řez.** **Příčný řez** ukáže trasu v jednom místě rozříznutou napříč: kolejnice,
   desku, ve které leží, a terén, ke kterému po obou stranách vedou svahy. Stiskněte ho.
3. **Posuňte řez.** Řez je tam, kam ukážete. Pohybujte myší po kartě **Podélný profil** a sledujte, jak se
   příčný řez mění.
4. **Vyberte rozměr.** Většina rozměrů řezu se může podél trati měnit. V panelu **Inspektor** otevřete pod
   úsekem trasy **Parametry** a v nich skupinu **Pláň**. Pod názvem **Pláň pod TK** otevřete malou nabídku a
   zvolte **Změnit odtud až tam**.
5. **Prohlubte kus trati.** Změna začne tam, kde stojí řez. Do pole **Nová hodnota** napište +20 cm: spodek
   desky na 10 m klesne z 0,7 m na 0,9 m pod temeno kolejnice, 30 m tak zůstane a na dalších 10 m se vrátí.
   Věta pod grafem říká, odkud kam; pak stiskněte **Změnit**.
6. **Sestavte znovu.** Těleso trati má ještě starý tvar. Stiskněte **Sestavit koridor**: počítají se jen
   změněná místa.
7. **Podívejte se na změnu.** Změněný kus trati je vyznačený v panelu **Podélný profil**. Jeďte po něm pomalu
   myší: v příčném řezu spodek desky klesne a zase se vrátí. Kde klesá nebo stoupá, říká řádek pod kresbou,
   jak je hluboko.
8. **Spočítejte materiál.** Stiskněte **Vypočítat výměry**. Aplikace změří celou trasu: výkopy a násypy, desku
   i kolejnice.
9. **Přečtěte si tabulku.** Každý řádek je jeden druh práce: výkopy a násypy, vrstvy, kolejnice. Kus trati,
   který jste prohloubili o 20 cm, přidal k desce asi 40 m³. Po změně trasy ukáže tečka u tlačítka, že jsou
   čísla stará: pak počítejte znovu.

![Lekce 3: karta kroku „Přečtěte si tabulku“ vedle prvku, kterého se týká](../img/41-section-and-volumes.png)

Umíte změnit část trasy a zjistit, kolik je na ni potřeba materiálu. Příště podél ní něco postavíte.

## 4. Co stojí podél trasy

Umístíte lampu, pravidlem postavíte řadu stožárů, spustíte kontroly a podíváte se na místo, které našly. (asi
4 min)

1. **Otevřete knihovnu.** **Knihovna** obsahuje to, co podél trati stojí: lampy, návěsti, přístřešky, lavičky,
   stromy. Stiskněte ji.
2. **Vyberte lampu.** Do hledání napište pouliční lampa. Pak klikněte na první v seznamu.
3. **Umístěte ji.** Stiskněte **Umístit** a klikněte těsně vedle koleje, nejvýš 20 m od ní. Lampa si pamatuje
   své místo na trase, takže se posune s kolejí. Esc umisťování ukončí.
4. **Nechte pracovat pravidlo.** Sto stožárů nikdo neumisťuje po jednom. Stiskněte **Trakční vedení**:
   pravidlo spočítá, kde mají stát, a zavěsí na ně trolej.
5. **Postavte stožáry.** Pravidlo čte meze, třeba největší rozpětí stožárů, z balíčku pravidel: stiskněte
   tlačítko s ukázkovým. **Celý návrh** vezme trasu od začátku do konce. Pak stiskněte **Umístit**.
6. **Zkontrolujte trasu.** Aplikace porovnává trasu s balíčkem pravidel: poloměry, sklony, vzdálenosti. Po
   každé změně to dělá sama. Tlačítkem **Zkontrolovat** to spustíte hned: stiskněte ho.
7. **Chtějte po ní příliš.** Teď po trase chtějte víc, než zvládne. V panelu **Inspektor** napište do pole
   **Traťová rychlost** hodnotu 60 a stiskněte Enter. Oblouky jsou na takovou rychlost příliš ostré a aplikace
   to sama zjistí.
8. **Podívejte se, co se našlo.** **Nálezy** počítá, co se našlo. Stiskněte tlačítko a otevře se seznam: chyby
   jsou červené, varování oranžová.
9. **Jděte na to místo.** Klikněte v seznamu na nález: pod ním si přečtete, co je špatně a o kolik. **Přejít**
   vás na to místo přenese.

![Lekce 4: karta kroku „Jděte na to místo“ vedle prvku, kterého se týká](../img/41-along-the-line.png)

Umíte věci umístit ručně i pravidlem a najít, co je špatně. Příště po vaší trase pojede tramvaj.

## 5. Vlaky a jízdní řády

Spočítáte jízdu tramvaje, podíváte se na ni a sestavíte malý jízdní řád s linkou a spoji. (asi 5 min)

1. **Spočítejte jízdu.** Jízda je cesta jednoho vozidla: jeho rychlost a čas na každém metru. Stiskněte
   **Vypočítat jízdy**.
2. **Přidejte tramvaj.** Otevřete **Přidat vozidlo** a vyberte tramvaj. Pak stiskněte **Vypočítat**. Aplikace
   spočítá, jak se rozjíždí, brzdí a projíždí oblouky.
3. **Podívejte se, jak jede.** Stiskněte tlačítko přehrávání, nebo mezerník. Křivka vedle něj ukazuje rychlost
   během cesty.
4. **Otevřete jízdní řád.** Jízda říká, jak jede jedno vozidlo, jízdní řád říká, kdy které jede. Otevřete
   kartu **Jízdní řád**.
5. **Založte jízdní řád.** Stiskněte **Nový jízdní řád**, jméno nechte a potvrďte. Aplikace se pak zeptá na
   první linku.
6. **Přidejte linku.** Napište zastávky, každou na vlastní řádek, a za středník minuty od té předchozí: Mlýn,
   pak Tržiště; 2, pak Nádraží; 3. Potom stiskněte **Přidat**.
7. **Doplňte spoje.** Stiskněte **Přidat spoje**. Aplikace nabídne spoj každých deset minut od 6:00 do 8:00.
   Stiskněte **Přidat** a tabulka se vyplní.
8. **Přejděte k vozidlům.** První tabulka má v řádcích zastávky a ve sloupcích spoje. Druhá říká, které
   vozidlo jede který spoj. Otevřete kartu **Vozový**.

![Lekce 5: karta kroku „Přejděte k vozidlům“ vedle prvku, kterého se týká](../img/41-trains-and-timetables.png)

Umíte vypravit vozidlo a naplánovat mu den. Spoje by teď vozidlům rozdělilo **Sestavit výkony**. Příště z
trasy uděláte výkresy.

## 6. Výkresy a exporty

Vytvoříte výkresy, přidáte přehlednou situaci, uložíte je do PDF a model zapíšete do IFC. (asi 4 min)

1. **Začněte s výkresy.** Výkresy kreslí aplikace přímo z modelu, nic se nepřekresluje ručně. Stiskněte
   **Vytvořit sadu**.
2. **Vytvořte výkresy.** V okně je vaše trasa od začátku do konce: situace, podélný profil a příčné řezy.
   Stiskněte **Vytvořit**.
3. **Prohlédněte si výkres.** První výkres už stojí místo 3D pohledu. Zavřete okno a dvakrát klikněte v
   seznamu na jiný výkres. Mezi výkresy a modelem přepíná **Listy**.
4. **Přidejte přehlednou situaci.** Otevřete **Upravit ▾**, pak **Nový výřez** a vyberte **Přehledná
   situace**. Tažením nakreslete obdélník tam, kde je na výkresu místo. Přehledná situace je malá mapa celé
   trasy, na které je vidět, kde leží který výkres situace.
5. **Předejte výkresy.** Stiskněte **Exportovat**. Umí zapsat PDF, DXF nebo SVG.
6. **Uložte PDF.** Nechte zaškrtnuté **PDF**, zvolte, kam se má soubor uložit, a stiskněte **Exportovat**.
   Zapsané soubory pak uvidíte v okně.
7. **Předejte model dál.** IFC je formát, ve kterém si stavební programy předávají modely. Na kartě **Model**
   otevřete nabídku **IFC** a vyberte **Exportovat IFC**.
8. **Zapište soubor IFC.** Zvolte, kam se má soubor uložit, a stiskněte **Exportovat**. Aplikace pak soubor
   zkontroluje a vypíše, co našla.

![Lekce 6: karta kroku „Předejte výkresy“ vedle prvku, kterého se týká](../img/41-drawings-and-exports.png)

Trasa je na papíře i v souboru, který otevřou ostatní. Až tuto kartu opustíte, vrátí se 3D pohled. Poslední
lekce vás s brýlemi postaví přímo na kolej.

## 7. Virtuální realita

Připravíte brýle, naučíte se tlačítka ovladačů a vstoupíte na trať. (asi 4 min)

1. **Připravte brýle.** Zapněte brýle a připojte je k počítači, u bezdrátových spusťte přenos obrazu. S
   přípravou vám pomůže **Připojit brýle** v nabídce **Nápověda**. Bez brýlí můžete tady skončit a vrátit se
   později.
2. **Jak se pohybovat.** Při chůzi zatlačte pravou páčku dopředu: oblouk ukáže, kam se postavíte. Pusťte ji a
   jste tam. Stejnou páčkou do strany se otáčíte.
3. **Jak vybírat.** Namiřte na tlačítko a stiskněte spoušť pod ukazovákem, tak se tiskne všechno. Horní
   tlačítko levého ovladače, Y, otevírá a zavírá panel. Když se ztratíte, podržte ho vteřinu a vrátí vás zpět.
4. **Vstupte.** Na pravém konci pásu karet stiskněte **Vstoupit do VR**: aplikace se spustí znovu pro VR a
   předtím se zeptá na neuložené změny. Pak si nasaďte brýle. Poprvé vyberte **Ukažte mi, jak na to**, a až
   budete chtít skončit, **Opustit VR**.

![Lekce 7: karta kroku „Připravte brýle“ vedle prvku, kterého se týká](../img/41-virtual-reality.png)

To byla poslední lekce. Ke všemu, co jste viděli, má příručka (F1) kapitolu a lekce najdete v nabídce
Nápověda.

---

Předchozí: [Jak je to přesné?](40-accuracy.md) · Další: [Odvodnění](42-drainage.md)
