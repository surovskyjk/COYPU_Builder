# 15. Editor podélného profilu a půdorysný pohled

[Obsah](index.md) · [English](../en/15-profile-and-plan-view.md)

Když je návrh v režimu úprav ([kapitola 12](12-editing-an-alignment.md)), karta **Podélný profil** (Profile) pod
3D pohledem se stane editorem jeho výškového řešení a pod profilem se objeví pásy s prvky návrhu. **Půdorysný
pohled** ukazuje týž návrh shora, se severem nahoře, jako výkres situace.

## Profil v režimu úprav

Při vstupu do režimu úprav se karta **Podélný profil** otevře a zvětší se její výška. Profil pak ukazuje:

- kulatý úchyt u každého lomu nivelety (VPI), v jeho staničení a výšce;
- tečny nivelety mezi VPI, tenké a čárkované;
- krátkou značku tam, kde každý výškový oblouk začíná a končí.

Po opuštění režimu úprav se karta vrátí na obvyklou výšku a profil znovu slouží jen k prohlížení.

## Tažení VPI

- Stiskněte úchyt VPI a pohybujte ukazatelem. VPI sleduje ukazatel ve staničení i ve výšce a **náhledová čára**
  ukazuje, jaký by byl profil po úpravě.
- Údaj v pravém dolním rohu profilu ukazuje sklon před VPI (**před**), sklon za ním (**za**), délku jeho
  výškového oblouku a **Δ**, o kolik se VPI posunul nahoru nebo dolů.
- Podržíte-li `Shift`, staničení se nemění a VPI se pohybuje jen nahoru a dolů. Podržíte-li `Ctrl`, nemění se
  výška a VPI se pohybuje jen podél trati.
- Uvolněním tlačítka úpravu odešlete. Profil a pásy se překreslí, jakmile ji backend uloží.
- Klávesou `Esc` tažení zrušíte. Nic se neodešle.

Pokud úprava není možná, například proto, že by se dva výškové oblouky překrývaly, náhledová čára zoranžoví a
údaj místo hodnot ukáže důvod jednou větou. Po uvolnění tlačítka se pak nic nezmění a táž věta se objeví i ve
stavovém řádku.

## Poloměr výškového oblouku

Poloměr výškového oblouku změníte tak, že podržíte `Alt` a táhnete VPI do strany. Pohyb ukazatele od
VPI oblouk prodlouží, pohyb k němu jej zkrátí; údaj ukazuje požadovaný poloměr. Poloměr lze také zapsat
v Inspektoru.

## Přidání a odebrání VPI

- `Ctrl`+klik na čárkovanou tečnu nivelety vloží v tom místě VPI. Leží přímo na tečně, takže profil si zachová
  tvar, dokud VPI neposunete.
- Kliknutím VPI vyberete a klávesou `Delete` ho odeberete. První a poslední VPI odebrat nelze.

## Pásy

Pásy sdílejí staničení profilu: dané staničení je v profilu i v každém pásu na stejném místě. Směrové poměry jsou
nad profilem, ostatní pod ním, a v levém sloupci mají název a jednotku:

| Pás | Ukazuje |
|---|---|
| Staničení | Popis každých 100 m s vyznačenými kilometry |
| Směrové poměry | Diagram křivosti nad profilem: přímé na čáře, pravé oblouky nad ní, levé pod ní, s R |
| Sklony | Každý sklon v promile s jeho délkou a poloměr každého výškového oblouku |
| Převýšení | Diagram převýšení, s převýšením v milimetrech tam, kde je stálé |
| Výšky | Výšku návrhu u každé značky a výšku terénu pod ní, nebo pomlčku, kde terén chybí |
| Kilometráž | Skoky ve staničení, jako staničení na obou stranách |
| Stavební objekty | Každý most, tunel, propustek a zeď jako pruh přes svůj úsek, s druhem objektu (viz [Stavební objekty](19-structures.md)) |
| Rychlosti | Dovolenou rychlost každého stupně návrhu převýšení a traťovou rychlost (viz [Pás Rychlosti v profilu](05-kinematic-playback.md#pás-rychlosti-v-profilu)) |

Tlačítkem **Pásma ▾** v řádku karet každý pás zobrazíte nebo skryjete. Volba se zachová i pro příští spuštění.
Dokud si nevyberete, jsou v režimu úprav vidět všechny pásy kromě staničení a jinak jen směrové poměry. Kdyby
se popisy překrývaly, vynechají se nejdřív ty méně důležité: nejprve popisy po 100 m, pak po 500 m a nakonec
kilometry. Přiblížením profilu uvidíte všechny. Písmo nikdy není menší než ostatní text aplikace.

## Půdorysný pohled

Na kartě **Osa a výhybky** (Track and junctions) pásu karet stiskněte **Půdorys**. Místo 3D pohledu se ukáže situace, tedy pohled
kolmo shora:

- Sever je nahoře. Tlačítka **↺** a **↻** pod severkou otáčejí pohledem vždy o čtvrt otáčky a **N** vrátí sever
  nahoru. O jiný úhel pohled otočit nelze.
- Půdorys posouváte tažením prostředním tlačítkem myši nebo tažením levým tlačítkem při stisknutém mezerníku. V
  půdorysu proto mezerník jízdu nespouští ani nezastavuje; použijte tlačítko přehrávání na kartě **Jízda**.
- Kolečko myši přibližuje a oddaluje kolem bodu pod ukazatelem.
- Trať je nakreslena osou a obrysem pláně. Značky staničení jsou každých 100 m, při oddálení každých 500 m nebo
  každý kilometr, a staničení je popsáno každých 500 m nebo každý kilometr.
- Každý oblouk má značky ZP, ZO, KO a KP (TS, SC, CS a ST) a popis s poloměrem a délkami přechodnic.
  V levém dolním rohu je měřítko a v pravém horním severka.

V režimu úprav fungují úchyty PI z [kapitoly 12](12-editing-an-alignment.md) v půdorysu stejně jako ve 3D:
tažení odešle tutéž úpravu. Do 3D se vrátíte volbou jiné kamery: **Volně**, **Od trati** nebo **Z kabiny** nad
pohledem. Výběr i kurzor staničení zůstanou zachovány.

## Sdílený kurzor

Pohybujte ukazatelem nad tratí v půdorysu a profil vyznačí totéž staničení. Pohybujte jím nad profilem
a půdorys vyznačí totéž staničení na trati.

## Zpět a znovu

Tažení VPI, vložení nebo odebrání VPI i nový poloměr výškového oblouku jsou vždy jeden krok historie projektu.
Zpět a znovu vrátí profil i pásy přesně do předchozího stavu.

## Omezení této verze

- Půdorysný pohled nemá vlastní klávesovou zkratku. Použijte pás karet a tlačítka pod severkou.
- V půdorysu je 3D koridor skrytý; trať je místo něj nakreslena čarami.
- Pás Výšky ukazuje výšky terénu jen tam, kde má projekt terén.

---

Předchozí: [Historie, varianty a stavební etapy](14-history-and-variants.md) · [Obsah](index.md) · Další:
[Souběžné koleje](16-parallel-tracks.md)
