# 35. The Czech packs and where their values come from

[Contents](index.md) · [Česky](../cs/35-czech-pack.md)

The app comes with four catalogue packs of real values: `cz_rail`, Czech heavy-rail sections, items,
assemblies, layout rules and a rule pack, `cz_street`, street and tram signs (see [The street
pack](#the-street-pack)), and `cz_tram` and `cz_trolleybus`, a rule pack each. Every value in them names its
source, a Czech rule book or standard by its edition and article, or says that no cited source gives it. This
chapter imports the first pack and shows where the app shows those sources: beside a section's parameter, under
a check issue and in **Pack details…**. It then lists the [building rules](#the-building-rules) the packs check,
with their values.

The cited documents are not part of the app. The values were read from the editions the pack names. Check each
value against the edition in force before you rely on it.

## Importing the bundled pack

![The Import pack dialog with its Bundled menu open beside Choose…, listing CZ heavy rail (cz_rail), Czech street and tram signs (cz_street), CZ tram (cz_tram), CZ trolleybus (cz_trolleybus) and Example materials (example_materials)](../img/35-bundled-menu.png)

1. Press **Import pack…** (see [Catalogue packs and layout rules](33-catalogue-packs.md#importing-a-pack)).
2. Press **Bundled ▾** beside **Choose…**. It lists the packs that come with the app, by title; hold the pointer
   over one for its description.
3. Pick **CZ heavy rail (cz_rail)**. The dialog reads the pack and shows its summary.
4. Tick **Make its rule packs active**, so that `CZ heavy rail` becomes the rule pack of heavy rail, and press
   **Import**.

![The summary of the bundled pack: 8 sections, 74 items, 2 assemblies, 7 layout rules and 1 rule pack, for heavy rail, with Make its rule packs active ticked](../img/35-bundled-summary.png)

The import is the import of any pack: one command, undone with **Undo**, and copied into the project. The
pack's `README.md` lists its files, the sources of its values, the values left typical and its open points.

## What the pack holds

| Kind | What |
|---|---|
| Sections | single track on four rail and sleeper types, double track on two, and station tracks with a 550 mm and a 760 mm platform |
| Items and assemblies | platform slab, canopy, shelter, railing and guiding line, buffer stop, fouling point marker, lighting column, the signs and signals below, the overhead line's foundation, mast, cantilever, portal beam, dropper and contact wire |
| Level crossing items | warning crosses for one track and for more, the light box, the barrier arm, the three distance boards and the technology house |
| Layout rules | platform and its furniture, catenary, main signals, shunting signals, a line's speed boards and station names, and a level crossing |
| Rule pack | cant, cant deficiency, track spacing, slopes, formation and drainage limits, the layout rules' limits, and five recording envelopes as gauges |

![Czech speed boards, a warning board, temporary speed boards, a kilometre post and a gradient board in a row](../img/35-signs.png)

The signs and signals are in the library's **Signs** and **Signals** groups, and their Czech names are search
words: speed boards and their warnings, kilometre and hectometre posts, gradient boards, the boards before distant and
main signals, stop and whistle boards, shunting and fouling point markers, the signs of the overhead line and of
the train control system, and station signs with the name, the track, the sector and the way out. The signals are entry,
exit, block, distant and repeater signals, two shunting signals and the crossing signal for drivers. Each
shows the aspects its lamps allow (see [Signs and signals](18-library-and-placement.md#signs-and-signals)); a
flashing lamp is drawn lit. The rule for main signals places the entry signal. The rule for line signs places a
gradient board where a gradient steeper than 5 ‰ starts.

Every single-track section has its formation edges 3.0 m and 3.2 m from the axis on a straight (6.20 m in all),
and every double-track section its outer edges 3.2 m from the outer axes. A fill higher than 6 m breaks onto a
flatter slope. On a single track the formation's cross-fall turns inward in a curve and its transition.

## Where a value comes from

A definition file names its values' sources in a `sources:` map (ADR 0030). A key is the value's name: a
section's parameter, a rule pack's limit (`cant.max`, or `bands.160.radius.min` for a band), a gauge
(`gauges.ep_2_2_45`), or an item's, assembly's or layout rule's field (`parameters/height`). An entry is the
reference, or a map with a note:

```yaml
sources:
  ballast_slope: SŽDC S3 díl X, čl. 44, Obr. 4 to 11
  sleeper_height:
    typical: true
    note: S3 díl V refers to SR 103/3(S), not among the sources
```

`typical: true` marks a value that no cited source gives. A key that names no value of the file is refused, with
its line. Your own packs may carry sources the same way; a file without them loads as before.

## A section's parameter and its source

![The Inspector with a region's parameters open: each with its plain name and its field, the value of Change of shape over tagged typical, and the group Slopes and ditches with one value changed](../img/35-section-sources.png)

Select a design that uses one of the pack's sections. In the Inspector's section regions, open
**▸ Parameters** of a region:

- Hold the pointer over a parameter's name: the tooltip gives its source and note.
- A value that no cited source gives has a small **typical** tag.
- A parameter the region overrides is tagged **overridden**. Its tooltip still names the source of the section's
  own value, so you can see what the override replaces.

The Inspector of a placed item or assembly shows its parameters' sources the same way.

## An issue with its rule and source

![The Issues panel with a cant issue selected: under the sentence and the stations, the line cant.max and its source](../img/35-issue-source.png)

With the pack active, each issue that breaks one of its limits names the limit and its source on a third line,
for example `cant.max · Učební texty pro kurz mistrů tratí (2025) kap. 8.2 …`. A long reference is cut with an
ellipsis; hold the pointer over the issue for the whole of it, with the note. A limit the pack marks typical reads
**typical value**. A gauge issue names the gauge (`gauges.ep_2_2_45`), since the outline is what the object
infringes.

The rule and source go with the issue into a review topic: its description has a **Rule:** and a **Source:** line
(see [Review topics](27-review-topics.md)). The MCP resource `coypu://issues` lists them too.

## Pack details…

![Pack details of CZ heavy rail: its description, then each limit with its value and source, and the gauges by name with their points and source](../img/35-pack-details.png)

**Pack details…** in the Checks group's rule-pack menu (on the **Review** tab) lists the active pack of the
selected mode: its description, each limit with its value as the pack writes it and its source, and each gauge by
name with its number of points and its source. The list is read-only. **Copy** puts it on the clipboard as
tab-separated text, with a header line, to paste into a spreadsheet.

## The gauges

The pack's gauges are the five recording envelopes of SŽ S11 (EP 2,2 and EP 2,5 over the lower parts EP 45 and
GIC3, and EP 3,0), read off the dimensioned drawings of its annexes. A recording envelope is the space in which
obstacles are recorded, wider than a structure gauge. A platform edge or a dwarf signal stands inside it, so the
gauge check reports them as issues to assess, not as errors to remove. The structure gauge itself is not in the
pack; the README lists it among the open points.

## The building rules

![The Issues panel with the Czech heavy-rail pack active: issues of the platform edge, the station gradient and a level crossing, each with its rule and source](../img/35-building-checks.png)

The rule packs of the three modes are offered without an import: in the Checks group's rule-pack menu, under
**Bundled packs (values with sources)**, for a design of their mode. Pick one to make it active; the project then
keeps its own copy.

These checks run where the active pack gives their limit and stay silent where it does not. An issue against a
value of the decree is an **error**. An issue against a **typical value**, one read from a secondary source or
from an older wording, is a **warning**: check the value before you act on it.

### What to tell the checks

Select a rail design. The Inspector has two entries the checks read, both optional:

- **Track category**: main line, regional line, siding or tram track. The heavy-rail pack has its own limits for a
  siding. Without a category the general limits apply.
- **In a station (from–to in km)**: the ranges of the design that lie in a station, such as `1.200-1.850; 2.400-2.600`.
  The station limits hold only there.

The two speed limits of a level crossing need the design's **Line speed**. The limits that change on a date
follow the **Date for rules** in **Settings…** (the project setting `rules.date`); when it is empty, they follow
the current date.

### Heavy rail

| Check | Limit | Source | An issue is |
|---|---|---|---|
| Minimum radius | 190 m up to 50 km/h, 300 m above; 190 m on a siding | Vyhl. 177/1995 Sb. § 13(2), (4), (5) | an error |
| Radius in a station | 600 m | § 13(2), (4) | an error |
| Radius along a platform | 600 m; 300 m along one of up to 100 m | § 13(2) to (4) | an error |
| Grade in a station | 1 ‰ | § 13(8) | an error |
| Track spacing | 4 m on the line, 4.75 m in a station | § 11(2) | an error |
| Platform edge height | at least 0.55 m above the rail | § 16(4) | an error |
| Platform edge distance | 1.67 m from the axis, 1.68 m in a curve | ČSN 73 4959, from secondary sources | a warning |
| Ballast under the sleeper | concrete 0.35 m, timber 0.30 m; siding 0.25 m and 0.20 m; the section's sleeper type decides | § 18(5) | an error |
| Ballast crown width | 3.4 m | § 18(7) | an error |
| Free space beside the track | 2.5 m from the axis, 3 m in a station, up to 3.05 m high | § 11(6), (7), former wording | a warning |
| Safe strip along a platform's edge | 0.8 m from the edge holds no object | § 16(1), its width from a secondary source | a warning |
| Buffer stop at a track's end | within 5 m of a siding's free end | typical | a warning |
| Line speed at a level crossing | at most 160 km/h | § 17(5) | an error |
| Protection of a level crossing | warning crosses alone up to 60 km/h | § 4(1), (2) | an error |
| Angle of a level crossing | at least 75° | ČSN 73 6380, from a secondary source | a warning |
| Road width on a level crossing | at least 5 m | ČSN 73 6380, from a secondary source | a warning |
| Road grade at a level crossing | at most 3 % within 4 m of the axis | ČSN 73 6380, from a secondary source | a warning |
| Crossing equipment beside the track | at least 4 m from the axis | ČSN 73 6380 and ČSN 34 2650, from a secondary source | a warning |

A paragraph without a title is one of Vyhl. 177/1995 Sb.

### Trams and trolleybuses

| Mode | Check | Limit | Source | An issue is |
|---|---|---|---|---|
| Tram | Maximum grade | 80 ‰ until 31 December 2026, 90 ‰ from 1 January 2027 | § 54(2) and its change by Vyhl. 237/2026 Sb. | an error |
| Tram | Minimum track spacing | 3 m | § 53(2) | an error |
| Tram | Minimum radius | 25 m | ČSN 73 6412, from a secondary source | a warning |
| Tram | Maximum cant | 150 mm | typical | a warning |
| Tram | Maximum cant deficiency | 100 mm | typical | a warning |
| Tram | Platform edge distance | 1.35 m from the axis | ČSN 73 6425 and ČSN 28 0318, from a secondary source | a warning |
| Tram | Platform edge height | 0.16 m to 0.24 m | ČSN 73 6425, from a secondary source | a warning |
| Trolleybus | Maximum grade of the road | 12 % | § 66(3) | an error |

### What the pack's rules keep clear

The pack's rules read the same limits, so what they place passes its checks:

- A signal, a board or a mast stands at its rule's offset, or further out where the free space or the gauge asks it: a main
  signal 2.9 m from the axis on the open line and 3.3 m in a station range. Set the station ranges in the Inspector:
  the rules follow.
- A board that would stand too close to the next track goes to the outer side of its own track, and the result says so.
- Masts beside a platform stand behind it, and their cantilevers get longer.
- Shelters, lights and name boards keep off the safe strip. What stands on a platform is not measured as beside the track.

A signal or a speed board whose place lies along a platform still stands inside the platform: move the platform's end or
the signal, and set the offset by hand.

### What they do not check

- A crossing with warning crosses alone also needs a low traffic moment, which the model does not hold.
- Two axes that cross at grade count as a crossing without protection until **Systems** places one there. The
  protection is read from what the crossing's rule places: a barrier, a light, else warning crosses.
- The wider spacing of tram tracks in a sharp curve and the spacing of railway tracks in a sharp one are not in
  the packs, nor are the sight triangles at a crossing.
- The limits do not tell a new line from a rebuilt one: the pack holds the milder value, and its note names the
  other.

## The street pack

The second bundled pack is **Czech street and tram signs (cz_street)**. Import it the same way. It holds no rule
pack, so there is nothing to make active: its layout rule reads the tram rule pack of your project.

| Kind | What |
|---|---|
| Road signs | P 4, P 6, P 2, B 20a, B 21a, A 25, A 29, A 30, the distance boards A 31a to A 31c, the warning crosses A 32a and A 32b, IP 6, IP 4b, IP 11a and a direction board |
| Tram items | the stop post with IJ 4d, a stop name board, speed boards and the warning shield, the zone sign, light signals, a switch signal and three overhead line signs |
| Layout rule | `cz_tram_signs`: speed boards, warning shields before a drop of 30 km/h or more, and stop names |

The look and the meaning of the road signs and of the tram light signals follow Vyhl. 294/2015 Sb. The sizes
are typical values, and each says so. The faces are simplified drawings: check a sign against the decree
before you print it. The tram boards differ between networks, so check your operator's own rules.

![All 31 items of the street pack: the road signs in the two upper rows, then the overhead line signs, light signals and speed boards, and below them the stop name board, the stop post, a switch signal and a zone sign](../img/35-street-signs.png)

A sign faces the traffic that runs with the stations. Turn it by 180° for the other direction.

---

Previous: [Section targets and picking the corridor](34-targets-and-picking.md) · [Contents](index.md) · Next:
[Materials and textures](36-materials-and-textures.md)
