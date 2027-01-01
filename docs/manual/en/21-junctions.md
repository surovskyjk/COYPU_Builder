# 21. Junctions

[Česky](../cs/21-junctions.md) · [Contents](index.md)

A **junction** joins tracks: a turnout leads a track off another one, a crossover joins two tracks side by
side, a diamond lets two tracks cross, and a slip adds routes to a diamond. You place a junction on the
tracks of a design; Builder makes its new tracks, the **legs**, and draws its rails and bearers. When you
edit a track, its junctions move with it.

Each junction is of a **family**: a junction type with its radius, crossing angle and lengths. Builder ships
synthetic families with round textbook values for heavy rail and trams. They are examples, not taken from
any standard or rule book; your own junction types come from your own family files.

All of it is on the ribbon's **Track and junctions** tab:

| Button | Does | Beside it |
|---|---|---|
| **Turnout** | Places a turnout or a symmetrical turnout | the turnout families, **Import family…** |
| **Crossover** | Places a crossover between two tracks | **Scissors**, a scissors crossover between two tracks, and the families of both |
| **Diamond** | Places a diamond where two tracks cross | **Slip**, a single or double slip where two tracks cross, and the families of both |
| **Validate topology** | Checks the network of tracks and junctions and lists what is wrong | — |

A tool can be used once a family of its kind is in the list. It takes the family you chose, and when that one is of another kind,
the first of its own.

## Choosing a family

The menu beside each tool lists the families of its kind, of the selected track's mode, or of every mode when no track is selected.
They are grouped by kind (turnouts, symmetrical turnouts, crossovers, scissors, diamonds, single slips,
double slips), and each line gives the family's name, its radius **R** and its crossing angle **1:n**. The
tooltip adds the lengths a and b, whether the family was imported into the project, and its description. The family you choose is kept in your settings,
so it is chosen again the next time you start the application.

**Import family…** opens a family file (YAML or JSON, schema `coypu/junction/1`). When Builder cannot read
it, the status line says why, for example which line of the file is wrong. A family that was imported is
chosen at once.

## Placing a turnout

1. Choose a turnout family and click **Turnout**.
2. Move the pointer over a track. A see-through **ghost** shows the turnout: its legs, its rails and its
   bearers. The card beside the pointer gives the family, the station (km), the hand, the direction, R and
   1:n.
3. The **hand** follows the pointer: point left of the track and the leg leaves to the left. **Tab** turns
   the direction, so the turnout faces the other way along the track.
4. The station snaps to whole metres. Hold **Shift** to snap to 0.1 m, or **Alt** to place it exactly where
   the pointer is.
5. Click to place it. **Esc** ends the tool.

When the turnout does not fit there, for example on a curve or too near another junction, the ghost turns
into a red outline of the track it would cover, and the card says why in red. Move the pointer on; the tool
keeps going. A placement that fits but has a remark, such as a leg running close to another track, shows
the remark in amber in the card.

A **symmetrical turnout** sits at the end of a track: the tool puts it at the end nearer the pointer,
facing out of the track.

## Placing a crossover or a scissors

1. Choose a crossover or scissors family and click **Crossover** or **Scissors**.
2. Click the first track at the station where the crossover starts. A marker shows the station.
3. Move the pointer to the second track and click. The ghost shows the crossover, and the card gives the
   track spacing measured between the two tracks.

## Placing a diamond or a slip

Choose a diamond or a slip family and click **Diamond** or **Slip**. Move the pointer near the place where two
tracks cross: the tool snaps to the crossing nearest the pointer, within 20 m. Click to place it. A slip
needs two straight tracks; **Tab** turns a single slip.

## A placed junction

Placing a junction is one step in the history: one **Undo** takes it away, with its legs.

The junction's rails, check rails, crossing noses and bearers are drawn in the 3D view, and its legs are
drawn as tracks. The track under the junction carries no sleepers there: the junction's bearers stand in.
Each bearer holds its rails with the fastening of the main track's section, and changes with it. A crossing on a
street track, which has no sleepers, shows no bearers either.

Click a junction to select it. The Inspector shows:

| Row | Does |
|---|---|
| Family | The kind and the size, such as *Turnout 1:9-300*. A family of your own shows its name and kind |
| Station | The station on the main track; type a value and press Enter to move the junction |
| Hand, **Flip hand** | Which side the leg leaves to, and a button that changes it |
| Direction, **Flip direction** | Which way the junction faces, and a button that turns it |
| Status | **Sound**, or **Flagged** with the reason |
| Legs | One link per leg; click it to select the leg |
| **Delete** | Deletes the junction and its legs |

Each change is one step in the history.

A **leg** is a track the junction made, so it follows the junction. Its handles in the view and in the
profile show as locked, and their tooltip says to edit the junction instead; dragging them does nothing.

## When a track changes

When you edit a track, its junctions move with it in the same step: a junction keeps its place on the ground
and its station follows. When a junction can no longer be built where it is, for example because a
transition curve now runs into it, Builder keeps its last good legs and **flags** it:

- the view shows an amber outline of the stretch it covers and a warning marker above it;
- its row in the Layers panel has a warning icon, and the tooltip gives the reason;
- the Inspector's status says **Flagged** and gives the reason.

Undo the edit, or move the junction to where it fits, and the flag goes.

## Plan view

In the plan view ([chapter 15](15-profile-and-plan-view.md)) each junction has a symbol, a fork for a
turnout and an X for a crossing, and a label with its kind, size and station. Labels that would overlap another
label are left out.

## Validating the topology

**Validate topology** checks the network of the current mode: the tracks, their ends and the junctions that
join them. A dialog lists what is wrong, such as a flagged junction or a track end that joins nothing. Click
a row to select the junction or the track it names; the station cursor moves there.

## Layers

The Layers panel has a **Junctions** group with one row per junction. The eye hides or shows them; a flagged
junction's row has the warning icon.

## With the panels over the 3D view

With the panels over the 3D view the ribbon is one row. Its tabs are one menu button at its left end that names the
current tab; click it and choose another tab. With the panels beside the 3D view the row of tab headers stays.

## Keyboard

| Key | Where | Does |
|---|---|---|
| Tab | Every junction tool | Turns the direction |
| Shift | Turnout, Crossover, Scissors | Snaps the station to 0.1 m |
| Alt | Turnout, Crossover, Scissors | Places at the pointer, without snapping |
| Esc | Every junction tool | Ends the tool |

---

Previous: [Systems by rule](20-systems.md) · [Contents](index.md) · Next: [Sections and
earthworks](22-sections-and-earthworks.md)
