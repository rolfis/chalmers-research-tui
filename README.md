# chalmers-research-tui

Tangentbordsstyrt terminalgränssnitt (TUI) för research.chalmers.se:s API:er. Skrivskyddat.
Byggt med [Textual](https://textual.textualize.io/) (Python 3.11+).

![Skärmbild från gränssnittet](images/tui-example-publications.png)

![Skärmbild från gränssnittet](images/tui-example-projects.png)

## Kom igång

```bash
pip install -e .          # eller: pipx install .
research-tui --init       # skapar en tom inställningsfil och visar var den ligger
# fyll i adresserna i filen, sedan:
research-tui
```

Kör i en riktig terminal: Terminal.app/iTerm2 på Mac, Windows Terminal eller PowerShell på Windows.
Git Bash i sin standardterminal (mintty) ritar inte gränssnittet.

## Inställningsfil

Standardplats (kan ändras med `--config FIL` eller miljövariabeln `RESEARCH_TUI_CONFIG`):

- macOS/Linux: `~/.config/chalmers-research-tui/config.toml`
- Windows: `%APPDATA%\chalmers-research-tui\config.toml`

```toml
user = "..."                 # valfritt: Basic auth för alla tjänster
password = "..."

[services.api]
url = "https://..."
[services.publications]
url = "https://..."
[services.persons]
url = "https://..."
# user/password kan skrivas över per tjänst
[services.organizations]
url = "https://..."
```

Se `config.example.toml` för hela mallen. Några regler:

- Adresserna är obligatoriska för alla fyra tjänster. Saknas någon avslutas programmet med ett tydligt fel.
- Inloggningen skickas bara till den tjänst den gäller, aldrig till de andra.
- Miljövariabler skriver över filen: `RESEARCH_USER`, `RESEARCH_PASS`, `RESEARCH_API_URL`,
  `RESEARCH_PUBLICATIONS_URL`, `RESEARCH_PERSONS_URL`, `RESEARCH_ORGANIZATIONS_URL`, `RESEARCH_WEB_URL`.
- Filen innehåller lösenord. Den ligger utanför repot, `--init` skapar den med rättigheterna 600,
  och programmet varnar om andra kan läsa den. `config.toml` är med i `.gitignore`.
- Flera miljöer (test/prod): ha en fil per miljö och starta med `research-tui --config prod.toml`.

## Tangenter

| Tangent | Gör |
|---|---|
| `1`–`4` | Publikationer / Projekt / Personer / Enheter |
| `/` | Sök (Enter kör, Esc tillbaka till listan) |
| `j` `k` `g` `G` `Ctrl+d` `Ctrl+u` | Navigera i listan |
| `Enter` | Hämta hela posten (detaljvyn uppdateras) |
| `r` | Relaterat: publikationer, projekt, personer, enheter, finansiärer |
| `Esc` / `Backspace` | Tillbaka till föregående lista |
| `v` | Byt layout: lista och detaljer sida vid sida, eller listan över hela bredden med detaljerna under |
| `x` | Visa rått JSON för vald post |
| `l` | Byt språk sv/en |
| `y` | Kopiera ID |
| `o` | Öppna i webbläsare (publikationer och projekt) |
| `?` | Hjälp |

Listor hämtar fler träffar automatiskt när du scrollar mot slutet (50 åt gången). Svar cachas i två minuter.

## Status

- **Verifierat mot riktiga svar:** sök av publikationer och projekt (mockdatan i `tests/` bygger på dem).
- **Overifierat:** personer och enheter kräver inloggning och är byggda efter Swagger-specarna och de
  fält som syns inbäddade i publikations- och projektsvaren. Fältnamn och svarsform kan behöva justeras
  i `entities.py` första gången de körs mot riktiga svar. Använd `x` (rått JSON) för att se vad som kommer.
- Skrivande anrop (POST/PUT/DELETE) finns inte med medvetet.
- Urklipp (`y`) och `o` är inte provade på alla plattformar.

## Struktur

- `research_tui/config.py` – inställningsfil, miljövariabler, validering
- `research_tui/client.py` – HTTP, cache, tydliga fel (t.ex. "kräver inloggning")
- `research_tui/entities.py` – listrader, detaljvyer, relaterade anrop per entitet (ren logik)
- `research_tui/app.py` – Textual-gränssnittet och kommandoraden
- `tests/` – `pytest`, körs mot mockade svar

```bash
pip install pytest pytest-asyncio && pytest
```
