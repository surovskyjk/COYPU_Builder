# 27. Připomínky k revizi

[Obsah](index.md) · [English](../en/27-review-topics.md)

Připomínka k revizi (review topic) je poznámka k návrhu uložená v projektu: název, stav, kdo se na ni má podívat,
objekty, kterých se týká, pohled, ve kterém vznikla, s obrázkem tohoto pohledu, a vlákno komentářů. S jinými
nástroji BIM se připomínky vyměňují jako soubory BCF, takže posuzovatel, který pracuje v jiném programu, je může
přečíst, odpovědět na ně a poslat je zpět. Připomínky nepatří k variantě: všechny varianty ukazují tytéž
připomínky.

## Skupina Topics

Karta **Review** má za skupinou **Checks** (kontroly) skupinu **Topics** (připomínky):

| Tlačítko | Co dělá |
|---|---|
| **Add topic** (přidat připomínku) | Zachytí současný pohled a otevře malý dialog pro novou připomínku. |
| **Topics** (připomínky) | Otevře nebo zavře panel připomínek. Číslo na tlačítku je počet otevřených připomínek. |
| **Import BCF…** | Načte soubor BCF do projektu. |
| **Export BCF…** | Zapíše připomínky, případně i otevřená zjištění kontrol, do souboru BCF. Během exportu tlačítko ukazuje jeho postup a stisk jej zruší. |

## Přidání připomínky

Vyberte objekt, kterého se připomínka týká, nastavte pohled tak, aby ukazoval, co máte na mysli, a stiskněte
**Add topic**. Pohled se zachytí v tu chvíli: kamera 3D pohledu, nebo půdorysu, je-li zobrazen půdorys
(ortogonální kamera), a obrázek pohledu široký nejvýše 1920 pixelů. Dialog obrázek ukáže a zeptá se na:

- **název** (povinný);
- **typ** (Issue – problém, Request – požadavek, Comment – komentář, Clash – kolize, Remark – poznámka) a
  **prioritu** (Low – nízká, Normal – běžná, High – vysoká, Critical – kritická);
- **štítky** oddělené čárkami;
- **popis**, **řešitele** a **termín**, zapsaný jako rok-měsíc-den, například 2027-03-31;
- **vaše jméno**, které ponese každá připomínka a každý komentář, které napíšete. Pamatuje se pro příště. Bez
  jména nesou vaše připomínky „unknown“.

**Attach the selection** (připojit výběr) přidá vybraný objekt do připomínky jako její komponentu; když volbu
zrušíte, nepřidá se žádný. **Add topic** připomínku odešle i s obrázkem. Jedno **Ctrl+Z** ji opět odstraní.

## Panel připomínek

**Topics** otevře panel pod **Inspectorem**; ve stylu Sandbox plave vlevo od Inspectoru. Horní část vypisuje
připomínky od nejnovější. Každý řádek má tečku v barvě stavu, název, počet komentářů, typ, prioritu a datum
poslední změny. Seznamy nad ním omezí výpis na jeden stav nebo jeden štítek a pole vedle nich najde část názvu.
Připomínky smažete tak, že vyberete řádky a stisknete **Delete**; jedno Ctrl+Z je vrátí.

Klepnutím na řádek nebo klávesou **Enter** na něm se připomínka otevře pod seznamem:

- **Pole.** Název, typ, stav, prioritu, štítky, řešitele, termín a popis upravíte přímo na místě. Úprava se
  uloží, když stisknete Enter nebo pole opustíte, a každá uložená úprava je jeden krok historie, takže ji Ctrl+Z
  vrátí. Vymazáním řešitele nebo termínu je odstraníte.
- **Komponenty.** Objekty, kterých se připomínka týká. Klepnutím objekt vyberete a pohled k němu přeletí.
  Komponenta, kterou jmenoval soubor BCF, ale projekt ji nemá, je šedá a ukazuje svůj IFC GlobalId; její popisek
  říká, že žádný objekt projektu tento identifikátor nemá.
- **Show issue** (ukázat zjištění). Připomínka vzniklá ze zjištění kontrol má toto tlačítko: otevře seznam
  zjištění na tomto zjištění.
