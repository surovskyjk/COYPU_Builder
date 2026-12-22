# ADR 0030 — Values and their sources: a `sources` map in every definition, and the source shown where a design is checked

Status: accepted (2026-12-22, T-266). It builds on ADRs 0016 (definition files and their hashes), 0018 (sections),
0019 (keyed messages), 0021 (rule packs and checks), 0022 (placed objects, generators and catalogue packs) and
0001 (the client shows what the backend gives). It amends none of them; it adds an optional key to the five
definition kinds and three fields to a check issue.

## Context

A designer checks a design against the rules of a railway authority. A section's ballast slope, a rule pack's
cant limit or a gauge outline is worth only as much as the document it comes from. Until T-266 a definition
could say where a value came from only in a YAML comment, which the loaders drop: the app could not show it,
and a value no document gives looked like one that a document does. A check issue named the measured value
and the limit, but not which limit, so a designer could not trace the rule behind it.

On 2026-12-22 the user allowed the Czech heavy-rail pack into the repository on one condition: values and
short references only, never a document, a figure, a page image or a quoted passage. The references are
what a designer needs to check a value against the edition in force.

## Options compared

| Option | For | Against |
|---|---|---|
| Comments, as before | nothing to build | lost on load; the app cannot show them; no check that a reference names a real value |
| A source beside each value (`ballast_slope: {value: 1:1.25, source: …}`) | the reference sits by its value | changes the shape of every value in five schemas, and so every existing file's meaning and every reader |
| **A top-level `sources:` map keyed by the value's name or path** | optional, so a file without it loads and hashes as before; one key in each schema; the loaders already name every value by a path | the reference sits apart from its value; a key must be checked against the file |
| A side file per pack | definitions untouched | a definition copied alone loses its sources; two files to keep in step |

## Decision

1. **The map.** Each of the kinds `section/1`, `rules/1`, `item/1`, `assembly/1` and `layout/1` takes an
   optional top-level `sources:` map. The schemas stay `coypu/<kind>/1`. A key names a value the file defines:
   - a section: a parameter's name (`ballast_slope`);
   - a rule pack: a common limit as `<limit>` (`cant.max`), a band's limit as `bands.<v_max_kmh>.<limit>`
     (`bands.160.radius.min`), a gauge as `gauges.<name>`; `gauge.default` and an `x_` extension are limits too;
   - an item, an assembly, a layout rule: the field path the loader names in its errors (`parameters/height`).
2. **An entry** is a string, the reference, or a map of `ref` (string), `typical` (boolean) and `note` (string).
   `typical: true` marks a value that no cited source gives; it may have no `ref`. Limits: `ref` at most 200
   characters, `note` at most 500, at most 1024 entries in a file (`coypu_design.sources`).
3. **A key that names no value is refused** with the keyed error `sources.unknown_key` and the key's line and
   column. A file without `sources` loads, sweeps and hashes exactly as before; the built-in example files
   carry no `sources` and stay byte-identical.
4. **Issues name their limit.** `Issue` and `CheckIssueDTO` gain `rule` (the key of the pack entry the issue is
   compared against, as in 1, or `""` for an issue of no pack limit), `source`, `typical` and `source_note`
   (that entry, from the pack that checked the mode). The check family fills `rule` (`Context.rule`,
   `Context.gauge_rule`); the registry fills the rest from the pack (`registry.sourced`). A gauge issue's rule
   is `gauges.<outline>`, not `clearance.min`: the outline is what the object infringes.
5. **The app shows sources; it never edits them.** The Issues panel shows the rule and its source under an
   issue's message, one line cut with an ellipsis, and the whole reference and note in the tooltip. **Pack
   details…** of the Checks group lists the active pack's limits and gauges with their sources
   (`rules.details`), with Copy as tab-separated text. The section regions panel and the Inspector of a placed
   item or assembly show a parameter's source as a tooltip, a "typical" tag, and "overridden" when the region's
   or the object's own value replaces the sourced one; the source stays that of the definition. A typical value
   reads "typical value" everywhere.
6. **Exports.** Check issues leave the app as BCF topics (`review_bcf`) and the MCP resource `coypu://issues`;
   the BCF description gains "Rule:" and "Source:" lines, the resource the fields. A tabular check report
   would take Rule and Source columns.
7. **Bundled packs.** A catalogue pack may ship with the app under `coypu_design/packs/<name>/`, in the folder
   layout of ADR 0022 §3; `catalogue.bundled_packs` lists them with a title and a description, and Import
   pack… offers them beside Choose…. Importing one is the import of that folder. The first is `cz_rail`.
8. **What a source may hold.** A reference names a document, its edition and the article, table, figure or
   annex. No document, figure, page image, table as a whole or quoted passage enters the repository, and a
   bundled pack says nothing of who built it or from whose copies. Its README says the cited documents are not
   included, names the editions read, and tells the designer to check each value against the edition in force.

## Consequences

- A value's provenance survives a copy, an import and a project file: it is part of the definition's text and
  so of its hash.
- A designer sees which rule an issue breaks and where it comes from, without leaving the app.
- An outline read off a drawing is a point list like any other; its source says it was read off the
  dimensioned drawing, and a dimension the drawing lacks is typical.
- The other places that list parameters (the section parameter form, the assembly editor, the layout-rule
  dialog) do not show sources yet; the wire carries them for the section list, the catalogue's parameters and
  the layout rules' parameters.
- A key is checked against the file only by name: a source cannot say which band speed it holds for beyond its
  key, and a band renamed leaves its source behind as an unknown key, which the loader refuses.
