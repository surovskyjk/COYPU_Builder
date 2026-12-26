# 38. Working in a team

[Contents](index.md) · [Česky](../cs/38-working-in-a-team.md)

A project often stands on data that others make: terrain, imagery, point clouds, photogrammetric meshes, drawings and
models. Such a file
can lie outside the project and be linked, as an external reference in a CAD program. This chapter says where the
files are, what others see, and how to share the work.

## Embedded or linked

| | **In the project** (embedded) | **Linked** |
|---|---|---|
| Where the file is | A copy inside the `.coypub` file | Outside it; the project keeps its name, size and checksum |
| The project file | Grows by the size of the file | Stays small |
| When the original changes | Nothing happens | The app says so, and you decide when to take it |
| What others need | The project file only | The project file and the linked file |

The import dialog proposes a choice by size: a file of up to 10 MB is embedded, a larger one is linked. You can
choose the other one there, or change it later. A linked file is never written to, and the project never takes a
changed file by itself.

A photogrammetric mesh often is hundreds of megabytes large, so it is mostly linked. Its `.mtl` file, its pictures and its
offset file are linked with it: share the whole folder. When one of them changes, the mesh is **Changed on disk**.

## The References window

**References** in the **Import** group of the ribbon opens it. When there is no room for the button, it is in the
**More** menu. The **Data sources** window, the menu of a source in the Layers panel and the source's card in the
Inspector lead there too.

![The References window with a source in each state, and the words for the selected one](../img/38-references.png)

The line on top says how large the project file is and how much of it is embedded data. The table lists every
source. Under it you read where the files of the selected one are, who else sees them and what to do.

| Button | What it does |
|---|---|
| **Embed** | Copies the files into the project file. |
| **Link…** | Writes the embedded files to a folder and links them. The folder is `<project>_files` beside the project unless you choose another. |
| **Reload** | Reads a changed file again with the same settings and lists what changed. A point cloud or a photogrammetric mesh is also prepared for display again, even when its file has not changed. **Ctrl+Z** takes it back. |
| **Locate…** | Finds a file that moved. Choose the file or a folder to look in; only a file with the same content is taken, even under another name. |
| **Show in folder** | Opens the file manager where the file is. |
| **Details…** | The document code, revision, status, suitability, discipline, author and a note. All are optional. |
| **Check now** | Looks at every linked file again. The app also does it after opening and when you come back to its window. |

### What the state means

| State | Meaning | What to do |
|---|---|---|
| **Up to date** | The file is there and is the one the project read. | Nothing. |
| **Changed on disk** | Someone saved a new version. The project still shows the earlier content. | **Reload** when you want the new one. |
| **File missing** | The file is not where it was. The project shows what it read before, when it kept that. | **Locate…** |
| **Folder not set** | The link names a folder that this computer has no place for. | **Named folders…** |
| **Place not known** | The file was linked on another computer, outside every shared place. | **Locate…** |
| **Not checked yet** | The file was not looked at, its drive cannot be reached, or another program is using it. | **Check now** |

When a file changed or is not found, the status bar says so. A click on the words opens the window at that
source. The app never stops you with a dialog for it.

## Where to put the files

**In the project's folder.** The simplest way: put the data in a folder beside the project file and link it
there. Whoever gets the whole folder sees everything. Save the project first, since a link is counted from its
folder. The import dialog says so when the project was never saved, and it offers to copy a file from elsewhere
beside the project. **Save As…** to another folder does not take the linked files along; the app names those that
stay behind.

**In a named folder.** Large data often lies on a network drive, which has another letter or path on each
computer. Give it a name in **Settings**, under **Named folders**, for example `projectdata`, and choose the
folder on your computer. The project keeps only the name. Everyone in the team uses the same name and sets their
own place for it.

A file anywhere else can be linked too, but only your computer knows where it is. A project file never holds the
path of a folder on your computer.

## Sharing the work

1. **Divide the project by discipline.** One project file for the track, one for the overhead line, one for the
   drainage. A model of another discipline comes in as a linked IFC file.
2. **One editor per file.** A project file that is open is locked, and a second person can open it only to read.
   Two people do not edit one file at the same time.
3. **Agree on the named folders** and write their names in your project plan.
4. **Fill in the details.** The revision and the status say which state of the data the design stands on:
   *Work in progress*, *Shared*, *Published* or *Archived*.
5. **Reload on purpose.** Read the change report after a reload, then run the checks again.

## Packing a project

**Pack project…** writes a copy of the project with its linked files, to send or to archive. It is in the
**File** group or its **More** menu, and in the References window. Your own project is not changed.

- **One ZIP file** — the project and its files in one file. The receiver unpacks it and opens the project.
- **A folder** — the same in a new or empty folder.
- **A single project file** — everything is embedded in one `.coypub` file, which can be very large.

In the first two the links lead into the pack, and the list `references.json` names every file with its checksum
and its details. A file that is not found is left out, and the dialog says which one and why. The app asks before it
replaces a file, and it never replaces a project that somebody has open. A pack keeps the undo history: it holds the
embedded files of sources you have removed, and the link of a file that was left out, with the names of the folders in it.

---

Previous: [Cables and their wiring](37-cables.md) · Next: [Timetables](39-timetables.md)
