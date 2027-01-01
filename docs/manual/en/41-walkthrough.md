# 41. Walkthrough

<!-- written by tools/gen_walkthrough.py from the tutorial's lessons — do not edit by hand -->

[Contents](index.md) · [Česky](../cs/41-walkthrough.md)

These are the lessons of the tutorial inside the app, in the same words. In the app a small card stands beside
the control that each step is about, and the tour goes on by itself once you have done the step.

**To start a lesson**, press **Tutorial** on the Start card, or open **Help ▾** at the right end of the
ribbon. The menu ticks the lessons you have finished.

The first lesson works in the sample. The others work in a practice project, a short tram line, which the app
makes if you do not have it. The project you have open is never touched: before leaving it, the app asks about
unsaved changes.

**When you are stuck**, **Show me** does the step for you, **Skip this step** goes on without it, and **Back**
returns. Escape hides the card, and a small button in the corner of the view brings it back.

## 1. Look around

Open the sample line, move the view, start the train and ride in its cab. (about 3 minutes)

1. **Open the sample line.** The sample is a real railway line, 18 km long, with one train on it. Press **Open
   the sample**. It opens as a new project, so there is nothing you could spoil.
2. **Turn the view.** Hold the left mouse button in the 3D view and drag. The view turns around the train.
3. **Come closer.** Turn the mouse wheel over the view. One way brings you closer, the other takes you farther
   away.
4. **Move the view.** Press the mouse wheel down, hold it and drag. The view moves sideways, up and down.
5. **Start the train.** Press the play button under the view, or the space bar. Under it is the line: the blue
   curve is the train's speed, and the rings are its stops.
6. **Ride in the cab.** Press **Cab**. You see the line as the driver does.
7. **Step out again.** Press **Orbit**. This is the view you started with, the one you will use most.
8. **Choose a look.** Open the menu beside the cameras and choose **Presentation** under **Look**. It adds the
   sky, the sun and real surfaces. For work go back to **Engineering**, which is plain and fast.

![Lesson 1: the card of the step “Turn the view” beside its control](../img/41-look-around.png)

You can move around, play a run and change how it looks. When you leave this card, the view gets back the look
it had before the lesson. Next you will draw a line of your own.

## 2. A line of your own

Start a project at a place, draw a line, set a radius, read the profile and build the track body. (about 5
minutes)

1. **Start a project.** Every line lives in a project, which is one file. Press **New**. If a project is open,
   the app asks about its unsaved changes first.
2. **Say what and where.** Choose the start from a template and the one named tram: it brings radii that suit
   trams. Under **Place** type E 740000 and N 1040000, a spot in Prague. Then press **Create**.
3. **Draw the line.** Click four points in the view, from left to right, so that the line bends twice.
   Double-click where it ends. Backspace takes the last point back.
4. **Pick a bend.** The points you clicked are handles now, and the app has put a curve into each bend. Click
   the handle of the first bend. Its values appear in the panel **Inspector**.
5. **Set a radius.** Type 80 into the field with the radius and press Enter: the curve becomes sharper at
   once. Ctrl+Z takes any change back.
6. **Read the profile.** **Profile** shows the heights along the line, from its start to its end. Move the
   mouse over it: a mark on the track shows which place you are reading.
7. **Ask for the track body.** Until now the line is only a track in the air. A section says what lies under
   and beside it. Press **Build corridor**: the app finds that the line has no section and offers one.
8. **Take the section.** Keep the section that is offered and press **Add a section region**. A region is a
   part of the line with one section; this one covers all of it. The app then builds the body along the whole
   line.
9. **See what you have built.** You are looking from above. Press the left button beside the line and drag
   down to tilt the view. Turn the wheel to come closer.

![Lesson 2: the card of the step “Set a radius” beside its control](../img/41-own-line.png)

You have drawn a line and built its body. **Save** keeps it in a file. The next lessons go on with this
project as long as it is open.

