# 13. Starting a design

[Contents](index.md) · [Česky](../cs/13-starting-a-design.md)

A new project can start a design from nothing, from a project template, from a COYPU run, from a LandXML file or
from an IFC file. A design can also be drawn with clicks at any time, and its PIs and VPIs can be read
from and written to CSV files. Every way ends with the design selected and in edit mode (see
[Editing an alignment](12-editing-an-alignment.md)).

## The New project dialog

Press **New** in the ribbon's File group, or Ctrl+N. Unsaved changes are asked about first. The dialog asks
how to start:

| Start | What you choose | What happens |
|---|---|---|
| **Blank** | the coordinate reference system (CRS); EPSG:5514 is filled in | an empty project opens with the Draw design tool |
| **From a template** | a project template | the project takes the template's CRS, and the Draw design tool opens; the curves you draw take the template's radius and transitions |
| **From a COYPU run** | a `.coypu` file | the run is imported, a design is derived from its alignment, and the design opens in edit mode |
| **From LandXML** | a LandXML file, and a CRS for a file that names none | the file is imported; when it holds several alignments you pick one; a design is derived from it and opens in edit mode |
| **From IFC 4.3 alignments** | an IFC file and its CRS | the same, from the alignments of the IFC file ([chapter 26](26-ifc.md#importing-alignments)) |

A blank project and one from a template also take a **Place**: E and N in metres in the project's CRS, or **From
a file…**, which takes the middle of a terrain, imagery or drawing file. The model is drawn around this point,
so terrain imported later lies under the design. In EPSG:5514 you may type the positive Y and X. Without a
place the design lies at E 0, N 0, and the first drawing says so.

If the alignment cannot be written as a design, the project opens with the import, and a message lists the
reasons, one sentence each. The imported alignment is kept and can be used as before.

## Project templates

A template holds the defaults of a kind of line: the mode (heavy rail, tram, trolleybus), the CRS, the
gauge, the cant base, the number of tracks and their spacing, and the defaults of a curve: the radius, the
transition kind, the transition length rule (for example `max(10 m, 0.1 * R)`, where `R` is the radius),
the vertical curve radius, the largest cant and the design speed.

Four templates come with the application: `heavy_rail_single`, `heavy_rail_double`, `tram` and
`trolleybus`. Their values are rounded examples, not taken from any standard: check them against the rules
of your project.

Your own templates are YAML files in the `templates` folder next to the backend configuration
(`%APPDATA%\COYPU Builder\templates\` on Windows, `~/.config/coypu-builder/templates/` on Linux). Copy a
built-in template from the source tree (`backend/packages/params/src/coypu_params/templates/`), rename it and
change its `name`. A template of yours with the name of a built-in one is used instead of it.

A template that does not load is listed in the dialog, greyed out, with the reason as its tooltip, for
example `my_line.yaml:20:22: defaults/transition_length must be a length`. The other templates are not
affected. The project keeps a copy of its template, so a later change to the file does not change it.

## Drawing a design

On the **Construct** tab, in the Alignment group, press **Draw design**. With no project open it opens the New
project dialog first. An empty project is shown from above, wide enough for a curve of the template's radius.
Then, in the 3D view:

| Action | Effect |
|---|---|
| Click | places the next point |
| Backspace | removes the last point |
| Double-click or Enter | finishes: the first and last points are the ends, the others the PIs |
| Esc | cancels; nothing is made |

The view shows only the points you clicked and the lines between them. Beside the pointer stand the length up
to it, the template's radius at the last PI and the largest radius that fits there. A PI whose radius does not
fit is drawn larger and in red. When you finish, the backend makes
the design: each PI gets the radius and the transitions of the project's template (or none, without a
template), and the profile is flat between the ends, at the ground height under each end, or at 0 where no
terrain covers it. The status bar then gives the design's name and length. If the design is not possible, the
status bar has one short sentence for each PI that does not fit, for example *PI 1: a radius of 1000 m does not
fit; 640 m does*, and your points stay: remove the last ones with Backspace and place them farther apart.

## Importing and exporting CSV

**Import CSV…** and **Export CSV…** are on the Construct tab, in the Alignment group. A design is two files:
one of PIs and one of VPIs. The file format is described in `docs/data-contracts/design-csv.md`.

- **Import CSV…** reads a file of PIs, a file of VPIs or both. Without a selected design it makes a new one
  from the PI file. With a design selected and **Replace the PIs and VPIs of the selected design** ticked, it
  replaces that design's PIs or VPIs as one change, which Ctrl+Z undoes. A value left empty in a file takes
  the design's value, then the template's.
- **Export CSV…** writes the selected design. The coordinate order is the project CRS's own unless you choose
  E, N or N, E. Reading the files back gives the same design.

A file with a mistake is not read at all: the dialog lists each wrong line as `file:line: message`, and the
design does not change. Files over 10 MiB or 100 000 lines are refused.

---

Previous: [Editing an alignment](12-editing-an-alignment.md) · [Contents](index.md) · Next:
[History, variants and construction stages](14-history-and-variants.md)
