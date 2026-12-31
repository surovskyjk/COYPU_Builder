# 1. Zprovoznění ze zdrojového kódu

[Obsah](index.md) · [English](../en/01-installation.md)

COYPU Builder zatím nemá instalátor ani zveřejněné vydání (na GitHub Releases není nic ke stažení).
Vývojové sestavení spouštíte z kopie zdrojového kódu. Tato kapitola se drží příkazů ze skriptů, které jsou
součástí repozitáře; všechny jsou určeny pro Windows PowerShell.

Až bude vydán COYPU Launcher, bude možné aplikaci instalovat a aktualizovat i z něj.

## Co budete potřebovat

| Požadavek | Proč |
|---|---|
| Windows s PowerShellem 5.1 nebo novějším | Pomocné skripty `tools\install_godot.ps1` a `tools\run_dev.ps1` jsou skripty pro PowerShell. |
| `git` | Pro získání zdrojového kódu a jeho pozdější aktualizaci. |
| `uv` (nástroj pro projekty v Pythonu) | Vytvoří prostředí Pythonu 3.13 pro backend a backend spouští. Skripty i klient hledají `uv` v proměnné `PATH` a v instalačních složkách nástroje winget. |
| Godot 4.7.2, standardní sestavení | Běží v něm klient. Skript `tools\install_godot.ps1` jej stáhne za vás. |
| Grafická karta a ovladač, na kterých běží vykreslovací režim Forward+ Godotu | Používá jej 3D pohled. |
| Připojení k internetu | Pro první nastavení (balíčky Pythonu, Godot) a později pro online zdroje terénu a leteckých snímků. |

Nejmenší velikost okna, kterou aplikace připustí, je 1280 × 680 pixelů.

Skripty jsou napsány pro Windows. Backend i klient sice obsahují i umístění složek pro Linux uvedená níže,
repozitář však žádný spouštěcí skript pro Linux nedodává.

## Nastavení krok za krokem

1. Získejte zdrojový kód: naklonujte repozitář COYPU Builder příkazem `git clone` do libovolné složky.
   V této příručce se tato složka nazývá `<checkout>`.
2. Nainstalujte `uv`:

   ```powershell
   winget install --id astral-sh.uv -e
   ```

