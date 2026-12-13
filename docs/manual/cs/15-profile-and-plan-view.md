# 15. Editor podélného profilu a půdorysný pohled

[Obsah](index.md) · [English](../en/15-profile-and-plan-view.md)

Když je návrh v režimu úprav ([kapitola 12](12-editing-an-alignment.md)), karta Profil pod 3D pohledem se
stane editorem jeho výškového řešení a pod profilem se objeví pruh pásů s prvky návrhu. **Půdorysný pohled**
ukazuje týž návrh shora, se severem nahoře, jako výkres půdorysu.

## Profil v režimu úprav

Vstup do režimu úprav otevře kartu Profil a zvětší její výšku. Profil pak ukazuje:

- kulatý úchyt u každého výškového bodu vrcholu (VPI), v jeho staničení a výšce;
- sklonové čáry mezi VPI, tenké a čárkované;
- krátkou značku tam, kde každý výškový oblouk začíná a končí.

Po opuštění režimu úprav se karta vrátí na obvyklou výšku a profil se chová jako dříve.

## Tažení VPI

- Stiskněte úchyt VPI a pohybujte ukazatelem. VPI sleduje ukazatel ve staničení i ve výšce a **stínová čára**
  ukazuje profil, jaký by návrh měl.
- Údaj v pravém dolním rohu profilu ukazuje sklon do VPI (**in**), sklon z něj (**out**), délku jeho
  výškového oblouku a **Δ**, o kolik se VPI posunul nahoru nebo dolů.
- Podržte **Shift**, aby zůstalo staničení a VPI se pohyboval jen nahoru a dolů. Podržte **Ctrl**, aby
  zůstala výška a VPI se pohyboval jen podél trati.
- Uvolněním tlačítka úpravu odešlete. Profil a pásy se překreslí, jakmile ji backend uloží.
- Klávesou **Esc** během tažení tažení zrušíte. Nic se neodešle.

Pokud by úprava byla odmítnuta, například proto, že by se dva výškové oblouky překrývaly, stínová čára
zoranžoví a údaj místo hodnot ukáže důvod jednou větou. Uvolnění pak nic nezmění a táž věta se objeví také ve
stavovém řádku.

## Poloměr výškového oblouku

Podržte **Alt** a táhněte VPI do strany, abyste změnili poloměr jeho výškového oblouku. Pohyb ukazatele od
VPI oblouk prodlouží, pohyb k němu jej zkrátí; údaj ukazuje požadovaný poloměr. Poloměr lze také zapsat
v Inspectoru.

## Přidání a odebrání VPI

- **Ctrl+klik** na čárkovanou sklonovou čáru tam vloží VPI, přímo na čáru, takže profil si tvar zachová,
  dokud jím nepohnete.
- Klepnutím VPI vyberete a klávesou **Delete** jej odeberete. První a poslední VPI odebrat nelze.

## Pásy

Pásy pod profilem sdílejí jeho staničení: dané staničení je v profilu i v každém pásu na stejném místě. Shora:

| Pás | Ukazuje |
|---|---|
| Staničení | Popis každých 100 m, s vyznačenými kilometry |
| Směrové poměry | Diagram křivosti: přímé na ose, levé oblouky nad ní, pravé pod ní, s R a A |
| Sklony | Každý sklon v promile s jeho délkou a poloměr každého výškového oblouku |
| Převýšení | Diagram převýšení, s převýšením v milimetrech tam, kde je stálé |
| Výšky | Výšku návrhu u každé značky a výšku terénu pod ní, nebo pomlčku, kde terén chybí |
| Kilometráž | Skoky ve staničení, jako staničení na obou stranách |
| Objekty | Každý most, tunel, propustek a zeď jako pruh přes svůj úsek, s druhem objektu (viz [Objekty](19-structures.md)) |
| Rychlosti | Dovolenou rychlost každého stupně návrhu převýšení a traťovou rychlost (viz [Pás Speeds v profilu](05-kinematic-playback.md#pás-speeds-v-profilu)) |

Tlačítkem **Bands** nad profilem každý pás zobrazíte nebo skryjete. Volba se zachová i pro příští spuštění.
Kdyby se popisy překrývaly, vynechají se nejdřív ty méně důležité: popis po 100 m před popisem po 500 m a ten
před kilometrem. Přiblížením profilu uvidíte všechny. Písmo nikdy není menší než ostatní text aplikace.

## Půdorysný pohled

Na kartě **Construct** pásu karet stiskněte **Plan view**. Z 3D pohledu se stane výkres půdorysu, viděný
kolmo shora:

- Sever je nahoře. Tlačítka **↺** a **↻** pod severkou otáčejí výkresem vždy o čtvrt otáčky a **N** vrátí
  sever nahoru. Jinými úhly výkres otočit nelze.
- Výkresem posunete tažením prostředním tlačítkem myši, nebo tažením levým tlačítkem při podržené klávese
  **Mezerník**. V půdorysu Mezerník jízdu nespouští ani nezastavuje; použijte tlačítko přehrávání na
  časové ose.
- Kolečko myši přibližuje a oddaluje kolem bodu pod ukazatelem.
- Trať je nakreslena osou a obrysem pláně. Značky jsou každých 100 m, při oddálení každých 500 m nebo každý
  kilometr, a staničení je popsáno každých 500 m nebo každý kilometr.
- Každý oblouk má značky ZP, ZO, KO a KP (TS, SC, CS a ST) a popis s poloměrem a délkami přechodnic.
  V levém dolním rohu je měřítko a v pravém horním severka.

V režimu úprav fungují úchyty PI z [kapitoly 12](12-editing-an-alignment.md) v půdorysu stejně jako ve 3D:
tažení odešle tutéž úpravu. Do 3D se vrátíte volbou jiné kamery: **Orbit**, **Wayside** nebo **Cab** na
kartě **Home**. Výběr i kurzor staničení zůstanou zachovány.

## Sdílený kurzor

Pohybujte ukazatelem nad tratí v půdorysu a profil vyznačí totéž staničení. Pohybujte jím nad profilem
a půdorys vyznačí totéž staničení na trati.

## Zpět a znovu

Tažení VPI, vložení nebo odebrání VPI a nový poloměr výškového oblouku jsou každé jeden krok historie
projektu. Zpět a znovu vrátí profil i pásy přesně do předchozího stavu.

## Omezení této verze

- Půdorysný pohled nemá vlastní klávesovou zkratku. Použijte pás karet a tlačítka pod severkou.
- V půdorysu je 3D koridor skrytý a trať je místo něj nakreslena čarami.
- Pás Výšky ukazuje výšky terénu jen tam, kde má projekt terén.

---

Předchozí: [Historie, varianty a stavební etapy](14-history-and-variants.md) · [Obsah](index.md) · Další:
[Souběžné koleje](16-parallel-tracks.md)
