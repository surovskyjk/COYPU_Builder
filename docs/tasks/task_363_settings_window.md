# T-363 The window Settings: a list of pages

Part of the redesign to the COYPU manual (T-345 on), after T-362. Jakub approved the pictures on 2027-01-01: "Settings gets a list of pages
on the left".

## Goal

Settings was one column that had to be scrolled. It becomes a window with a list of pages on the left and one page in sight, which
opens at the page somebody asks for and says where its choices are kept.

## Contract

- `SettingsDialog.PAGES`: `look`, `view`, `sun`, `vr`, `limits`, `folders`, `maps`, `programs`; `show_page(page)`, `current_page()`,
  `page_list()`, `reveal(control)`, which shows the page that holds the control. An unknown page changes nothing.
- The page Appearance holds `LookRows` of T-362, bound by the same functions as the menu, so the two always show the same. The signals
  `preset_selected`, `opacity_changed` and `language_selected` and their controls are gone.
- `LookSample`: a chart, a value beside its limit, a warning and a button in the chosen look. It is not connected to anything.
- Every other control keeps its name, its signal and what it does. No setting, default or file format changes.
- The line beside **Close** says whether the page is kept on this computer, in the project, or both.

## Acceptance

1. Every page fits without widening the window, in English, Czech and German, at 1280 × 720, and nothing is cut off.
2. A page is chosen with the mouse, and by the arrows once the list has the focus; Tab goes into the page; Escape closes.
3. A choice on the page Appearance shows in the menu Appearance, and the other way round.
4. The commands that open Settings at a place (rendering programs, VR, the sun) open the right page.
5. Light, paper, dark and contrast are looked at in pictures; the name of the chosen page is readable in each (`test_settings_pages.gd`).

## Decisions

- **VR** has a page of its own. The approved picture had no place for its choices.
- The **Date for rules** stands on the page Diagnostics limits: both concern limits. Its heading says that it belongs to the project.
- The page is called **Named folders** ("Pojmenované složky"), as the folders are called elsewhere in the app and in the manual.
- The window is **not exclusive**: an exclusive window makes the engine drop the close request of the main window. Instead
  `OutsidePress.guard(window)` takes the input of the main window while Settings is open. A press outside closes Settings, keeps what was
  typed and goes no further. A prompt that blocks the main window, and another project, close it too.

## Added after the tests on Windows (2027-01-01)

- Panel Layers: a row without a word in the second column takes the whole width, so one unavailable source does not cut every name short.
- Czech: the sun's azimuth says that it counts from the grid's north.
