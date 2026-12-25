# 27. Připomínky k revizi

[Obsah](index.md) · [English](../en/27-review-topics.md)

Připomínka k revizi je poznámka k návrhu uložená v projektu: název, stav, kdo se na ni má podívat,
objekty, kterých se týká, pohled, ve kterém vznikla, i s jeho obrázkem, a komentáře. S jinými
nástroji BIM se připomínky vyměňují jako soubory BCF, takže posuzovatel, který pracuje v jiném programu, je může
přečíst, odpovědět na ně a poslat je zpět. Připomínky nepatří k variantě: všechny varianty ukazují tytéž
připomínky.

## Skupina Připomínky

Karta **Kontrola** (Review) má za skupinou **Kontroly** skupinu **Připomínky**:

| Tlačítko | Co dělá |
|---|---|
| **Přidat připomínku** | Uloží současný pohled a otevře malý dialog pro novou připomínku. |
| **Připomínky** | Otevře nebo zavře panel připomínek. Číslo na tlačítku je počet otevřených připomínek. |
| **Importovat BCF…** | Načte soubor BCF do projektu. |
| **Exportovat BCF…** | Zapíše připomínky, případně i otevřené vady z kontrol, do souboru BCF. Během exportu tlačítko ukazuje jeho postup; dalším stisknutím export zrušíte. |

## Přidání připomínky

Vyberte objekt, kterého se připomínka týká, nastavte pohled tak, aby ukazoval, co máte na mysli, a stiskněte
**Přidat připomínku**. Uloží se pohled v tu chvíli: kamera 3D pohledu, nebo půdorysu, je-li zobrazen (pravoúhlá
kamera), a obrázek pohledu široký nejvýše 1920 pixelů. Dialog obrázek ukáže a zeptá se na:

- **název** (povinný);
- **typ** (*Problém*, *Požadavek*, *Komentář*, *Kolize*, *Poznámka*) a **prioritu** (*Nízká*, *Běžná*, *Vysoká*,
  *Kritická*);
- **štítky** oddělené čárkami;
- **popis**, **řešitele** a **termín**, zapsaný jako rok-měsíc-den, například 2027-03-31;
- **vaše jméno**, které bude u každé připomínky a každého komentáře, které napíšete. Uloží se pro příště. Bez
  jména je u vašich připomínek „unknown“.

Volba *Připojit výběr (… objektů)* přidá vybrané objekty do připomínky jako její prvky; když ji zrušíte, nepřidá
se žádný. **Přidat připomínku** připomínku uloží i s obrázkem. Jedno `Ctrl+Z` ji zase odebere.

## Panel připomínek

**Připomínky** otevře panel pod **Inspektorem** (Inspector); ve stylu **Sandbox** plave vlevo od Inspektoru.
Horní část vypisuje připomínky od nejnovější. Každý řádek má tečku v barvě stavu, název, počet komentářů, typ,
prioritu a datum poslední změny. Seznamy nad ním omezí výpis na jeden stav nebo jeden štítek a pole vedle nich
najde část názvu. Připomínky smažete tak, že vyberete řádky a stisknete **Smazat** (`Delete`); jedno `Ctrl+Z` je
vrátí.

Kliknutím na řádek nebo klávesou `Enter` na něm připomínku otevřete pod seznamem:

- **Údaje.** Název, typ, stav, prioritu, štítky, řešitele, termín a popis upravíte přímo na místě. Úprava se
  uloží, když stisknete `Enter` nebo pole opustíte, a každá uložená úprava je jeden krok historie, takže ji `Ctrl+Z`
  vrátí. Řešitele nebo termín odstraníte vymazáním pole.
- **Prvky.** Objekty, kterých se připomínka týká. Kliknutím objekt vyberete a pohled k němu přeletí. Prvek,
  který je v souboru BCF, ale v projektu není, je šedý a ukazuje své IFC GlobalId; jeho nápověda uvádí, že v
  projektu nebyl nalezen.
- **Ukázat vadu**. Toto tlačítko má připomínka, která vznikla z vady nalezené kontrolami: otevře seznam vad a
  danou vadu v něm vybere.
