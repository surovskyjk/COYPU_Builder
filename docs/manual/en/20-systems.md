# 20. Systems by rule

[Česky](../cs/20-systems.md) · [Contents](index.md)

A **system** is a set of objects that a **rule** places for you: masts and contact wire along a track, a
platform along a track and its furniture, poles and wires along a road, a level crossing where a road crosses a
track, or kilometre and hectometre posts or signs along a track. You pick the range and the side, and the rule
works out where each object stands from the limits of the active
rule pack (see [Checks](17-checks.md)). The objects follow when you edit the track, and the rule runs again
when its rule pack changes.

The rules in this build are **examples**, not standards: they show how a rule reads a rule pack, and their
numbers are not taken from any railway's regulations.

## The commands

The systems are on the ribbon's **Model** tab. **Platform**, **Signals**, **Catenary** and **Crossing** have a button each. The
arrow beside a button holds the kinds that go with it.

| Button | Places |
|---|---|
| **Catenary** | Masts, a contact wire and a messenger wire with droppers per span along a track range, spaced by the pack's span limits |
| **Platform** | A platform along a track range, its edge at the pack's offset and height in the canted track plane |
| **Platform furniture** | Shelters, lights, clocks, displays, benches and bins along a platform that a rule placed |
| **Trolleybus** | Poles and a pair of trolleybus wires along a road range |
| **Signals** | A signal post before each turnout on a track range, the pack's approach distance back from its toe |
| **Crossing** | A whole level crossing where a road crosses one track or more: the deck, warning crosses, lights, barriers, signs and markings |
| **Posts** | Kilometre and hectometre posts along a track range, each board showing its station |
| **Signs** | Speed boards with their warnings, gradient boards and station names along a track range, for both directions |

**Platform furniture** is beside **Platform**, **Signs** and **Posts** are beside **Signals**, and **Trolleybus** is beside
**Catenary**. **Trolleybus** and **Crossing** are short names; their tooltips and the dialogs' titles give the whole ones,
**Trolleybus wires** and **Level crossing**.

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
   When no rule serves the design's mode, the dialog says so as it opens, and **Place** is disabled. The built-in
   rules place platforms and overhead lines for heavy rail and for trams.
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

### A level crossing

![The Level crossing dialog beside a marked crossing of a road and two tracks, with the ghost of its deck, lights and barriers](../img/20-level-crossing.png)

1. Click **Crossing** on the **Model** tab. The places where a road of the project crosses a track are marked with rings in
   the view.
2. Choose the place in the **Crossing** list, or click **Pick in the view** and then a ring, in 3D or in plan. The tracks,
   the road and the road's width are filled in. Tracks close together are one crossing.
3. **Protection** is **Warning crosses only**, **Lights**, **Lights and half barriers**, **Lights and full barriers** or
   **Gates of a footpath**. **Deck** is **Rubber panels**, **Concrete panels**, **Timber** or **Asphalt with flange
   grooves**.
4. Check the ghost and click **Place**.

The rule places a deck over every track, the paving between the tracks, a ramp on each side, and on each approach the
cross, light, barrier, stop line, no-overtaking line, warning sign and three distance boards, then a cabinet beside the
track. A road too short for a sign gets none, and the Inspector lists it among the places not filled. No post or barrier
stands nearer to the outer track than the rule pack's limit.

Click any part: the Inspector shows the whole crossing. A change to **Protection** or **Deck** there runs the rule again as
one step. In the Layers panel all parts are under **Level crossings**.

**Sight triangle.** While a crossing is selected, the view and the plan show from where a road user must see the train: from
the eye beside the track along the track for the distance a train runs, at the design's line speed, in the rule's **Road
vehicle's clearing time**. The part hidden by the terrain is red. Buildings, trees and structures are not looked at. A track
without a line speed has no triangle.

**In playback** the crossing closes before the train and opens after it: the lights flash in turn, then the arms come down.
The times are parameters of the rule. The button with the barrier on the playback bar, **Level crossings close for the train**,
turns this off; it is there while the run meets a crossing. The project itself does not change.

### Posts

The **Posts** dialog places kilometre and hectometre posts by a `posts` rule:

- **Posts** chooses which: **Kilometre and hectometre posts**, **Kilometre posts** or **Hectometre posts**.
- **Kilometre post item** and **Hectometre post item** choose what each post is: **The rule's own** item, or
  any other track-side item of the library, such as a taller post from a pack.
- **Side** and the rule's **offset** parameter set where the posts stand beside the track.

