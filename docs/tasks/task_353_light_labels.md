# T-353 The labels of the 3D view in the approved look

Part 7, the last one of the approved main screen (ribbon, 2026-12-31): a label is a flat box with one line of text, in the colours of the
interface, beside its place and joined to it by a slanted leader that ends in a dot. Changes T-275's drawing, not its choice of labels.

## Contract

- **The box** has the surface, the ink and the thin line of the theme (white in the light one, dark in the dark one), and the accent's line
  when its object is selected. It follows a change of the style at once.
- **One line**: the name and, for what the model names, its chainage ("Platform 2, km 15.749"). A label the user stored keeps its second
  line and the dot in its colour, since both are the user's own. The coloured dots of the model's names are gone.
- **The leader** is dark with a light casing, so it shows on grass, on ballast and on both backgrounds (3 : 1). A box stands to the right of
  its place, to the left where the right is taken, and straight above as the last choice. A kilometre always stands straight above.
  A box that is shown keeps its side. No leader crosses another box (T-301) or another leader.
- **The train** of the ride has a label, "Train, km 15.758", on its first vehicle. It moves with the train and is away in the cab and the
  front view. It is a row "Train" of the Labels group in Layers. The chainage is the one the playback holds; nothing is calculated.
- T-275's rules stay: at most 60 labels, none overlapping, under 0.5 ms a frame, one texture.

## Acceptance

- `test_place_labels.gd`: the sides, the slanted leaders, the colours of both styles and their contrast, one line, the train.
- `test_first_look.gd`: the leader against both backgrounds.
- Pictures at 1280 × 720, light and dark, in Czech, with the background the user sees.

## Decisions

- The approved picture shows "Platform 2, 160 m". The label keeps the chainage, which T-275 gives every name; the length is in the properties.
- Names the headset shows are not part of this: the layer draws over the desktop view only.