- **Pohledy.** Obrázek každého pohledu, který připomínka uchovává. Klepnutím na něj přejdete do tohoto pohledu
  (viz níže).
- **Komentáře.** Komentáře v pořadí, v jakém vznikly, každý s autorem a časem. Komentář napsaný i s pohledem má
  tlačítko **Its view** (jeho pohled), které do pohledu přejde.
- **Add comment** (přidat komentář). Napište text do pole a stiskněte **Add comment** nebo **Ctrl+Enter**. Je-li
  zaškrtnuto **With the current view** (se současným pohledem), přidá se ke komentáři současná kamera a její
  obrázek jako pohled.

## Přechod do pohledu

Klepnutí na pohled ukáže jeho kameru: perspektivní kameru ve 3D pohledu, která se postaví tam, kde kamera stála,
a dívá se stejným směrem, ortogonální v půdorysu, se středem pod ní a v jejím měřítku. První objekt pohledu se
vybere a v rohu pohledu se zobrazí obrázek připomínky, abyste jej mohli porovnat s tím, co projekt ukazuje nyní.
Klávesou **Esc** se vrátíte k předchozímu pohledu a obrázek se zavře.

Orbitální kamera 3D pohledu se nenaklání do strany a nedívá se zdola nad horizont ani přímo dolů, takže kamera
z jiného programu, která to dělá, se ukáže tak blízko, jak to orbitální kamera dovolí.

## Klávesnice

Panel je oblast zaměření (viz [Klávesnice](11-keyboard.md)): **Tab** a **Shift+Tab** přecházejí mezi seznamem,
poli a polem komentáře. **Enter** na řádku jej otevře, **Ctrl+Enter** v poli komentáře komentář odešle a **Esc**
vrátí klávesy tam, kde byly, než je panel převzal.

## Import souboru BCF

**Import BCF…** načte soubor `.bcf` nebo `.bcfzip` ve verzi BCF 3.0. Import je jeden krok historie: jedno Ctrl+Z
vrátí celý. Stavový řádek pak řekne, kolik připomínek přibylo, kolik se aktualizovalo a kolik zůstalo beze změny
a kolik komentářů a pohledů přibylo. Připomínka, kterou projekt už má, se aktualizuje, je-li kopie v souboru
novější, a komentáře a pohledy se přidávají, nikdy neodebírají. Komponenty se k objektům projektu přiřazují podle
IFC GlobalId, toho, který zapisuje export IFC; počet těch, které nejmenují žádný objekt projektu, se také ohlásí.
Obrázek, který není souborem PNG o velikosti nejvýše 15 MiB, se vynechá a započítá.

## Export souboru BCF

**Export BCF…** otevře dialog:

- **All topics** (všechny připomínky) nebo **The selected topics** (vybrané připomínky, tedy řádky vybrané v
  panelu);
- **Include open check issues** (včetně otevřených zjištění kontrol): každé zjištění posledního běhu kontrol,
  které není přijaté, se zapíše jako samostatná připomínka s pohledem na jeho staničení. Totéž zjištění dostane
  vždy tutéž připomínku, takže se k ní odpověď posuzovatele vrátí;
- soubor, napsaný nebo vybraný tlačítkem **Browse…** (procházet). Existující soubor se nahradí, jen když to
  potvrdíte.

Export běží na pozadí; tlačítko **Export BCF…** ukazuje jeho postup a stiskem jej zrušíte. Zrušený export
nezanechá žádný soubor. Soubor je ve verzi BCF 3.0. Polohy se zapisují v souřadnicovém systému projektu, takže
kamery padnou na správné místo v každém programu, který čte export IFC téhož projektu.

## Obrázky

Obrázek připomínky je soubor PNG s pohledem, široký nejvýše 1920 pixelů. Obrázek větší než 15 MiB se neodešle a
stavový řádek to oznámí. Obrázky se v projektu ukládají jednou, ať je ukazuje kolik připomínek chce.

---

Předchozí: [Výkaz výměr a náklady](24-quantities-and-cost.md) · [Obsah](index.md) · Další: [Prezentace a
výstupy](28-presentation-and-output.md)