The rule places a post at every round station of the range: a kilometre post at every 1000 m, a hectometre
post at every other 100 m. Each post's board shows its station in kilometres, `1.2` at 1200 m.

### Furniture of a platform

![A platform with shelters, benches, bins, lights, a clock and displays placed by rule](../img/20-platform-furniture.png)

Place the platform first. Then choose **Platform furniture** in the menu beside **Platform**, pick a range anywhere on that platform, choose the same
**Side**, and press **Place**. The furniture spreads over the whole platform:

- **Shelter every**, **Bench every** and the like set the spacing. Each kind is spread evenly, with half a space
  at both ends, and there is one at least. An item whose place is taken by another item, a mast, stairs, a
  railing or a sign moves along the platform, by half a space at most.
- **Shelter from the edge** and the like set the distance of the item's nearest part from the platform's edge.
  **Clear of the edge** is the least distance for all of them.
- **Clear of the ends** keeps both ends of the platform free.

The furniture belongs to its platform. When you make the platform longer, move it, change its height or edit the
track, the furniture is placed again in the same step. An item you moved by hand stays where you put it. When you
delete the platform, the furniture stays, and the Inspector says that its platform is missing.

An item that does not fit the platform's width, or finds no free place, is left out, and the Inspector lists it under the places not filled.

### Signs

![The Signs button beside the other systems, and a tram stop with the name board the rule placed](../img/20-street-signs.png)

The **Signs** dialog places the boards a driver reads, for both directions, by a `signs` rule:

- **Boards** ticks what to place, of the kinds the rule has an item for. **Speed boards** stand at every change
  of the speed. **Speed warning boards** stand the warning distance before a lower speed. **Gradient boards**
  stand at every change of the gradient; a rule may leave out gradients below a least one (**Least gradient
  signed**, as rise over run: 0.005 is 5 ‰). **Station name boards** stand at both ends of each platform.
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

- **Mast offsets by station range**: **Add an offset range** adds a row with the design, **from**, **to**
  and **offset m**. Between those stations the masts stand at that offset from the track centre instead
  of the rule's **mast offset**. **Remove** takes a row away.
- **Keep masts off platforms and structures**: a mast that would stand on a platform or a structure on its
  track, such as a noise wall or a bridge, or nearer to it than **Clearance [m]**, is moved along the track.

**No rule pack.** When no rule pack is active for the design's mode, the dialog says so and offers
**Use the example pack "…"** for each example pack of that mode; a click makes it active.

**Portals.** A rule that spans two tracks with portals keeps the **mast offset** from the outermost track on each
side, so the masts stand clear of both tracks and behind a platform beside either.

**Heights and reach.** The arm of each mast ends at the contact wire, whatever the **Mast offset** and the
**Contact wire height**. The foundation's top lies **Ground below the rail** under the rail, 0.6 m at first
(0.2 m for a tram). The rule does not read the terrain: where the masts stand at the foot of a bank, enter the
bank's height, and the masts grow by it.

### Beside a platform

Signals, speed and gradient boards, warnings and posts never stand inside a platform or on its warning strip:

- beside a platform narrower than 6 m they stand behind its rear edge;
- beside a wider one they stand past the nearer end of the platform;
- kilometre and hectometre posts always stand behind it, because their station is what they say.

The Inspector lists each object that moved, with the reason.

## How it is drawn

Masts, poles, barriers and decks are drawn like the library's objects (see
[Library and placement](18-library-and-placement.md)). A **platform** follows the track's curve and cant,
so it is drawn as one swept shape made by the backend along the platform edge, not as a row of straight
pieces.

## A system in the Inspector

Select any object a rule placed. Under **More properties**, the Inspector shows a **Systems** section
for its rule; it stands among the rows at once for a level crossing, and where the rule could not do something:

- the rule, its kind and mode;
- a **flag** when the rule cannot run as it is, in words: for example, a rule pack without a limit the rule
  reads ("The active rule pack of Heavy rail lacks the limit "Stagger" …"). The flag clears when the rule
  runs cleanly again, for example after you make a complete pack active;
- **Out of date**, with what changed since the rule ran: a track beside it, a platform or a structure. The objects
  stay where they are until the rule runs again. **Run outdated rules again** runs every such rule of the project,
  as one step; the button for outdated rules at the end of the systems on the **Model** tab does the same. It is there only while a rule is out of
  date, and its tooltip names the rules. An object you moved by hand keeps its place;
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