## 3. Section and volumes

Read the cross-section, change it in one part of the line, build again and count the material. (about 4
minutes)

1. **Give the line some ground.** There is nothing to dig yet: this project has no terrain. Press **Show me**:
   the app lays a piece of made-up ground under the line and builds the line again. In your own project you
   bring real ground in with **Import**.
2. **Cut the line across.** **Cross-section** shows the line cut across at one place: the rails, the slab they
   lie in and the ground, which the slopes meet on both sides. Press it.
3. **Move the cut.** The cut stands where you point. Move the mouse along the **Profile** and watch the
   cross-section follow.
4. **Choose a dimension.** Most dimensions of the section can change along the track. In **Inspector** open
   **Parameters** under the line's region, then the group **Formation**. Under **Formation below rail** open
   the small menu and choose **Change from here to there**.
5. **Make a stretch deeper.** The change starts where the cut stands. Type +20 cm as **New value**: over 10 m
   the bottom of the slab sinks from 0.7 m to 0.9 m below the rail, stays there for 30 m and comes back over
   another 10 m. The sentence under the graph says from where to where; then press **Change**.
6. **Build again.** The track body still has the old shape. Press **Build corridor**: only the changed places
   are computed.
7. **Watch the change.** The changed stretch is marked in the **Profile**. Move the mouse slowly along it: in
   the cross-section the bottom of the slab sinks and comes back. Where it sinks or rises, the line under the
   drawing says how deep it is.
8. **Count the material.** Press **Compute quantities**. The app measures the whole line: cut and fill, the
   slab, the rails.
9. **Read the table.** Each row is one kind of work: the earth to dig out and to fill up, the layers, the
   rails. The stretch you made 20 cm deeper adds about 40 m³ to the slab. After a change of the line a dot
   beside the button says that the numbers are old: then compute again.

![Lesson 3: the card of the step “Read the table” beside its control](../img/41-section-and-volumes.png)

You can change one part of the line and see what it costs in material. Next you will put things along the
line.

## 4. Things along the line

Place a lamp, let a rule put up a row of masts, run the checks and go to a place they found. (about 4 minutes)

1. **Open the library.** **Library** holds what stands along a line: lamps, signs, shelters, benches, trees.
   Press it.
2. **Choose a lamp.** Type street lamp into the search field. Then click the first one in the list.
3. **Place it.** Press **Place**, then click close beside the track, at most 20 m from it. The lamp keeps its
   place on the line, so it follows when you move the track. Esc stops placing.
4. **Let a rule do the work.** Nobody places a hundred masts one by one. Press **Catenary**: a rule works out
   where the masts stand and hangs the wire on them.
5. **Put the masts up.** A rule reads its limits, such as the longest span, from a rule pack: press the button
   with the example one. **Whole design** takes the line from end to end. Then press **Place**.
6. **Check the line.** The app compares the line with a rule pack: radii, slopes, distances. It does so by
   itself after every change. **Run checks** does it at once: press it.
7. **Ask too much of it.** Now ask for more than the line can give. In **Inspector** type 60 under **Line
   speed** and press Enter. The curves are too sharp for that speed, and the app finds it by itself.
8. **See what was found.** **Issues** counts what was found. Press it to open the list: errors are red,
   warnings are amber.
9. **Go to the place.** Click an issue in the list: under it you read what is wrong and by how much. **Go to**
   flies to the place.

![Lesson 4: the card of the step “Go to the place” beside its control](../img/41-along-the-line.png)

You can place things by hand and by a rule, and find what is wrong. Next a tram will run on your line.

## 5. Trains and timetables

Compute the run of a tram, watch it, and make a small timetable with a line and its trips. (about 5 minutes)

1. **Ask for a run.** A run is one ride of one vehicle: its speed and time at every metre. Press **Compute
   runs**.
