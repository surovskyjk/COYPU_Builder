# 42. Odvodnění

[Obsah](index.md) · [English](../en/42-drainage.md)

Příkopy řezu, trubky, trativody, šachty a vyústění tvoří jednu síť. Kreslíte ji ve směru, kterým teče voda. Její délky,
sklony a hloubky vyplývají z koleje, koridoru a terénu a po posunutí koleje se změní s ní. Kolik vody sítí teče, aplikace
nepočítá.

Skupina **Odvodnění** je na kartě **Model**: **Kreslit…**, **Z řezů** a **Tabulka odvodnění**. V rozložení Sandbox a tam,
kde je okno příliš úzké, jsou všechny tři v jedné nabídce **Odvodnění**.

## Převzetí příkopů koridoru

Sestavte koridor koleje, jejíž řez má příkop (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)), vyberte kolej a
stiskněte **Z řezů**. Na každé straně vznikne úsek od každého nejvyššího místa příkopu k dalšímu nejnižšímu. Takový úsek
nemá vlastní rozměry: když se řez změní, sestavte koridor znovu a úsek se přizpůsobí. Příkaz můžete kdykoli spustit znovu.
Přidá jen to, co je nové.

## Kreslení trubek, trativodů a příkopů

Stiskněte **Kreslit…** a klikejte na body od horního konce k dolnímu. Karta vedle panelu vrstev říká, co kreslíte: trubku,
trativod, příkop, krytý žlab nebo propustek, který projekt má. Je na ní také díl, co stojí v každém bodě a čím je poslední
bod. Modrý náhled ukazuje výsledek ještě před dokončením, s délkou a sklonem posledního úseku.

- U koleje dostane bod staničení a odsazení a posouvá se s ní. **Hloubka** se měří od výšky koleje, jinde od terénu. Před
  každým kliknutím ji můžete změnit. Mimo kolej je proto potřeba terén nebo koridor. Vyústění si nechá výšku, v níž bylo
  nakresleno, protože potok se s kolejí nehýbe.
- Bod u šachty nebo u konce či nejnižšího místa příkopu se k nim přichytí. U příkopu převezme jeho výšku.
- Rohy příkopu ve volném terénu nejsou samostatné body sítě.
- Kliknutí na trubku nebo příkop, který už existuje, na něj vloží bod. Jeho trasa ani výšky se nezmění a můžete od něj
  kreslit dál. Nový bod má výšku zadanou stejným způsobem jako oba sousední.

Trubka nebo příkop má mezi dvěma body nejvýš 10 km.

**Enter**, dvojklik nebo **Dokončit** trasu vytvoří. **Backspace** odebere poslední bod, **Esc** kreslení zruší. Každá trasa
je jeden krok příkazu **Zpět**.

![Sběrač vedle koleje se šachtami, trativod mezi kolejemi a tabulka odvodnění](../img/42-drainage.png)

## Co je vidět

Příkopy, žlaby, mříže a čela vyústění jsou vidět vždy. Co leží v zemi, je vidět, když je v panelu vrstev zapnutá vrstva
**Odvodnění**, nebo v zobrazení **Rentgen**: trubky modře, trativody zeleně, šachty šedě a bílé šipky ve směru toku. Kreslení
vrstvu zapne. Uvnitř vlaku se nekreslí. Příčný řez ukazuje každý příkop, rýhu, trubku a šachtu ve svém staničení.

## Úpravy

Klikněte na trubku, příkop nebo šachtu ve 3D pohledu, nebo na řádek v tabulce. Inspektor ukáže výšky, sklon a hloubku a dovolí
změnit název, díl s jeho rozměry, místo a způsob, jak jsou výšky zadány:

- **Nadmořská výška**: výška sama.
- **Nad výškou koleje**: řídí se kolejí. Hodnota pod kolejí je záporná.
- **Nade dnem příkopu v řezu**: řídí se příkopem koridoru.
- **Nad terénem**, u vrchu šachty: poklop zůstává v úrovni terénu.

Trubka může končit výš než dno šachty, to je její **Výška nade dnem**. Při psaní ukazují výsledek náhled i hodnoty. **Použít**
provede změnu v jednom kroku. **Smazat** u šachty mezi dvěma trubkami je spojí v jednu. Trubka nemá mezi dvěma šachtami roh,
takže když šachta stála v rohu, spojená trubka to místo opustí a stavový řádek to řekne. Příkop ve volném terénu si roh nechá.

**Druh** změní bod na jiný: voda v nejnižším místě zmizí, když se ze spoje stane vpust nebo vyústění. **Vedení** nechá
trubku mezi dvěma body jedné koleje běžet podél koleje místo přímo.

## Tabulka a co našly kontroly

**Tabulka odvodnění** vypíše trubky a příkopy s výškou obou konců, délkou, sklonem a dílem a body s jejich vrchem, dnem a
hloubkou. Řádky jsou pod nadpisy podle druhu a dílu. Pomlčka znamená, že hodnota není známa, například bez koridoru nebo bez terénu. **Kopírovat jako tabulku** vloží oba
seznamy do schránky pro tabulkový program.

Pod tabulkou je, co našly kontroly:

- voda, která nemá kam odtéct, nebo která teče v kruhu;
- trubka nebo příkop, který ve směru toku stoupá, a nejnižší místo, kde stojí voda;
- trubka nebo šachta, která vystupuje z terénu;
- příkop nebo trubka, kterou protíná most, tunel nebo opěrná zeď;
- bod, který ztratil svou kolej, a příkop, jehož koridor není sestaven.

**Spustit kontroly** má totéž pod názvem **Síť odvodnění** (viz [Kontroly](17-checks.md)). Žádná z nich nepotřebuje
balíček pravidel.

Rozměry vestavěných dílů jsou příklady. Výkaz množství, listy, soubor IFC ani soubor glTF odvodnění zatím nemají. Oba exporty
to řeknou a vyjmenují, co vynechaly.

---

Předchozí: [Průvodce](41-walkthrough.md) · [Obsah](index.md)
