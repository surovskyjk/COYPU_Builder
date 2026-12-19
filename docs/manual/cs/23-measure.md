# 23. Měření

[Obsah](index.md) · [English](../en/23-measure.md)

Nástroj měření odečítá vzdálenosti, lomené čáry, plochy a polohu bodu vůči návrhu, ve 3D pohledu i v půdorysu.
Každou hodnotu počítá backend v plné přesnosti: staničení, odsun a výška nad temenem kolejnice se odečítají na
koleji návrhu i s převýšením a délky se udávají na milimetry. Měření v projektu nic nemění a výsledky se s ním
neukládají.

## Spuštění nástroje

Stiskněte **M** nebo **Measure** (měření) na kartě **Review**. Ve volném rohu 3D pohledu se otevře panel a
stavový řádek řekne, kam klepnout. Dalším stiskem **Measure** nebo dvojím Esc nástroj opustíte. Klávesa M funguje
všude tam, kde zkratky souborů (viz [Klávesnice](11-keyboard.md)).

## Čtyři režimy

| Režim | Na co klepnete | Co dostanete |
|---|---|---|
| **Distance** (vzdálenost) | dva body | délku, vodorovnou délku, převýšení a sklon (‰) |
| **Path** (lomená čára) | lomenou čáru; Enter nebo dvojklik ji ukončí | délku a vodorovnou délku všech jejích stran |
| **Area** (plocha) | rohy mnohoúhelníku; Enter nebo dvojklik jej uzavře | vodorovnou plochu (m²) a obvod |
| **Offset** (poloha) | jeden bod | jeho staničení, odsun od osy návrhu a výšku nad temenem kolejnice i s tamním převýšením |

Offset odečítá bod na návrhu zvoleném v seznamu **Design** na panelu; při spuštění nástroje je zvolen vybraný
návrh. V ostatních režimech se každý bod odečítá na nejbližším návrhu do 20 m, pokud nějaký je.

Při pohybu ukazatele jej sleduje křížek, čára spojuje dosud umístěné body s bodem pod ukazatelem a karta vedle
ukazatele ukazuje průběžnou hodnotu: odpověď backendu pro tento bod, zhruba třicetkrát za sekundu nebo častěji.
Nadpis karty říká, k čemu se bod přichytil.

## Přichytávání

Políčka na panelu volí, k čemu se bod pod ukazatelem přichytí, v tomto pořadí:

1. **Attach** (připojovací bod): připojovací bod umístěného objektu do 0,5 m.
2. **Ends** (konce): začátek nebo konec mostu, tunelu, propustku či zdi do 3 m. Bod leží na ose návrhu na
   temeni kolejnice v tom staničení.
3. **Track** (kolej): nejbližší kolej do 20 m. Staničení se zaokrouhlí na **Step** (krok; 0 je ponechá); s
   **Axis** (osa) se bod přesune na osu, odsun 0.

Bod, který se k ničemu nepřichytí, zůstane tam, kde je ukazatel. **Height** (výška) volí výšku přichyceného bodu:
výšku ukazatele, temeno kolejnice (v rovině koleje s převýšením), pláň nebo terén. Kde tato výška není k dispozici,
například kde bod nepokrývá žádný terén, zůstane výška ukazatele a karta řekne proč.

Ukazatel se odečítá na vodorovné rovině ve výšce středu pohledu kamery, který ve 3D pohledu obvykle leží na
koleji.

## Zadání délky nebo úhlu

S umístěným bodem můžete v režimech Distance, Path a Area napsat číslo: délku další strany (vodorovně, v metrech).
Tab přepíná na úhel (ve stupních po směru hodinových ručiček od severu) a zpět. Další bod leží v této délce ve
směru ukazatele nebo ve směru zadaného úhlu, ve výšce posledního bodu; se samotným úhlem leží ve vzdálenosti
ukazatele v tom směru. Enter bod převezme. Backspace smaže poslední napsaný znak, potom poslední bod.

## Výsledky

Každé dokončené měření přibude na panel, nejnovější nahoře, s hlavní hodnotou v nadpisu a se staničením, odsunem
a výškou jeho bodů na návrhu. **Copy** zkopíruje jeden výsledek jako text, **Copy all** všechny a **Clear** je
smaže. Výsledky zůstanou, dokud je nesmažete nebo neotevřete jiný projekt.

## Klávesy

| Klávesa | Co dělá |
|---|---|
| M | Spustí nebo ukončí nástroj měření |
| Enter | Ukončí lomenou čáru nebo uzavře plochu; s napsanou hodnotou převezme ten bod |
| Dvojklik | Ukončí lomenou čáru nebo uzavře plochu |
| Backspace | Smaže poslední napsaný znak, potom poslední bod |
| Tab | Přepíná mezi napsanou délkou a napsaným úhlem |
| Esc | Zruší rozpracované měření; druhé Esc nástroj opustí |

---

Předchozí: [Příčné řezy a zemní práce](22-sections-and-earthworks.md) · [Obsah](index.md) · Další: [Výkaz výměr a
náklady](24-quantities-and-cost.md)
