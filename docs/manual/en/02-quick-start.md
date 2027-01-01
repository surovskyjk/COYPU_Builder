# 2. Quick start

[Contents](index.md) · [Česky](../cs/02-quick-start.md)

This chapter is one complete first session: from the empty window to a saved project in which a train runs
along a real line. It uses the sample that comes with the source code, the line Kralupy nad Vltavou –
Neratovice:

```text
<checkout>\backend\tests\fixtures\kralupy\kralupy_neratovice_092.coypu
```

The file is a COYPU project. It contains the alignment (made by COYPU Feeder) and a simulated train run
(computed by COYPU).

Before you start, finish the set-up of [chapter 1](01-installation.md) and create a folder for your own
data outside `<checkout>`, for example `${COYPU_DATA}\Projects`.

## The start card

While no project is open, the 3D view holds the **Start** card:

![The empty window with the Start card in the 3D view: New project, Open, Open the sample and Manual](../img/02-start.png)

- **New project…** starts a project ([chapter 13](13-starting-a-design.md)), and **Open…** opens one you have.
- **Open the sample** opens the sample run of this chapter in one step, in place of steps 3 to 5 below. It is
  there only when the application runs from the source code.
- **Recent projects** lists up to five projects, the newest first. One whose file is gone is marked *(file
  missing)*; a click takes it off the list.
- **Manual (F1)** opens this manual. **F1** does so from any window of the application. The status bar says where
  the manual's file is, in case no program on your computer opens it.

Tab moves between the buttons and Enter presses one. The card goes as soon as a project is open.

## Open the sample run

1. Start the application with `tools\run_dev.ps1`.
2. Wait until the status bar reads **Ready**. With no project open, the commands that need one are
   greyed out, and their tooltips say so.
3. On the ribbon's **Project** tab, click the arrow beside **Open…** and choose **Open run…**.
4. In the file dialog **Open a COYPU run**, go to `<checkout>\backend\tests\fixtures\kralupy`.
5. Select `kralupy_neratovice_092.coypu` and confirm.
6. Wait while the window *Opening kralupy_neratovice_092…* is shown. Then the 3D view shows the track with
   a train on it.

![The COYPU Builder window with the sample run open: ribbon, Layers panel, 3D view with the train on the track, Inspector panel, Ride tab and status bar](../img/02-main-window.png)

*The window after opening the sample run. The train is a generic model made from the vehicle's dimensions
and colour (see [chapter 5](05-kinematic-playback.md#how-the-vehicles-look)).*

Check what the window tells you:

- The header shows the name of the project, *Untitled*, and the status bar its coordinate system, *EPSG:5514*.
- The **Layers** panel lists **Track 1** under **Tracks**.
- The **Inspector** panel shows the project: its name, its coordinate system, the **Base point** and the
  **Contents** (*1 alignment · 2 runs · 0 sources*). The view plays the first run.
- The **Ride** tab under the 3D view shows the run along the line: the curves, the speed, the stops as rings with
  their names, and the total time (*19:19*).

## Play the run

1. Press **Space** (or click the play button in the **Ride** tab). The train starts to move and the
   readout shows the station (*km*), the speed (*v*) and the time (*t*).
2. Open the rate list beside the transport buttons (it reads **1×**) and choose **8×**. The run now plays
   eight times faster.
3. Click anywhere in the strip under the buttons to jump to the moment the train is there.
4. Press **Ctrl+Right** to jump to the next stop.
5. Press **Space** again to pause.

## Look around

1. Drag with the left mouse button in the 3D view to rotate the camera around the train.
2. Turn the mouse wheel to zoom in and out.
3. Drag with the middle mouse button to move the view sideways.
4. Click **Wayside** at the top left of the 3D view (or press **2**). You now stand beside the track and watch the
   train pass.
5. Click **Cab** (or press **3**) for the driver's seat of the leading vehicle, or **In front** (**4**) for the same
   line with nothing in the way.
6. Click **Orbit** (or press **1**) to return to the free camera.

## See the geometry in colour

1. Open the menu **View ▾** beside the cameras.
2. Choose **Diagnostics** in the list. The track is now coloured by curvature, and a legend appears in the
   lower left corner of the 3D view.
3. Open the list again and choose **Gradient** to colour the track by its gradient instead. (The sample line
   has no cant, so **Cant** would only show the note *This line has no cant.*)
4. Open the list once more and choose **Realistic** to return to the normal picture.

## Save the project

1. On the **Project** tab, click the arrow beside **Save** and choose **Save As…** (or press **Ctrl+Shift+S**).
2. In the dialog **Save the project as**, go to your data folder, for example `${COYPU_DATA}\Projects`.
   Do not choose a folder inside `<checkout>`.
3. Type a file name, for example `kralupy`, and confirm. The extension `.coypub` is added for you.
4. Wait for the message **Saved kralupy** in the status bar.

The result is the file `kralupy.coypub`. It holds the alignment, the run and the train, so you no longer
need the `.coypu` file to continue. The window title and the status bar now show the project name
*kralupy*. Next time, open the project with **Open…** (**Ctrl+O**) or from the **Recent** list.

## Where to go next

- Add the landscape around the line: [Terrain, imagery and the ground profile](06-terrain-and-imagery.md).
- Open your own line: [Projects, alignments and the Project Base Point](03-projects-and-alignments.md).
- Learn the playback controls: [Playing a train run](05-kinematic-playback.md).

---

Previous: [Getting it running from source](01-installation.md) · Next:
[Projects, alignments and the Project Base Point](03-projects-and-alignments.md)