2. **Add a tram.** Open **Add vehicle** and choose a tram. Then press **Compute**. The app works out how it
   speeds up, brakes and takes the bends.
3. **Watch it ride.** Press the play button, or the space bar. The curve beside it shows the speed along the
   way.
4. **Open the timetable.** A run says how one vehicle rides; a timetable says when each one goes. Open the tab
   **Timetable**.
5. **Make a timetable.** Press **New timetable**, keep the name and confirm. The app then asks for the first
   line.
6. **Add a line.** Type the stops, each on its own row, with the minutes from the stop before after a
   semicolon: Mill, then Market; 2, then Station; 3. Then press **Add**.
7. **Fill in the trips.** Press **Add trips**. The app offers a trip every ten minutes from 6:00 to 8:00.
   Press **Add**, and the table fills.
8. **Turn to the vehicles.** The first table has the stops in rows and the trips in columns. The second one
   says which vehicle takes which trip. Open the tab **Vehicle**.

![Lesson 5: the card of the step “Turn to the vehicles” beside its control](../img/41-trains-and-timetables.png)

You can let a vehicle ride and plan its day. **Make duties** would now hand the trips to the vehicles. Next
you will draw the line on paper.

## 6. Drawings and exports

Make drawing sheets, add a key plan, save them as PDF and write the model as IFC. (about 4 minutes)

1. **Ask for the sheets.** The app draws the sheets from the model, so they are never copied by hand. Press
   **Generate set**.
2. **Make the sheets.** The dialog has your line from its start to its end: plan, profile and cross-sections.
   Press **Generate**.
3. **Look at a sheet.** The first sheet already stands in place of the 3D view. Close the dialog and
   double-click another sheet in the list. **Sheets** switches between the drawings and the model.
4. **Add a key plan.** Open **Edit sheet ▾**, then **New viewport**, and choose **Key plan**. Drag a rectangle
   where the sheet has room. The key plan is a small map of the whole line with the place of every plan sheet.
5. **Hand the drawings over.** Press **Export**. It writes PDF, DXF or SVG.
6. **Save a PDF.** Leave **PDF** ticked, choose where the file goes and press **Export**. The files that were
   written then stand in the dialog.
7. **Hand the model over.** IFC is the format in which building programs exchange models. On the tab **Model**
   open the menu **IFC** and choose **Export IFC**.
8. **Write the IFC file.** Choose where the file goes and press **Export**. The app then checks the file and
   lists what it found.

![Lesson 6: the card of the step “Hand the drawings over” beside its control](../img/41-drawings-and-exports.png)

The line is on paper and in a file that others can open. When you leave this card, the 3D view comes back. The
last lesson puts you on the track itself, in a headset.

## 7. Virtual reality

Get the headset ready, learn its buttons and step into the line. (about 4 minutes)

1. **Get the headset ready.** Connect the headset to this computer, start its streaming if it is wireless, and
   switch it on. **Connect a headset** in the menu **Help** helps you get it ready. Without a headset you can
   stop here and come back later.
2. **How you move.** When you walk, push the right stick forward: an arc shows where you will stand. Let go
   and you are there. The same stick pushed to the side turns you.
3. **How you choose.** Point at a button and pull the trigger under your index finger: that is how you press
   everything. The upper button on the left controller, Y, opens and closes the panel. Held for a second it
   brings you back when you are lost.
4. **Step in.** Press **Enter VR** at the right end of the ribbon: the app starts again for VR, and asks about
   unsaved changes first. Then put the headset on. Choose **Show me how** the first time, and **Leave VR**
   when you have seen enough.

![Lesson 7: the card of the step “Get the headset ready” beside its control](../img/41-virtual-reality.png)

That was the last lesson. The manual (F1) has a chapter on each thing you have seen, and the Help menu keeps
the lessons for you.

---

Previous: [How accurate is it?](40-accuracy.md) · Next: [Drainage](42-drainage.md)
