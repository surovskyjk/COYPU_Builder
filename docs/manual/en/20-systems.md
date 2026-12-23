# 20. Systems by rule

[Česky](../cs/20-systems.md) · [Contents](index.md)

A **system** is a set of objects that a **rule** places for you: masts and contact wire along a track, a
platform along a track, poles and wires along a road, a level crossing where a road crosses a track,
kilometre and hectometre posts, or the signs along a track. You pick the range and the side, and the rule works out where each object stands from the limits of the active
rule pack (see [Checks](17-checks.md)). The objects follow when you edit the track, and the rule runs again
when its rule pack changes.

The rules in this build are **examples**, not standards: they show how a rule reads a rule pack, and their
numbers are not taken from any railway's regulations.

## The Systems group

The **Systems** group is on the ribbon's **Model** tab. In the Engineering layout it has one button per
kind; in the Sandbox layout it is one **Systems ▾** menu.

| Button | Places |
|---|---|
| **Catenary** | Masts and a contact wire per span along a track range, spaced by the pack's span limits |
| **Platform** | A platform along a track range, its edge at the pack's offset and height in the canted track plane |
| **Trolleybus** | Poles and a pair of trolleybus wires along a road range |
| **Signals** | A signal post before each turnout on a track range, the pack's approach distance back from its toe |
| **Crossing** | The deck where a road crosses a track, and a barrier on each side: a level crossing |
| **Posts** | Kilometre and hectometre posts along a track range, each board showing its station |
| **Signs** | Speed boards with their warnings, gradient boards and station names along a track range, for both directions |

The buttons **Trolleybus** and **Crossing** have short labels, so the seven kinds fit the Model tab at 1280
pixels; their tooltips and the dialogs' titles give the whole names, **Trolleybus wires** and **Level
crossing**.

A button is greyed out when no rule of its kind is in the project or among the examples; its tooltip gives
the reason. The examples hold no posts rule, so **Posts** stays grey until a pack with one is imported (see
[Catalogue packs and layout rules](33-catalogue-packs.md)).

## Placing a system

1. Click the kind's button. The dialog **"<kind> by rule"** opens.
2. **Rule** lists the rules of that kind, with their source (built-in example or the project's own), modes
   and licence.
3. Click **Pick a range on a track**. The dialog steps aside, and the status bar asks for the start.
   Click the start on the track, then move the pointer along it: a see-through **ghost** of every object the
   rule would place follows the pointer. Click the end on the same track. The dialog comes back with the
   range under **Track ranges**, in km; you can type the stations, or **Remove** a range. **Esc** cancels the
   pick.
4. Choose the **Side**, left or right of the track in its direction of increasing station.
   **Whole design** adds the whole length of the selected design as one range.
5. For a **Level crossing**, choose the **Road**: a design in the service road, tram or trolleybus mode
   that crosses the track within the range. Draw the road first (see
   [Starting a design](13-starting-a-design.md)); without one the list says so.
6. **Parameters** are the rule's own numbers, such as the mast offset or the platform width.
7. **Limits from the rule pack** names the limits the rule reads and the pack they are read from: the
   active pack of the design's mode.
8. Click **Place**. All objects are placed as one step, which **Undo** removes again.

When the rule refuses its inputs, the dialog stays open and its sentence stands beside the field it is
about: a range shorter than the shortest span beside the range, a road that does not cross the track beside
the road, a value below zero beside that parameter.

### Posts

The **Posts** dialog places kilometre and hectometre posts by a `posts` rule:

- **Posts** chooses which: **Kilometre and hectometre posts**, **Kilometre posts** or **Hectometre posts**.
- **Kilometre post item** and **Hectometre post item** choose what each post is: **The rule's own** item, or
  any other track-side item of the library, such as a taller post from a pack.
- **Side** and the rule's **offset** parameter set where the posts stand beside the track.

The rule places a post at every round station of the range: a kilometre post at every 1000 m, a hectometre
post at every other 100 m. Each post's board shows its station in kilometres, `1.2` at 1200 m.

### Signs

![The Signs button beside the other systems, and a tram stop with the name board the rule placed](../img/20-street-signs.png)

The **Signs** dialog places the boards a driver reads, for both directions, by a `signs` rule:

- **Boards** ticks what to place, of the kinds the rule has an item for. **Speed boards** stand at every change
  of the speed. **Speed warning boards** stand the warning distance before a lower speed. **Gradient boards**
  stand at every change of the gradient. **Station name boards** stand at both ends of each platform.
- **Station name** is the text of the name boards. Leave it empty to use the name of each platform's generator.
- **Side** is the side of the track as each direction's driver sees it. It starts at **Right**.
- **Warning distance**, **Speed step** and the other parameters are the rule's own; a speed is in km/h.

The speeds follow from the design: its curves and cant, the largest cant deficiency of the active rule pack,
and the design's line speed. Change any of them, or a platform, and the boards follow in the same step. A
board the rule cannot place, such as a warning before the start of the track, is listed in the Inspector with
its reason.

The built-in rule `example_signs` suits a tram line. The library also has road signs for a street, a stop and
a level crossing. Place them by hand, and set a sign's **text** in the Inspector.

### The catenary's options

The **Catenary** dialog has two more parts below the side:

- **Mast offsets by station range**: **Add an offset range** adds a row with the design, **from km**, **to
  km** and **offset m**. Between those stations the masts stand at that offset from the track centre instead
  of the rule's **mast offset**. **Remove** takes a row away.
- **Keep masts off platforms and structures**: a mast that would stand on a platform or a structure on its
  track, such as a noise wall or a bridge, or nearer to it than **Clearance [m]**, is moved along the track.

**No rule pack.** When no rule pack is active for the design's mode, the dialog says so and offers
**Use the example pack "…"** for each example pack of that mode; a click makes it active.

## How it is drawn

Masts, poles, barriers and decks are drawn like the library's objects (see
[Library and placement](18-library-and-placement.md)). A **platform** follows the track's curve and cant,
so it is drawn as one swept shape made by the backend along the platform edge, not as a row of straight
pieces.

## A system in the Inspector

Select any object a rule placed. Below the object's own fields, the Inspector shows a **Systems** section
for its rule:

- the rule, its kind and mode;
- a **flag** when the rule cannot run as it is, in words: for example, a rule pack without a limit the rule
  reads ("The active rule pack of Heavy rail lacks the limit "Stagger" …"). The flag clears when the rule
  runs cleanly again, for example after you make a complete pack active;
- the **inputs**, the ranges and side and, for a crossing, the road, and the rule's **parameters**. Change a
  value and press Enter: the rule runs again and its objects move as one step. A value the rule refuses is
  put back, with the reason beside the field;
- **Edit…** opens the rule's dialog on the generator, with its ranges, side, parameters and the options
  above. **Apply** changes them as one step, which **Undo** takes back;
- how many objects the rule placed, and the **places not filled**: each place the rule could not fill, such
  as a barrier that would stand off the road's end, with the reason and a **Go to** button. **Go to** moves
  the cursor to that place and frames it in the 3D view and the plan view.

---

Previous: [Structures](19-structures.md) · [Contents](index.md) · Next: [Junctions](21-junctions.md)
