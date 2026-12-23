# 35. The Czech heavy-rail pack and where its values come from

[Contents](index.md) · [Česky](../cs/35-czech-pack.md)

The app comes with one catalogue pack of real values: `cz_rail`, Czech heavy-rail sections, items, assemblies,
layout rules and a rule pack. Every value in it names its source, a Czech rule book or standard by its edition
and article, or says that no cited source gives it. This chapter imports the pack and shows where the app shows
those sources: beside a section's parameter, under a check issue and in **Pack details…**. A second pack,
`cz_street`, holds street and tram signs (see [The street pack](#the-street-pack)).

The cited documents are not part of the app. The values were read from the editions the pack names. Check each
value against the edition in force before you rely on it.

## Importing the bundled pack

![The Import pack dialog with its Bundled menu open beside Choose…, listing CZ heavy rail (cz_rail)](../img/35-bundled-menu.png)

1. Press **Import pack…** (see [Catalogue packs and layout rules](33-catalogue-packs.md#importing-a-pack)).
2. Press **Bundled ▾** beside **Choose…**. It lists the packs that come with the app, by title; hold the pointer
   over one for its description.
3. Pick **CZ heavy rail (cz_rail)**. The dialog reads the pack and shows its summary.
4. Tick **Make its rule packs active**, so that `CZ heavy rail` becomes the rule pack of heavy rail, and press
   **Import**.

![The summary of the bundled pack: 8 sections, 11 items, 2 assemblies, 4 layout rules and 1 rule pack, for heavy rail, with Make its rule packs active ticked](../img/35-bundled-summary.png)

The import is the import of any pack: one command, undone with **Undo**, and copied into the project. The
pack's `README.md` lists its files, the sources of its values, the values left typical and its open points.

## What the pack holds

| Kind | What |
|---|---|
| Sections | single track on four rail and sleeper types, double track on two, and station tracks with a 550 mm and a 760 mm platform |
| Items and assemblies | platform slab and canopy, main and dwarf signals, kilometre post, the overhead line's foundation, mast, cantilever, portal beam, dropper and contact wire |
| Layout rules | platform, catenary, main signals and shunting signals |
| Rule pack | cant, cant deficiency, track spacing, slopes, formation and drainage limits, the layout rules' limits, and five recording envelopes as gauges |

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

![The Inspector's section regions with the parameter overrides of the region open: each parameter with its field, the typical ones tagged typical, and fill_slope tagged overridden](../img/35-section-sources.png)

Select a design that uses one of the pack's sections. In the Inspector's section regions, open **Parameter
overrides** of a region:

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

Previous: [Section targets and picking the corridor](34-targets-and-picking.md) · [Contents](index.md)