3. Otevřete nové okno PowerShellu, aby znalo nový příkaz `uv`.
4. Přejděte do složky backendu a vytvořte jeho prostředí se všemi doplňky:

   ```powershell
   cd <checkout>\backend
   uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx
   ```

   Vznikne tak složka `<checkout>\backend\.venv`. Každé `--extra` je jeden doplněk:

   | Doplněk | K čemu je potřeba |
   |---|---|
   | `gis` | Terén, snímky a další mapová data, obálka koridoru, služby ČÚZK |
   | `ifc` | Import, export a kontrola souborů IFC |
   | `pdf` | Výkresové listy v PDF |
   | `xlsx` | Sestavy jako sešit Excelu |
   | `mcp` | Server pro asistenty s umělou inteligencí ([kapitola 8](08-command-line-tools.md#server-mcp-pro-asistenty-s-umělou-inteligencí-experimentální)) |

   Bez některého doplňku zbytek aplikace funguje dál a funkce, která jej potřebuje, skončí hlášením.
   **Vždy zadejte celý příkaz.** `uv sync` odstraní každý doplněk, který příkaz neuvádí, takže samotné
   `uv sync --extra gis` by ostatní čtyři odebralo.
5. Stáhněte Godot do složky `<checkout>\tools\godot`:

   ```powershell
   ..\tools\install_godot.ps1
   ```

   Po dokončení skript vypíše `Installed: …` a verzi Godotu. Pokud už Godot ve složce je, skript to oznámí
   a nic nedělá.
6. Ověřte backend (nepovinné):

   ```powershell
   uv run coypu-builder-backend --version
   ```

   Odpoví jedním řádkem:

   ```text
   coypu-builder-backend 0.1.0 (protocol 2)
   ```

## První spuštění

1. Spusťte spouštěcí skript ze složky backendu (nebo `tools\run_dev.ps1` ze složky `<checkout>`):

   ```powershell
   ..\tools\run_dev.ps1
   ```

2. Počkejte na okno. Skript nejprve spustí backend, který nemá vlastní okno (vypíše
   `Starting backend on ws://127.0.0.1:8765, without a window` a cestu k souboru protokolu backendu), počká,
   až bude backend připraven (nejvýše 60 sekund), a pak otevře okno COYPU Builder.
3. Podívejte se na levý konec stavového řádku v dolní části okna. Jakmile je v něm **Připraveno**, je
   aplikace připravena k použití. Panel **Vrstvy** (Layers) zobrazuje nápovědu *Zatím není co ukázat. Otevřete
   jízdu COYPU, nebo importujte terén a snímky tlačítkem Importovat… na kartě Projekt.*
4. Pokračujte [Rychlým startem](02-quick-start.md).

Když zavřete okno COYPU Builder, skript zastaví backend, který spustil, a znovu vypíše cestu k jeho
protokolu. Protokol je ve složce protokolů (viz [Kde jsou uložena nastavení a
data](#kde-jsou-uložena-nastavení-a-data)) a jmenuje se `run_dev-backend-<datum>-<čas>.log`.

### Volby spouštěcího skriptu

| Volba | Význam |
|---|---|
| `-Port <number>` | Místní port backendu. Výchozí hodnota je `8765`. |
| `-NoBackend` | Nespouštět backend; klient se připojí k backendu, který už běží. |
| `-VR` | Spustit v režimu VR ([kapitola 30](30-vr-review.md#když-vr-nezačne)). |
| `-Editor` | Místo aplikace otevřít editor Godotu (pro vývojáře). |
| `-Screen <index>` | Obrazovka, na které se okno otevře, počítáno od 0. Cokoli jiného než celé číslo je odmítnuto dřív, než se cokoli spustí. |

### Přímé spuštění klienta

Klienta můžete spustit i bez skriptu. Ze složky `<checkout>`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client
```

Takto spuštěný klient sám najde `uv`, spustí backend na volném místním portu a po zavření okna jej zastaví.
Tato podoba také umožňuje předat soubor, který se má při spuštění otevřít; vše za samostatným `--` patří
aplikaci COYPU Builder:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --project <full path to a file>
```

Za `<full path to a file>` dosaďte úplnou cestu k souboru. Může to být projekt COYPU Builder (`.coypub`),
jízda z programu COYPU (`.coypu`) nebo trasa LandXML (`.xml`). Všechny tři druhy vysvětluje kapitola 3.

| Volba klienta (za `--`) | Význam |
|---|---|
| `--project <file>` | Při spuštění otevřít tento soubor `.coypub`, `.coypu` nebo `.xml`. |
| `--read-only` | Spolu s `--project` a souborem `.coypub`: otevřít projekt jen pro čtení. Nic v něm nelze změnit a ostatní ho mezitím mohou upravovat. **Uložit jako…** vytvoří kopii, kterou upravovat můžete. Volba platí jen pro toto spuštění: projekt otevřený později se otevře k úpravám. |
| `--attach` | Nespouštět backend; připojit se k backendu, který už na tomto počítači běží. |
| `--backend-url ws://127.0.0.1:<port>` | Spolu s `--attach`: zvolit backend na tomto portu. Přijímá se pouze místní adresa `127.0.0.1`. |
| `--profile-idealised` | Označit výškové řešení (niveletu) trasy otevřené volbou `--project` jako idealizované (viz kapitola 3). |

Klient a backend spolu komunikují výhradně přes místní adresu `127.0.0.1`. Backend při spuštění vytvoří
token relace a uloží jej do malého souboru, který může číst jen váš účet Windows; klient si jej odtud
přečte. Žádný token se neobjeví na příkazovém řádku.

## Kde jsou uložena nastavení a data

Do složky `<checkout>` se nic nezapisuje kromě dvou složek, které vytvoří nastavení (`backend\.venv` a
`tools\godot`), a vlastní mezipaměti importů Godotu (`client\.godot`).

| Co | Windows | Linux |
|---|---|---|
| Nastavení klienta (styl rozhraní, vykreslování, meze diagnostiky, seznam naposledy otevřených souborů) | `%APPDATA%\Godot\app_userdata\COYPU Builder\settings.cfg` | `~/.local/share/godot/app_userdata/COYPU Builder/settings.cfg` |
| Seznam naposledy otevřených projektů pro jiné programy, například COYPU Launcher | `%LOCALAPPDATA%\COYPU Builder\recent-projects.json` | `$XDG_DATA_HOME/coypu-builder/recent-projects.json`, výchozí `~/.local/share/coypu-builder/recent-projects.json` |
| Konfigurace backendu (nepovinná, pouze ke čtení; uvádí povolené zásuvné moduly pro čtení souborů) | `%APPDATA%\COYPU Builder\config.toml` | `$XDG_CONFIG_HOME/coypu-builder/config.toml`, výchozí `~/.config/coypu-builder/config.toml` |
| Záznam o běžícím backendu (port, proces, token relace) | `%LOCALAPPDATA%\COYPU Builder\runtime\backend-<pid>.json` | `$XDG_RUNTIME_DIR/coypu-builder/backend-<pid>.json`, jinak `~/.cache/coypu-builder/runtime/` |
| Mezipaměť stažených online dat, jedna složka na zdroj | `%LOCALAPPDATA%\COYPU Builder\cache\providers\<source id>\` | `~/.cache/coypu-builder/providers/<source id>/` |
| Mezipaměť seznamů mapových listů ČÚZK pro nástroje příkazové řádky | `%LOCALAPPDATA%\COYPU Builder\cache\cuzk-atom\` | `~/.cache/coypu-builder/cuzk-atom/` |
| Pracovní kopie souborů importovaných do otevřeného projektu | `%LOCALAPPDATA%\COYPU Builder\cache\projects\` | `~/.cache/coypu-builder/projects/` |
| Pracovní složky vykreslování v Blenderu, jedna na běh, po chybě ponechaná kvůli protokolu | `%LOCALAPPDATA%\COYPU Builder\cache\render-jobs\` | `~/.cache/coypu-builder/render-jobs/` |
| Protokoly: protokoly chyb backendu a protokol backendu, který spouští `tools\run_dev.ps1` | `%LOCALAPPDATA%\COYPU Builder\logs\` | `$XDG_STATE_HOME/coypu-builder/logs/`, výchozí `~/.local/state/coypu-builder/logs/` |

Vaše vlastní projekty (`.coypub`) jsou běžné soubory, které uložíte, kam chcete. Platí jediné pravidlo:
projektový soubor i exportovanou obálku je nutné uložit **mimo** složku `<checkout>`; backend cestu uvnitř
složky se zdrojovým kódem odmítne. Data mějte v samostatné složce; tato příručka ji označuje
`${COYPU_DATA}`.

Mezipaměť jednoho online zdroje pojme nejvýše 5 GB; když se zaplní, odstraní se nejdříve soubory, které byly
použity nejdávněji. Složky mezipaměti můžete ručně smazat, když aplikace neběží; data se v případě potřeby
stáhnou znovu.

## Aktualizace

1. Zavřete COYPU Builder i okno konzole s backendem.
2. Aktualizujte zdrojový kód:

   ```powershell
   cd <checkout>
   git pull
   ```

3. Aktualizujte prostředí backendu stejným příkazem jako při prvním nastavení:

   ```powershell
   cd backend
   uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx
   ```

4. Spusťte znovu `..\tools\install_godot.ps1`. Novější Godot stáhne jen tehdy, když skript požaduje verzi,
   která ve složce `tools\godot` ještě není.

## Odstranění

1. Zavřete COYPU Builder i okno konzole s backendem.
2. Smažte složku `<checkout>`. Tím odstraníte zdrojový kód, prostředí backendu i Godot.
3. Pokud nastavení a mezipaměti nechcete ponechat, smažte jejich složky z tabulky výše:
   `%APPDATA%\Godot\app_userdata\COYPU Builder`, `%APPDATA%\COYPU Builder` a
   `%LOCALAPPDATA%\COYPU Builder`.

Vašich projektových souborů `.coypub` ani exportovaných souborů se odstranění nedotkne; pokud je už
nepotřebujete, smažte je sami.

---

Předchozí: [Obsah](index.md) · Další: [Rychlý start](02-quick-start.md)
