# The COYPU look in Builder

Copied from the COYPU manual, repository `surovskyjk/COYPU_UI`, **version 1.0.0** (commit 5e8b120), with `tools/update_look.py`. Do not edit these
files. What is missing or wrong in them goes to the manual.

| Here | What |
|---|---|
| `coypu_tokens.gd` | Colours, sizes and a ready theme, class `CoypuTokens` |
| `fonts/` | IBM Plex Sans Regular, Italic and SemiBold, SIL Open Font License in `OFL.txt` |
| `logo/builder.svg` | The icon of the app |

The shared icons stay in the `assets/icons` folder of the addon that uses them, under Builder's names. `tools/update_look.py` says which ones they are.

`CoypuLook` picks the values for the interface, and `coypu_shell/ui/theme/shell_theme.gd` builds the theme from them. No other place holds a
colour, a font or a font size of the interface.
