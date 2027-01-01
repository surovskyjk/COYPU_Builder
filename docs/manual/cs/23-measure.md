# 23. Měření

[Obsah](index.md) · [English](../en/23-measure.md)

Nástrojem **Měření** změříte vzdálenosti, lomené čáry, plochy a polohu bodu vůči návrhu, ve 3D pohledu i v
půdorysu. Každou hodnotu počítá backend v plné přesnosti: staničení, odsazení a výška nad temenem kolejnice se
vztahují ke koleji návrhu i s jejím převýšením a délky se udávají na milimetry. Měření v projektu nic nemění a
výsledky se do něj neukládají.

## Spuštění nástroje

Stiskněte `M` nebo **Změřit** (Measure) na kartě **Model** nebo **Kontrola** (Review). Ve volném rohu 3D pohledu se otevře
panel a stavový řádek napoví, kam kliknout. Dalším stisknutím **Změřit** nebo dvojím stisknutím `Esc` nástroj
opustíte. Klávesa `M` funguje všude tam, kde zkratky pro soubory (viz [Klávesnice](11-keyboard.md)).

## Čtyři režimy

| Režim | Na co kliknete | Co zjistíte |
|---|---|---|
| **Vzdálenost** | dva body | délku, vodorovnou délku, výškový rozdíl a sklon (‰) |
| **Lomená čára** | lomenou čáru; `Enter` nebo dvojklik ji ukončí | délku a vodorovnou délku všech jejích stran |
| **Plocha** | rohy mnohoúhelníku; `Enter` nebo dvojklik ho uzavře | vodorovnou plochu (m²) a obvod |
| **Odsazení** | jeden bod | jeho staničení, odsazení od osy návrhu a výšku nad temenem kolejnice s uvážením převýšení |

**Odsazení** se měří k návrhu zvolenému v seznamu **Návrh** na panelu; při spuštění nástroje je zvolen vybraný
návrh. V ostatních režimech se staničení, odsazení a výška každého bodu určí na nejbližším návrhu do 20 m, pokud
nějaký je.

Při pohybu ukazatele ho sleduje křížek, čára spojuje dosud umístěné body s bodem pod ukazatelem a karta vedle
ukazatele ukazuje průběžnou hodnotu: odpověď backendu pro tento bod, zhruba třicetkrát za sekundu nebo častěji.
Nadpis karty uvádí, k čemu se bod přichytil.

## Přichytávání

Zaškrtávacími políčky na panelu zvolíte, k čemu se bod pod ukazatelem přichytí, v tomto pořadí:

1. **Připojení**: bod připojení umístěného objektu do 0,5 m.
2. **Konce**: začátek nebo konec mostu, tunelu, propustku či zdi do 3 m. Bod leží na ose návrhu na
   temeni kolejnice v tom staničení.
3. **Kolej**: nejbližší kolej do 20 m. Staničení se zaokrouhlí na **Krok [m]** (při 0 se nezaokrouhluje); s
   volbou **Osa** se bod přesune na osu, tedy na odsazení 0.

Bod, který se k ničemu nepřichytí, zůstane tam, kde je ukazatel. **Výška** určuje výšku přichyceného bodu:
výšku ukazatele, temeno kolejnice (v rovině koleje s převýšením), pláň nebo terén. Kde tato výška není k dispozici,
například kde bod nepokrývá žádný terén, zůstane výška ukazatele a karta uvede důvod.

Poloha ukazatele se určuje na vodorovné rovině ve výšce středu pohledu kamery, který ve 3D pohledu obvykle leží
na koleji.

## Zadání délky nebo úhlu

Když už je první bod umístěný, můžete v režimech **Vzdálenost**, **Lomená čára** a **Plocha** napsat číslo:
délku další strany (vodorovně, v metrech). `Tab` přepíná na úhel (ve stupních po směru hodinových ručiček od
severu) a zpět. Další bod leží v této délce ve směru ukazatele nebo ve směru zadaného úhlu, ve výšce posledního
bodu; zadáte-li jen úhel, leží v tomto směru ve vzdálenosti ukazatele. `Enter` bod potvrdí. `Backspace` smaže
poslední napsaný znak, potom poslední bod.

## Výsledky

Každé dokončené měření přibude na panel, nejnovější nahoře, s hlavní hodnotou v nadpisu a se staničením,
odsazením a výškou jeho bodů na návrhu. **Kopírovat** zkopíruje jeden výsledek jako text, **Kopírovat vše**
všechny a **Vymazat** je smaže. Výsledky zůstanou, dokud je nesmažete nebo neotevřete jiný projekt.

## Klávesy

| Klávesa | Co dělá |
|---|---|
| `M` | Spustí nebo ukončí nástroj měření |
| `Enter` | Ukončí lomenou čáru nebo uzavře plochu; s napsanou hodnotou potvrdí další bod |
| Dvojklik | Ukončí lomenou čáru nebo uzavře plochu |
| `Backspace` | Smaže poslední napsaný znak, potom poslední bod |
| `Tab` | Přepíná mezi napsanou délkou a napsaným úhlem |
| `Esc` | Zruší rozpracované měření; druhé `Esc` nástroj opustí |

---

Předchozí: [Příčné řezy a zemní práce](22-sections-and-earthworks.md) · [Obsah](index.md) · Další: [Výkaz výměr a
náklady](24-quantities-and-cost.md)
