# T-356 German, part 1: the main screen, the project windows and Settings

The manual for the shared look wants the apps in Czech, English and German, with the unsure German terms marked. The client has
5,468 texts and the backend 1,929 messages, so German comes in parts, each a pull request of its own:

1. **This part**: the way a third language is added, and the 2,249 texts of the shell, the core, the 3D view, the navigation, the
   layers, the labels, measuring, the review topics, point clouds and meshes, and the engine's own controls.
2. Trains, checks, cross-sections, library, sheets, structures and the other windows.
3. The backend's messages, VR and the tutorial.

## Contract

- `client/locale/de.po` holds the translated entries in the template's order; `client/locale/de_engine.po` the engine's own controls.
- `tools/check_catalogue.py` checks both languages. Czech is complete or red. German may miss entries, which show in English; an entry
  that is there is checked like a Czech one. `--update` keeps both files in order.
- `# check: ...` above an entry of `de.po` marks a term that somebody who works with German railway terms has to confirm.
- `UserSettings.LANGUAGES` has `"de"`; `UNFINISHED_LANGUAGES` names it, and Settings says that some texts show in English.

## Acceptance

- `test_german_catalogue.py`: no fault, the template's order, German quotation marks, the marks survive an update.
- `test_language.gd`: Deutsch in Settings with its note, contexts, two plural forms, the engine's controls.
- `test_czech_fits.gd`: the shell and every dialog fit 1280 × 800 in Czech and in German.
- Pictures of every tab of the ribbon and of Settings in German at 1280 × 720.

## Decisions

- One term for one thing, from the manual's table: Überhöhung, Kilometrierung, Weiche, Bahnsteig, Fahrzeit.
- Buttons are infinitives and messages say "Sie". Numbers have the decimal comma, which `Fmt` already gave German.
- "Junction" is Gleisverbindung, and "crossover" is Überleitverbindung (Überleitung where room is short), so that the two stay apart.
- The directions of a run are Hinfahrt and Rückfahrt, as the Czech "tam" and "zpět". The tab is "Gleis und Weichen", as in Czech.
- "Map scale" is Längenverzerrung: the value is the projection's distortion in mm/km, as the Czech text says.
- A system that is set to German shows German from the start, as the choice "As the system" promises.
- No translation service and no new dependency were used.