- **Uložené pohledy.** Obrázek každého pohledu uloženého v připomínce. Kliknutím na něj do pohledu přejdete (viz
  níže).
- **Komentáře.** Komentáře v pořadí, v jakém vznikly, každý s autorem a časem. Komentář napsaný i s pohledem má
  tlačítko **Jeho pohled**, které do pohledu přejde.
- **Přidat komentář**. Napište text do pole a stiskněte **Přidat komentář** nebo `Ctrl+Enter`. Je-li
  zaškrtnuto **Se současným pohledem**, přidá se ke komentáři současná kamera a její
  obrázek jako pohled.

## Přechod do pohledu

Po kliknutí na uložený pohled se nastaví jeho kamera: perspektivní ve 3D pohledu, na původním místě a ve stejném
směru, pravoúhlá v půdorysu, se stejným středem a měřítkem. První objekt pohledu se vybere a v rohu se zobrazí
obrázek připomínky, abyste ho mohli porovnat se současným stavem projektu. Klávesou `Esc` se vrátíte k
předchozímu pohledu a obrázek se zavře.

Kamera **Orbit** ve 3D pohledu se nenaklání do strany a nedívá se zdola nad horizont ani přímo dolů, takže se
takový pohled z jiného programu ukáže jen přibližně.

## Klávesnice

Panel je oblast fokusu (viz [Klávesnice](11-keyboard.md)): `Tab` a `Shift+Tab` přecházejí mezi seznamem, poli a
polem komentáře. `Enter` na řádku připomínku otevře, `Ctrl+Enter` v poli komentáře komentář odešle a `Esc` vrátí
fokus tam, kde byl před vstupem do panelu.

## Import souboru BCF

**Importovat BCF…** načte soubor `.bcf` nebo `.bcfzip` ve verzi BCF 3.0. Import je jeden krok historie: jedno
`Ctrl+Z` ho vrátí celý. Stavový řádek pak uvede, kolik připomínek přibylo, kolik se aktualizovalo a kolik
zůstalo beze změny a kolik komentářů a pohledů přibylo. Připomínka, kterou projekt už má, se aktualizuje, je-li
kopie v souboru novější, a komentáře a pohledy se přidávají, nikdy neodebírají. Prvky se k objektům projektu
přiřazují podle IFC GlobalId, stejného, jaké zapisuje export IFC; stavový řádek uvede i počet těch, které
žádnému objektu neodpovídají. Obrázek, který není souborem PNG do 15 MiB, se vynechá a stavový řádek uvede,
kolik jich bylo.

## Export souboru BCF

**Exportovat BCF…** otevře dialog:

- *Všechny připomínky*, nebo *Vybrané připomínky*, tedy řádky vybrané v panelu;
- **Včetně otevřených vad z kontrol**: každá vada z posledního běhu kontrol, která není přijatá, se zapíše jako
  samostatná připomínka s pohledem na její staničení. Táž vada dostane vždy tutéž připomínku, takže se k ní
  odpověď posuzovatele přiřadí;
- soubor, napsaný nebo vybraný tlačítkem **Procházet…**. Existující soubor se nahradí, jen když to
  potvrdíte.

Export běží na pozadí; tlačítko **Exportovat BCF…** ukazuje jeho postup a stisknutím ho zrušíte. Zrušený export
nezanechá žádný soubor. Soubor je ve verzi BCF 3.0. Polohy se zapisují v souřadnicovém systému projektu, takže
kamery budou na správném místě v každém programu, který načte export IFC téhož projektu.

## Obrázky

Obrázek připomínky je soubor PNG s pohledem, široký nejvýše 1920 pixelů. Obrázek větší než 15 MiB se neodešle a
stavový řádek to oznámí. Každý obrázek se v projektu ukládá jen jednou, i když ho ukazuje několik připomínek.

---

Předchozí: [IFC](26-ifc.md) · [Obsah](index.md) · Další: [Prezentace a výstupy](28-presentation-and-output.md)
