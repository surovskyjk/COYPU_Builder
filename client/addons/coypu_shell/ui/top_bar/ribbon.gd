class_name Ribbon
extends PanelContainer
## The command strip of the shell (T-140): a header with the tabs over one row of commands in the Engineering style, one floating row in the
## Sandbox style. Both are this one node built from one command list ([method default_commands]) and one arrangement ([RibbonRows], T-347);
## only [method set_compact] differs.
##
## Adding a command is adding one dictionary to the list and its id to [RibbonRows]. Another addon brings its commands with [method
## add_group]. A command in a menu keeps its button, parked out of sight: the button holds the command's state, and the menu reads it
## ([RibbonMenu]). A row wider than the window moves its last entries into "More ▾".
##
## A command with `"route": &"shell"` takes its shortcut from [UiShell], which decides when it may fire (not while a text
## field or a dialog has the focus). `"icon_only"` commands show only their icon in the compact (Sandbox) style, with the tooltip.
##
## Every command carries a tooltip and a keyboard shortcut taken from an input action in `project.godot`
## (rebindable there); the tooltip prints the key. The ribbon owns no behaviour: pressing a button emits
## [signal command_invoked] and [UiShell] routes it. The camera buttons are a toggle group that follows
## [method set_camera_mode] (the shell calls it from [signal EventBus.camera_changed], so a key press shows
## up here too). They stand in [method view_bar], which the shell puts over the 3D view.

signal command_invoked(id: StringName)
## The field of the header was pressed, which opens the command field (T-352).
signal search_requested
## The Mode menu chose `mode` (a [ViewState] mode). The shell sets [Session.view] and keeps the user's choice (T-144 A).
signal view_mode_chosen(mode: StringName)
## The Mode menu chose a Diagnostics quantity or scale (T-144 C).
signal view_quantity_chosen(quantity: StringName)
signal view_scale_chosen(scale: StringName)
## The Look menu chose a look (T-234): the shell sets it and keeps the choice.
signal look_chosen(look: StringName)
## The Look menu's "Show editing overlays" was ticked or cleared (T-234).
signal overlays_chosen(on: bool)
## The Look menu's "Show ground grid" was ticked or cleared (T-306).
signal ground_grid_chosen(on: bool)
## The variant switcher's "Variants…" was pressed (T-182): the shell opens the Variants dialog.
signal variants_requested()

const LOGO := preload("res://addons/coypu_core/look/logo/builder.svg")
const LOGO_PX := 28.0
## The field of the header that opens the command field.
const SEARCH_PX := 236.0
const PROJECT_NAME_PX := 160.0
## Marks a control that stands in a row, a menu bar or the header, and goes back to where it is parked when the ribbon is arranged again.
const PLACED := &"placed"
## The room the floating ribbon keeps at each side of the window.
const COMPACT_SPARE_PX := 12.0
const ICON_DIR := "res://addons/coypu_shell/assets/icons/"

## The groups of commands: a name for what an addon brings, and for the File commands, which wait together while a project opens.
const FILE_GROUP := &"file"
const ALIGNMENT_GROUP := &"alignment"
const RUNS_GROUP := &"runs"
const REVIEW_TOPICS_GROUP := &"review_topics"
const QUANTITIES_GROUP := &"quantities"
const MEASURE_GROUP := &"measure"
const LIBRARY_GROUP := &"library"
const SNAP_GROUP := &"snap"
const STRUCTURES_GROUP := &"structures"
const SECTIONS_GROUP := &"sections"
const SYSTEMS_GROUP := &"systems"
const CABLES_GROUP := &"cables"
const DRAINAGE_GROUP := &"drainage"
const JUNCTION_FAMILY_GROUP := &"junction_family"
const JUNCTION_TOOLS_GROUP := &"junction_tools"
const TOPOLOGY_GROUP := &"topology"
const OUTPUT_GROUP := &"output"
const IFC_GROUP := &"ifc"
const SHEETS_GROUP := &"sheets"
const XR_GROUP := &"xr"

## The tabs (T-347): the project and its files, the alignment with its junctions and its corridor, the model, the checks with the quantities,
## the runs, and the drawings.
const TAB_HOME := &"home"
const TAB_CONSTRUCT := &"construct"
const TAB_MODEL := &"model"
const TAB_REVIEW := &"review"
const TAB_ANIMATE := &"animate"
const TAB_DRAWINGS := &"drawings"
const TAB_ORDER: Array[StringName] = [TAB_HOME, TAB_CONSTRUCT, TAB_MODEL, TAB_REVIEW, TAB_ANIMATE, TAB_DRAWINGS]

const CMD_UNDO := &"edit.undo"
const CMD_REDO := &"edit.redo"
const CMD_SELECT := &"tool.select"
const CMD_STAGES := &"variant.stages"
const CMD_FILE_NEW := &"file.new"
const CMD_FILE_OPEN := &"file.open"
const CMD_FILE_SAVE := &"file.save"
const CMD_FILE_SAVE_AS := &"file.save_as"
const CMD_FILE_PACK := &"file.pack"
const CMD_FILE_OPEN_RUN := &"file.open_run"
const CMD_FILE_RECENT := &"file.recent"
const CMD_IMPORT_SOURCES := &"import.sources"
const CMD_REFERENCES := &"import.references"
const CMD_EXPORT_ENVELOPE := &"corridor.export_envelope"
const CMD_EDIT_DESIGN := &"alignment.edit_design"
const CMD_DRAW_DESIGN := &"alignment.draw_design"
const CMD_IMPORT_CSV := &"alignment.import_csv"
const CMD_EXPORT_CSV := &"alignment.export_csv"
const CMD_ADD_PARALLEL := &"alignment.add_parallel"
const CMD_PLACE_STRUCTURE := &"structure.place"
const CMD_BUILD_CORRIDOR := &"corridor.build"
const CMD_CROSS_SECTION := &"corridor.cross_section"
const CMD_RUNS_COMPUTE := &"runs.compute"
const CMD_OUTPUT := &"output.mode"
const CMD_MEASURE := &"review.measure"
const CMD_LIBRARY := &"model.library"
const CMD_PLACE := &"model.place"
const CMD_ARRAY := &"model.array"
const CMD_SCATTER := &"model.scatter"
const CMD_IMPORT_MODEL := &"model.import_model"
const CMD_IMPORT_PACK := &"file.import_pack"
const CMD_ADD_LABEL := &"model.add_label"
const CMD_SNAP_TRACK := &"model.snap_track"
const CMD_SNAP_HEIGHT := &"model.snap_height"
const CMD_SNAP_ATTACH := &"model.snap_attach"
## The IFC menu's entries. They are not ribbon buttons: [UiShell]'s IFC menu routes them as commands.
const CMD_IFC_EXPORT := &"ifc.export"
const CMD_GLTF_EXPORT := &"gltf.export"
const CMD_IFC_IMPORT_ALIGNMENTS := &"ifc.import_alignments"
## The Drawings group's commands (T-221 A). [SheetsEditor] routes them; Sheets is a check button that shows or hides the Sheets page.
const CMD_SETTING_OUT := &"model.setting_out"
const CMD_SHEETS := &"sheets.page"
const CMD_SHEETS_GENERATE := &"sheets.generate_set"
const CMD_SHEETS_NEW_SHEET := &"sheets.new_sheet"
const CMD_SHEETS_EXPORT := &"sheets.export"
const CMD_MODEL_DXF := &"model.export_dxf"
const CMD_SHEETS_IMPORT_TEMPLATE := &"sheets.import_template"
const CMD_JUNCTION_TURNOUT := &"junction.turnout"
const CMD_JUNCTION_CROSSOVER := &"junction.crossover"
const CMD_JUNCTION_SCISSORS := &"junction.scissors"
const CMD_JUNCTION_DIAMOND := &"junction.diamond"
const CMD_JUNCTION_SLIP := &"junction.slip"
const CMD_JUNCTION_IMPORT_FAMILY := &"junction.import_family"
const CMD_TOPOLOGY_VALIDATE := &"junction.validate_topology"
const CMD_CAMERA_ORBIT := &"view.camera_orbit"
const CMD_CAMERA_WAYSIDE := &"view.camera_wayside"
const CMD_CAMERA_CAB := &"view.camera_cab"
const CMD_CAMERA_FRONT := &"view.camera_front"
const CMD_CAMERA_PLAN := &"view.camera_plan"
const CMD_VIEW_MODE := &"view.mode"
## The Look section of the Mode menu (T-234): its two radio items, and the editing-overlays check item after them.
const LOOK_ITEMS: Array[StringName] = [ViewState.ENGINEERING, ViewState.PRESENTATION]
const OVERLAYS_ITEM := &"overlays"
const GROUND_GRID_ITEM := &"ground_grid"
const CMD_SOURCE_BOUNDARIES := &"view.source_boundaries"
const CMD_LOOK := &"app.look"
const CMD_SETTINGS := &"app.settings"

## The Mode menu's mode items, in order, which V cycles through too (Realistic, Wireframe, X-ray, Diagnostics; T-144 A to C).
const VIEW_MODE_ITEMS: Array[StringName] = [
	ViewState.REALISTIC, ViewState.WIREFRAME, ViewState.XRAY, ViewState.DIAGNOSTICS, ViewState.CHECKS,
]
## The Diagnostics radio groups (T-144 C), under a separator after the modes: what is drawn, then how it is coloured.
const QUANTITY_ITEMS: Array[StringName] = [ViewState.CURVATURE, ViewState.CANT, ViewState.GRADIENT]
const SCALE_ITEMS: Array[StringName] = [ViewState.RAMP, ViewState.LIMITS]
## What follows a Mode label on the button, to show that it opens a menu.
const MENU_MARK := " ▾"
const MORE_ICON := "file_more"
## The tools of which one is on at a time: Select is on while none of them is, and ends the one that is.
const TOOLS: Array[StringName] = [
	CMD_EDIT_DESIGN, CMD_DRAW_DESIGN, CMD_MEASURE, CMD_PLACE, CMD_ARRAY, CMD_SCATTER, CMD_ADD_LABEL, CMD_PLACE_STRUCTURE, CMD_JUNCTION_TURNOUT,
	CMD_JUNCTION_CROSSOVER, CMD_JUNCTION_SCISSORS, CMD_JUNCTION_DIAMOND, CMD_JUNCTION_SLIP, &"cables.route", &"drainage.draw",
]

## camera command id -> CameraManager.Mode value
const CAMERA_COMMANDS := {
	CMD_CAMERA_ORBIT: CameraManager.Mode.ORBIT,
	CMD_CAMERA_WAYSIDE: CameraManager.Mode.WAYSIDE,
	CMD_CAMERA_CAB: CameraManager.Mode.CAB,
	CMD_CAMERA_FRONT: CameraManager.Mode.FRONT,
	CMD_CAMERA_PLAN: CameraManager.Mode.PLAN,
}

## The commands that work with no project open (T-299). Draw design is one: it opens New project first. Every other command is disabled
## until there is a project, and its tooltip says so.
const WITHOUT_PROJECT: Array[StringName] = [
	CMD_FILE_NEW, CMD_FILE_OPEN, CMD_FILE_OPEN_RUN, CMD_FILE_RECENT, CMD_DRAW_DESIGN, CMD_SNAP_TRACK, CMD_SNAP_HEIGHT, CMD_SNAP_ATTACH,
	CMD_CAMERA_ORBIT, CMD_CAMERA_WAYSIDE, CMD_CAMERA_CAB, CMD_CAMERA_FRONT, CMD_CAMERA_PLAN, CMD_VIEW_MODE, CMD_SOURCE_BOUNDARIES,
	CMD_SETTINGS, CMD_LOOK, CMD_SELECT, &"app.help", &"vr.enter", &"vr.leave", &"vr.connect",
]
const NO_PROJECT_ALPHA := 0.5

var _commands: Array[Dictionary] = []
var _project_open := true
var _switched_off := {}             # command id -> true: disabled by its owner, whether a project is open or not
var _buttons := {}                  # command id -> Button: the commands of [method default_commands]
var _search: Button                 # the field of the header
var _reader: RibbonMenu             # lists the commands of a control for [method findable]
var _controls := {}                 # id -> Control: every command, those of other addons included
var _holders := {}                  # group id -> Control: what another addon brought
var _park := Control.new()          # the controls that stand in a menu
var _camera_group := ButtonGroup.new()
var _layout: BoxContainer
var _header: PanelContainer
var _header_parts: Array[Control] = []  # what the compact ribbon leaves out of the header
var _project_name: Label
var _line: HBoxContainer            # the rows, then what stands at the right end of every tab
var _line_margin: MarginContainer
var _end: HBoxContainer
var _tab_group := ButtonGroup.new()
var _tab_buttons := {}              # tab id -> Button
var _tab_rows := {}                 # tab id -> HBoxContainer of its entries
var _more := {}                     # tab id -> RibbonMenu: what the row has no room for
var _active_tab: StringName = TAB_HOME
var _compact := false
var _icon_px := 18
var _view_mode: StringName = ViewState.REALISTIC
var _look: StringName = ViewState.ENGINEERING
var _show_overlays := false
var _view_quantity: StringName = ViewState.CURVATURE
var _view_scale: StringName = ViewState.RAMP
var _view_bar := HBoxContainer.new()
var _variant_picker: VariantPicker
var _checks_group: ChecksGroup
## The compact ribbon's tab headers as one menu (T-188, contract 9): it names the current tab and lists the tabs.
var _tab_menu: MenuButton
var _look_menu := LookMenu.new()  # T-362; kept as the Help menu is
var _help := HelpMenu.new()  # T-323; one for the ribbon's life, so a rebuild keeps its sources
var _fit_queued := false


## The commands this task ships. `action` is the input action that gives the shortcut; `toggle` marks a
## state button. Later tasks append their own (Open/Save in `file`, and the rest of the groups, ...).
static func default_commands() -> Array[Dictionary]:
	return [
		{
			"id": CMD_FILE_NEW, "group": FILE_GROUP, "label": TranslationServer.translate("New"), "full": TranslationServer.translate("New project…"), "short": TranslationServer.translate("New"), "icon": "file_new",
			"action": "shell_new", "route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Close the open project and start an empty one. Unsaved changes are asked about first."),
		},
		{
			"id": CMD_FILE_OPEN, "group": FILE_GROUP, "label": TranslationServer.translate("Open…"), "short": TranslationServer.translate("Open"), "icon": "file_open",
			"action": "shell_open", "route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Open a COYPU Builder project file (.coypub). Unsaved changes are asked about first."),
		},
		{
			"id": CMD_FILE_SAVE, "group": FILE_GROUP, "label": TranslationServer.translate("Save"), "short": TranslationServer.translate("Save"), "icon": "file_save",
			"action": "shell_save", "route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Save the project to its file. A project never saved asks for a name first."),
		},
		{
			"id": CMD_FILE_SAVE_AS, "group": FILE_GROUP, "label": TranslationServer.translate("Save As…"), "short": TranslationServer.translate("Save As"), "icon": "file_save_as",
			"action": "shell_save_as", "route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Save the project to a new .coypub file, which then becomes the project's file."),
		},
		{
			"id": CMD_FILE_PACK, "group": FILE_GROUP, "label": TranslationServer.translate("Pack…"), "full": TranslationServer.translate("Pack project…"), "short": TranslationServer.translate("Pack"),
			"icon": "file_pack", "route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Write the project with its linked files as a ZIP file, a folder or one project file, to send to someone else."),
		},
		{
			"id": CMD_FILE_OPEN_RUN, "group": FILE_GROUP, "label": TranslationServer.translate("Open run…"), "full": TranslationServer.translate("Open a COYPU run…"), "short": TranslationServer.translate("Run"),
			"icon": "file_run",
			"route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Open a COYPU run (.coypu) as a new project and import it. Unsaved changes are asked about first."),
		},
		{
			"id": CMD_FILE_RECENT, "group": FILE_GROUP, "label": TranslationServer.translate("Recent"), "full": TranslationServer.translate("Recent files ▸"), "short": TranslationServer.translate("Recent"),
			"icon": "file_recent",
			"route": &"shell", "icon_only": true,
			"tip": TranslationServer.translate("Reopen one of the last eight project files."),
		},

		{
			"id": CMD_IMPORT_SOURCES, "group": &"import", "label": TranslationServer.translate("Import…"), "full": TranslationServer.translate("Import terrain or imagery…"), "short": TranslationServer.translate("Import"),
			"icon": "import_sources", "action": "shell_import_sources",
			"tip": TranslationServer.translate("Import terrain or imagery from files: inspect them, confirm the settings, then import."),
		},
		{
			"id": CMD_REFERENCES, "group": &"import", "label": TranslationServer.translate("References"), "short": TranslationServer.translate("References"),
			"icon": "references",
			"tip": TranslationServer.translate("All sources of the project: where their files are, their size, and whether they changed. Embed, link, reload or find them here."),
		},
		{
			"id": CMD_EXPORT_ENVELOPE, "group": &"corridor", "label": TranslationServer.translate("Export envelope…"), "full": TranslationServer.translate("Export corridor envelope…"),
			"short": TranslationServer.translate("Envelope"), "icon": "export_envelope", "action": "shell_export_envelope",
			"tip": TranslationServer.translate("Write the corridor buffer as GeoJSON or Shapefile, to find terrain and imagery sheets."),
		},
		{
			"id": CMD_EDIT_DESIGN, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Edit design"), "short": TranslationServer.translate("Edit"),
			"icon": "alignment_design", "check": true,
			"tip": TranslationServer.translate("Edit the selected alignment design: drag a PI in the 3D view, or type its values in the Inspector. Esc leaves."),
		},
		{
			"id": CMD_DRAW_DESIGN, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Draw design"), "short": TranslationServer.translate("Draw"),
			"icon": "draw_design", "check": true,
			"tip": TranslationServer.translate("Draw a new design: click its points in the 3D view, double-click or press Enter to finish. Backspace removes the last point, Esc cancels."),
		},
		{
			"id": CMD_IMPORT_CSV, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Import CSV…"), "full": TranslationServer.translate("Import PIs and VPIs from CSV…"),
			"short": TranslationServer.translate("CSV in"), "icon": "csv_import",
			"tip": TranslationServer.translate("Read the PIs and VPIs of a design from CSV files: a new design, or the selected design's replaced."),
		},
		{
			"id": CMD_EXPORT_CSV, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Export CSV…"), "full": TranslationServer.translate("Export PIs and VPIs to CSV…"),
			"short": TranslationServer.translate("CSV out"), "icon": "csv_export",
			"tip": TranslationServer.translate("Write the PIs and VPIs of the selected design to CSV files."),
		},
		{
			"id": CMD_ADD_PARALLEL, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Parallel track…"),
			"full": TranslationServer.translate("Add parallel track…"), "short": TranslationServer.translate("Parallel"), "icon": "parallel_track",
			"tip": TranslationServer.translate("Add a track derived from the selected design, on its left or right at a spacing: it follows every edit of the design until it is detached."),
		},
		{
			"id": CMD_CAMERA_PLAN, "group": ALIGNMENT_GROUP, "label": TranslationServer.translate("Plan view"), "short": TranslationServer.translate("Plan"),
			"icon": "camera_plan", "toggle": true,
			"tip": TranslationServer.translate("Look straight down, north up, with the chainage and the curves labelled. Middle-drag or Space+drag pans, the wheel zooms. Orbit returns to 3D."),
		},
		{
			"id": CMD_PLACE_STRUCTURE, "group": STRUCTURES_GROUP, "label": TranslationServer.translate("Structure…"),
			"full": TranslationServer.translate("Place a structure…"), "short": TranslationServer.translate("Structure", "compact ribbon"), "icon": "structure_bridge",
			"check": true,
			"tip": TranslationServer.translate("Place a bridge, tunnel, culvert or wall on the selected design: pick its family, then click its start and its end on the track. Esc cancels."),
		},
		{
			"id": CMD_BUILD_CORRIDOR, "group": SECTIONS_GROUP, "label": TranslationServer.translate("Build corridor"),
			"short": TranslationServer.translate("Build"), "icon": "corridor_build", "icon_only": true,
			"tip": TranslationServer.translate("Build the corridor of the selected design from its sections: its surfaces in 3D and its volumes. Press again to cancel."),
		},
		{
			"id": CMD_CROSS_SECTION, "group": SECTIONS_GROUP, "label": TranslationServer.translate("Cross-section"),
			"short": TranslationServer.translate("Section"), "icon": "cross_section", "check": true, "icon_only": true,
			"tip": TranslationServer.translate("Show the cross-section at the cursor's station. The wheel steps along the track, Shift+wheel by 100 m."),
		},
		{
			"id": CMD_MEASURE, "group": MEASURE_GROUP, "label": TranslationServer.translate("Measure", "ribbon command"),
			"short": TranslationServer.translate("Measure", "ribbon command"), "icon": "measure", "action": "tool_measure", "check": true,
			"tip": TranslationServer.translate("Measure distances, paths, areas and offsets in the 3D or the plan view, snapped to tracks, structure ends and objects. Esc cancels, a second Esc leaves."),
		},
		{
			"id": CMD_RUNS_COMPUTE, "group": RUNS_GROUP, "label": TranslationServer.translate("Compute runs"),
			"short": TranslationServer.translate("Compute"), "icon": "runs_compute",
			"tip": TranslationServer.translate("Run the shared COYPU engines on the selected alignment with the project's vehicles. Press again to cancel."),
		},
		{
			"id": CMD_OUTPUT, "group": OUTPUT_GROUP, "label": TranslationServer.translate("Output"),
			"short": TranslationServer.translate("Output"), "icon": "output_render", "check": true,
			"tip": TranslationServer.translate("Render stills, 360° panoramas and camera-path videos of the view, once the view has settled."),
		},
		{
			"id": CMD_LIBRARY, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Library"),
			"short": TranslationServer.translate("Library"), "icon": "library", "check": true,
			"tip": TranslationServer.translate("Show the library: search the items and assemblies, filter them by kind and mode, and mark favourites."),
		},
		{
			"id": CMD_PLACE, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Place"),
			"full": TranslationServer.translate("Place an object"), "short": TranslationServer.translate("Place"), "icon": "place_object", "check": true,
			"tip": TranslationServer.translate("Place the chosen library item: click to place it, Ctrl+click to place another. R turns it, H changes the height reference, Esc ends."),
		},
		{
			"id": CMD_ARRAY, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Array"),
			"full": TranslationServer.translate("Array along a track"), "short": TranslationServer.translate("Array"), "icon": "array_objects", "check": true,
			"tip": TranslationServer.translate("Place the chosen item along a track: click the start and the end, set the side, offset and spacing, then press Enter."),
		},
		{
			"id": CMD_SCATTER, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Scatter"),
			"full": TranslationServer.translate("Scatter in an area"), "short": TranslationServer.translate("Scatter"), "icon": "scatter_objects", "check": true,
			"tip": TranslationServer.translate("Scatter the chosen item in an area: click its corners, press Enter to close it, set the density, then press Enter again."),
		},
		{
			"id": CMD_IMPORT_MODEL, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Import…"), "in_menu": TranslationServer.translate("Import a model…"),
			"full": TranslationServer.translate("Import a model…"), "short": TranslationServer.translate("Import"), "icon": "import_model",
			"icon_only": true,
			"tip": TranslationServer.translate("Import a 3D model (glTF, GLB, OBJ or IFC) into the library, with its licence and attribution."),
		},
		{
			"id": CMD_IMPORT_PACK, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Import pack…"),
			"short": TranslationServer.translate("Pack"), "icon": "import_pack",
			"tip": TranslationServer.translate("Import a catalogue pack, a folder or a ZIP of sections, items, assemblies, layout rules and rule packs, into the project."),
		},
		{
			"id": CMD_ADD_LABEL, "group": LIBRARY_GROUP, "label": TranslationServer.translate("Label"),
			"full": TranslationServer.translate("Add a place label"), "short": TranslationServer.translate("Label"), "icon": "add_label", "check": true,
			"icon_only": true,
			"tip": TranslationServer.translate("Name a place in the 3D view: click it, then type its name. On a track the label follows the design. Esc ends."),
		},
		{
			"id": CMD_SNAP_TRACK, "group": SNAP_GROUP, "label": TranslationServer.translate("Track"),
			"full": TranslationServer.translate("Snap to tracks"), "short": TranslationServer.translate("Track"), "icon": "snap_track", "check": true,
			"tip": TranslationServer.translate("Snap the pointer to the nearest track within 20 m."),
		},
		{
			"id": CMD_SNAP_HEIGHT, "group": SNAP_GROUP, "label": TranslationServer.translate("Height"),
			"full": TranslationServer.translate("Height reference"), "short": TranslationServer.translate("Height"), "icon": "snap_height",
			"tip": TranslationServer.translate("The height an object is placed at: the item's own, the top of rail, the formation, the ground, or the pointer's. H changes it."),
		},
		{
			"id": CMD_SNAP_ATTACH, "group": SNAP_GROUP, "label": TranslationServer.translate("Attach"),
			"full": TranslationServer.translate("Snap to attach points"), "short": TranslationServer.translate("Attach"), "icon": "snap_attach", "check": true,
			"tip": TranslationServer.translate("Snap to an attach point of a placed object within 0.5 m, such as a mast's bracket."),
		},
		{
			"id": CMD_IFC_EXPORT, "group": IFC_GROUP, "label": TranslationServer.translate("Export IFC…"), "short": TranslationServer.translate("IFC"), "icon": "ifc_export",
			"tip": TranslationServer.translate("Write the IFC 4.3 file of a variant, then check it offline: its products, the kinds left unmapped and the findings."),
		},
		{
			"id": CMD_GLTF_EXPORT, "group": IFC_GROUP, "label": TranslationServer.translate("Export glTF…"), "short": "glTF", "icon": "drawing_export",
			"tip": TranslationServer.translate("Write the 3D model with its colours as one .glb file, whole or along a stretch, for a viewer or another 3D program."),
		},
		{
			"id": CMD_SETTING_OUT, "group": IFC_GROUP, "label": TranslationServer.translate("Setting-out table…"), "short": TranslationServer.translate("Setting-out table…"), "icon": "csv_export",
			"tip": TranslationServer.translate("Write the coordinates and heights of a track's main points, or of points at an interval, as a table for the surveyor."),
		},
		{
			"id": CMD_IFC_IMPORT_ALIGNMENTS, "group": IFC_GROUP, "label": TranslationServer.translate("Import IFC alignments…"), "short": TranslationServer.translate("Import IFC alignments…"), "icon": "import_model",
			"tip": TranslationServer.translate("Import the alignments of an IFC 4.3 file. Importing the same file again replaces them and shows what changed."),
		},
		{
			"id": CMD_STAGES, "group": &"variant", "label": TranslationServer.translate("Stages…"), "short": TranslationServer.translate("Stages…"), "icon": "variants",
			"tip": TranslationServer.translate("Create, rename, order and delete the project's construction stages."),
		},
		{
			"id": CMD_SELECT, "group": &"tools", "label": TranslationServer.translate("Select", "ribbon command"), "short": TranslationServer.translate("Select", "ribbon command"),
			"icon": "select", "icon_only": true,
			"tip": TranslationServer.translate("Click an object to select it. Ends the tool that is on, as Esc does."),
		},
		{
			"id": CMD_UNDO, "group": &"history", "label": TranslationServer.translate("Undo"), "short": TranslationServer.translate("Undo"), "icon": "undo", "keys": "Ctrl+Z",
			"tip": TranslationServer.translate("Takes the last change of the project back. The tab History lists all of them."),
		},
		{
			"id": CMD_REDO, "group": &"history", "label": TranslationServer.translate("Redo"), "short": TranslationServer.translate("Redo"), "icon": "redo", "keys": "Ctrl+Y",
			"tip": TranslationServer.translate("Makes the change again that was taken back."),
		},
		{
			"id": CMD_JUNCTION_IMPORT_FAMILY, "group": JUNCTION_FAMILY_GROUP, "label": TranslationServer.translate("Import family…"),
			"full": TranslationServer.translate("Import a junction family…"), "short": TranslationServer.translate("Import"), "icon": "junction_family_import",
			"icon_only": true,
			"tip": TranslationServer.translate("Read a junction family file (coypu/junction/1) into the project, so that it can be placed."),
		},
		{
			"id": CMD_JUNCTION_TURNOUT, "group": JUNCTION_TOOLS_GROUP, "label": TranslationServer.translate("Turnout"),
			"short": TranslationServer.translate("Turnout"), "icon": "junction_turnout", "check": true,
			"tip": TranslationServer.translate("Place a turnout of the chosen family: point at a track, and the side you point at gives the hand. Tab turns the direction, Shift snaps to 0.1 m, Alt does not snap. Click to place, Esc ends."),
		},
		{
			"id": CMD_JUNCTION_CROSSOVER, "group": JUNCTION_TOOLS_GROUP, "label": TranslationServer.translate("Crossover", "ribbon command"),
			"short": TranslationServer.translate("Crossover", "ribbon command"), "icon": "junction_crossover", "check": true,
			"tip": TranslationServer.translate("Place a crossover: click the first track at the station, then point at the second track and click. Esc ends."),
		},
		{
			"id": CMD_JUNCTION_SCISSORS, "group": JUNCTION_TOOLS_GROUP, "label": TranslationServer.translate("Scissors"),
			"short": TranslationServer.translate("Scissors"), "icon": "junction_scissors", "check": true,
			"tip": TranslationServer.translate("Place a scissors crossover: click the first track at the station, then point at the second track and click. Esc ends."),
		},
		{
			"id": CMD_JUNCTION_DIAMOND, "group": JUNCTION_TOOLS_GROUP, "label": TranslationServer.translate("Diamond"),
			"short": TranslationServer.translate("Diamond"), "icon": "junction_diamond", "check": true,
			"tip": TranslationServer.translate("Place a diamond where two tracks cross: the tool snaps to the crossing nearest the pointer, within 20 m. Click to place, Esc ends."),
		},
		{
			"id": CMD_JUNCTION_SLIP, "group": JUNCTION_TOOLS_GROUP, "label": TranslationServer.translate("Slip"),
			"short": TranslationServer.translate("Slip"), "icon": "junction_slip", "check": true,
			"tip": TranslationServer.translate("Place a single or double slip where two straight tracks cross, within 20 m of the pointer. Tab turns a single slip. Click to place, Esc ends."),
		},
		{
			"id": CMD_TOPOLOGY_VALIDATE, "group": TOPOLOGY_GROUP, "label": TranslationServer.translate("Validate topology"),
			"full": TranslationServer.translate("Validate the topology"), "short": TranslationServer.translate("Validate"), "icon": "topology_validate",
			"tip": TranslationServer.translate("Check the network of the active mode, derived from its tracks and junctions, and list what is wrong."),
		},
		{
			"id": CMD_SHEETS, "group": SHEETS_GROUP, "label": TranslationServer.translate("Sheets"),
			"short": TranslationServer.translate("Sheets"), "icon": "sheets_page", "action": "sheets_toggle", "check": true,
			"tip": TranslationServer.translate("Show the project's drawing sheets in place of the 3D view, or go back to the view."),
		},
		{
			"id": CMD_SHEETS_GENERATE, "group": SHEETS_GROUP, "label": TranslationServer.translate("Generate set…"),
			"short": TranslationServer.translate("Generate"), "icon": "sheets_generate", "action": "sheets_generate_set",
			"tip": TranslationServer.translate("Generate a sheet set of an alignment's drawings from a drawing set definition."),
		},
		{
			"id": CMD_SHEETS_NEW_SHEET, "group": SHEETS_GROUP, "label": TranslationServer.translate("New sheet"),
			"short": TranslationServer.translate("New sheet"), "icon": "sheet_new", "action": "sheets_new_sheet",
			"tip": TranslationServer.translate("Add an empty sheet to the selected sheet set, with a template and a style."),
		},
		{
			"id": CMD_SHEETS_EXPORT, "group": SHEETS_GROUP, "label": TranslationServer.translate("Export…"), "in_menu": TranslationServer.translate("Export drawings…"),
			"full": TranslationServer.translate("Export drawings…"), "short": TranslationServer.translate("Export"), "icon": "drawing_export",
			"action": "sheets_export",
			"tip": TranslationServer.translate("Export the selected sheets or the whole set as PDF, DXF or SVG files."),
		},
		{
			"id": CMD_MODEL_DXF, "group": SHEETS_GROUP, "label": TranslationServer.translate("Model as DXF…"),
			"full": TranslationServer.translate("Export the model as DXF…"), "short": TranslationServer.translate("Model DXF"), "icon": "model_dxf_export",
			"tip": TranslationServer.translate("Export the model in true coordinates as one DXF: alignments, rails, break lines, structures and objects."),
		},
		{
			"id": CMD_SHEETS_IMPORT_TEMPLATE, "group": SHEETS_GROUP, "label": TranslationServer.translate("Import template…"),
			"short": TranslationServer.translate("Template"), "icon": "template_import", "action": "sheets_import_template",
			"tip": TranslationServer.translate("Import a sheet template, a drawing style or a drawing set definition from a file."),
		},
		{
			"id": CMD_CAMERA_ORBIT, "group": &"view", "label": TranslationServer.translate("Orbit"), "short": TranslationServer.translate("Orbit"), "icon": "camera_orbit",
			"action": "camera_mode_orbit", "toggle": true,
			"tip": TranslationServer.translate("Orbit camera: drag to rotate, wheel to zoom, middle-drag to pan."),
		},
		{
			"id": CMD_CAMERA_WAYSIDE, "group": &"view", "label": TranslationServer.translate("Wayside"), "short": TranslationServer.translate("Wayside"),
			"icon": "camera_wayside", "action": "camera_mode_wayside", "toggle": true,
			"tip": TranslationServer.translate("Wayside camera: a fixed observer beside the track that watches the train pass."),
		},
		{
			"id": CMD_CAMERA_CAB, "group": &"view", "label": TranslationServer.translate("Cab", "ribbon command"), "short": TranslationServer.translate("Cab", "ribbon command"), "icon": "camera_cab",
			"action": "camera_mode_cab", "toggle": true,
			"tip": TranslationServer.translate("Cab camera: the driver's seat in the lead car. Drag to look around; click the keys on the desk."),
		},
		{
			"id": CMD_CAMERA_FRONT, "group": &"view", "label": TranslationServer.translate("In front"), "short": TranslationServer.translate("In front"), "icon": "camera_front",
			"action": "camera_mode_front", "toggle": true,
			"tip": TranslationServer.translate("In front of the train: the line ahead with nothing in the way. Drag to look around."),
		},
		{
			"id": CMD_VIEW_MODE, "group": &"view", "label": TranslationServer.translate("Realistic"), "full": TranslationServer.translate("View mode and look"), "short": TranslationServer.translate("Realistic"),
			"icon": "view_mode", "menu": true, "action": "shell_view_mode", "route": &"shell",
			"tip": TranslationServer.translate("How the 3D view draws the scene, its look (engineering or presentation) and the editing overlays. The panels and the ribbon do not change."),
		},
		{
			"id": CMD_SOURCE_BOUNDARIES, "group": &"view", "label": TranslationServer.translate("Source boundaries"), "short": TranslationServer.translate("Sources"),
			"icon": "source_boundaries", "action": "shell_source_boundaries", "check": true,
			"tip": TranslationServer.translate("Tint each terrain source (ČÚZK DMR 5G, Copernicus, imported files) and draw its edges on the imagery."),
		},
		{
			"id": CMD_SETTINGS, "group": &"app", "label": TranslationServer.translate("Settings…"), "short": TranslationServer.translate("Settings"), "icon": "settings",
			# The compact (Sandbox) ribbon shows the gear alone: its one row holds the tab headers (T-170 B2, T-193, integration 7) and must
			# fit 1280 px.
			"action": "shell_open_settings", "icon_only": true,
			"tip": TranslationServer.translate("Language, panels, 3D view, folders and other settings."),
		},
	]


## Whether the shell routes `id`'s shortcut (T-145 B for the File commands, T-144 A for the Mode menu): the button then carries none of
## its own, and [UiShell] decides when the key may fire.
static func routed_to_shell(id: StringName) -> bool:
	for command in default_commands():
		if command["id"] == id:
			return command.get("route", &"") == &"shell"
	return false


static func load_icon(icon_name: String) -> Texture2D:
	var path := ICON_DIR + icon_name + ".svg"
	if not ResourceLoader.exists(path):
		return null
	return load(path) as Texture2D


## "Ctrl+E" style text of the first key bound to `action`, or "" when it has none.
static func shortcut_text(action: String) -> String:
	if not InputMap.has_action(action):
		return ""
	for event in InputMap.action_get_events(action):
		if event is InputEventKey:
			var key := event as InputEventKey
			return key.as_text_keycode() if key.keycode != KEY_NONE else key.as_text_physical_keycode()
	return ""


func _init() -> void:
	# Every text of the ribbon is translated where it is set. Godot would translate it once more, and in Czech the caption
	# "Import" is also the English word whose translation is "Importovat" (T-315).
	auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	theme_type_variation = &"RibbonBar"
	mouse_filter = Control.MOUSE_FILTER_STOP


func _ready() -> void:
	EventBus.view_changed.connect(_sync_look_from_view)
	if _commands.is_empty():
		build(default_commands())


func _notification(what: int) -> void:
	match what:
		NOTIFICATION_PREDELETE:
			for loose: Variant in [_help, _look_menu, _park, _view_bar]:  # each may be gone already
				if is_instance_valid(loose) and loose.get_parent() == null:
					loose.free()
		NOTIFICATION_RESIZED:
			_queue_fit()
		NOTIFICATION_PARENTED:
			var parent := get_parent() as Control
			if parent != null and not parent.resized.is_connected(_queue_fit):
				parent.resized.connect(_queue_fit)


## (Re)builds the ribbon from `commands`. What other addons brought stays.
func build(commands: Array[Dictionary]) -> void:
	_release()
	for child in get_children():
		if child != _park:
			remove_child(child)
			child.free()
	var brought: Array = _holders.values() + [_help, _look_menu]
	for holder: Control in _holders.values():
		brought.append_array((holder.call(&"ribbon_controls") as Dictionary).values())
	for child in _park.get_children():
		if not brought.has(child):
			_park.remove_child(child)
			child.free()
	if _park.get_parent() == null:
		_park.name = "Parked"
		_park.visible = false
		add_child(_park)
	for own: Control in [_help, _look_menu]:
		if own.get_parent() == null:
			_park.add_child(own)
	_buttons.clear()
	_controls.clear()
	_tab_buttons.clear()
	_tab_rows.clear()
	_more.clear()
	_header_parts.clear()
	_switched_off.clear()
	_commands = commands
	for command in commands:
		var made := _build_button(command)
		_buttons[command["id"]] = made
		_controls[command["id"]] = made
		_park.add_child(made)
	_controls[&"app.help"] = _help
	_controls[CMD_LOOK] = _look_menu
	_build_own_groups()
	for holder: Control in _holders.values():
		_controls.merge(holder.call(&"ribbon_controls"), true)

	_layout = BoxContainer.new()
	_layout.name = "Layout"
	_layout.vertical = true
	_layout.add_theme_constant_override(&"separation", 0)
	add_child(_layout)
	_build_header()
	_line_margin = MarginContainer.new()
	_line_margin.name = "Commands"
	_layout.add_child(_line_margin)
	_line = HBoxContainer.new()
	_line.add_theme_constant_override(&"separation", 0)
	_line_margin.add_child(_line)
	for tab in TAB_ORDER:
		var row := HBoxContainer.new()
		row.name = "Row_" + String(tab)
		row.add_theme_constant_override(&"separation", 1)
		row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_line.add_child(row)
		_tab_rows[tab] = row
	_end = HBoxContainer.new()
	_end.name = "End"
	_end.add_theme_constant_override(&"separation", 1)
	_line.add_child(_end)
	_arrange()
	_apply_compact()
	set_project_open(_project_open)


## The controls the ribbon makes itself (T-182, T-190): the variant switcher and the checks. They take no keyboard focus, as the ribbon's
## buttons do not (T-162).
func _build_own_groups() -> void:
	_variant_picker = VariantPicker.create()
	_variant_picker.manage_requested.connect(variants_requested.emit)
	_park.add_child(_variant_picker)
	for control: Control in [_variant_picker.dropdown(), _variant_picker.manage_button()]:
		control.focus_mode = Control.FOCUS_NONE
	_controls[&"variant.choose"] = _variant_picker.dropdown()
	_controls[&"variant.manage"] = _variant_picker.manage_button()
	_checks_group = ChecksGroup.new()
	_park.add_child(_checks_group)
	_checks_group.run_button().icon = load_icon("check")
	_checks_group.count_button().icon = load_icon("issues")
	_controls.merge(_checks_group.ribbon_controls())


## The header (T-347): Builder's sign and name, the tabs, the project's name, Undo and Redo.
func _build_header() -> void:
	_header = PanelContainer.new()
	_header.name = "Header"
	_header.theme_type_variation = &"HeaderBar"
	_layout.add_child(_header)
	var bar := HBoxContainer.new()
	bar.name = "Tabs"
	bar.add_theme_constant_override(&"separation", 2)
	_header.add_child(bar)
	var sign_of_app := TextureRect.new()
	sign_of_app.name = "Logo"
	sign_of_app.texture = LOGO
	sign_of_app.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	sign_of_app.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	sign_of_app.custom_minimum_size = Vector2(LOGO_PX, LOGO_PX)
	bar.add_child(sign_of_app)
	var close := Control.new()
	close.custom_minimum_size.x = 4.0
	bar.add_child(close)
	var strong := Label.new()
	strong.text = "COYPU"
	strong.theme_type_variation = &"AppName"
	bar.add_child(strong)
	var app := Label.new()
	app.text = "Builder"
	app.theme_type_variation = &"AppNameLight"
	bar.add_child(app)
	var gap := Control.new()
	gap.custom_minimum_size.x = 14.0
	bar.add_child(gap)
	_tab_menu = MenuButton.new()
	_tab_menu.name = "TabMenu"
	# As the tab headers it stands for, the menu takes no keyboard focus: the focus moves only between the shell's regions (T-162).
	_tab_menu.focus_mode = Control.FOCUS_NONE
	_tab_menu.theme_type_variation = &"RibbonButton"
	_tab_menu.tooltip_text = tr("The ribbon's tabs")
	_tab_menu.get_popup().id_pressed.connect(_on_tab_menu_pressed)
	bar.add_child(_tab_menu)
	for tab in TAB_ORDER:
		var header := Button.new()
		header.name = "Tab_" + String(tab)
		header.text = tab_title(tab)
		header.toggle_mode = true
		header.button_group = _tab_group
		header.theme_type_variation = &"RibbonTab"
		# Like every ribbon command, a tab header takes no keyboard focus: the focus moves only between the shell's regions (T-162).
		header.focus_mode = Control.FOCUS_NONE
		header.pressed.connect(_on_tab_pressed.bind(tab))
		bar.add_child(header)
		_tab_buttons[tab] = header
	var space := Control.new()
	space.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.add_child(space)
	_project_name = Label.new()
	_project_name.name = "ProjectName"
	_project_name.theme_type_variation = &"MutedLabel"
	_project_name.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_project_name.custom_minimum_size.x = PROJECT_NAME_PX
	_project_name.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_project_name.mouse_filter = Control.MOUSE_FILTER_PASS
	bar.add_child(_project_name)
	var after := Control.new()
	after.custom_minimum_size.x = 8.0
	bar.add_child(after)
	_header_parts.assign([sign_of_app, close, strong, app, gap, space, _project_name, after])
	for id: StringName in [CMD_UNDO, CMD_REDO]:
		if not _buttons.has(id):
			continue
		var step: Button = _buttons[id]
		step.reparent(bar, false)
		step.theme_type_variation = &"HeaderButton"
		step.text = ""
		step.size_flags_vertical = Control.SIZE_SHRINK_CENTER
		step.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		_header_parts.append(step)
	var before := Control.new()
	before.custom_minimum_size.x = 6.0
	bar.add_child(before)
	_search = Button.new()
	_search.name = "CommandSearch"
	_search.theme_type_variation = &"SearchButton"
	_search.text = CommandField.placeholder()
	_search.alignment = HORIZONTAL_ALIGNMENT_LEFT
	_search.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_search.custom_minimum_size.x = SEARCH_PX
	_search.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_search.focus_mode = Control.FOCUS_NONE
	_search.tooltip_text = tr("Find a command, an object, a stop or a chainage (Ctrl+K)")
	_search.pressed.connect(search_requested.emit)
	bar.add_child(_search)
	_header_parts.append_array([before, _search])


## Takes every command out of its row, back to where it is parked.
func _release() -> void:
	if _park.get_parent() == null:
		return
	for id: StringName in _controls:
		var control: Control = _controls[id]
		if not is_instance_valid(control) or not control.has_meta(PLACED):
			continue
		control.remove_meta(PLACED)
		if control.get_parent() != null:
			control.get_parent().remove_child(control)
		_park.add_child(control)


## Puts every command where [RibbonRows] says.
## What stood here goes at once: no press leads here, so none of it is in use.
func _arrange() -> void:
	_release()
	_more.clear()
	for row: HBoxContainer in _tab_rows.values():
		for child in row.get_children():
			row.remove_child(child)
			child.free()
	var found := RibbonRows.tabs()
	for tab in TAB_ORDER:
		var row: HBoxContainer = _tab_rows[tab]
		for group: Array in found[tab]:
			var divided := row.get_child_count() == 0
			for entry: Variant in group:
				var slot := _slot_of(entry)
				if slot == null:
					continue
				if not divided:
					row.add_child(VSeparator.new())
					divided = true
				row.add_child(slot)
		if row.get_child_count() > 0:
			var more := _new_menu(tr("More"), MORE_ICON, tr("The commands this row has no room for at this width."))
			more.name = "More"
			more.visible = false
			row.add_child(more)
			_more[tab] = more
	for id in RibbonRows.END:
		if _controls.has(id):
			_place(_controls[id], _end)
	if _buttons.has(CMD_VIEW_MODE):
		_fill_view_bar()
	_fill_tab_menu()
	_set_active_tab(_active_tab)


## The place of one entry of [RibbonRows] in a row, or null when none of its commands is there.
func _slot_of(entry: Variant) -> HBoxContainer:
	var slot := HBoxContainer.new()
	slot.add_theme_constant_override(&"separation", 0)
	var held: Array[Dictionary] = []
	if not entry is Dictionary:
		if _controls.has(entry):
			_place(_controls[entry], slot)
			held.append({"source": _controls[entry]})
	elif entry.has("copy"):
		if _buttons.has(entry["copy"]):
			slot.add_child(RibbonCopy.new(_buttons[entry["copy"]]))
			held.append({"source": _buttons[entry["copy"]]})
	elif entry.has("front"):
		if _controls.has(entry["front"]):
			_place(_controls[entry["front"]], slot)
			held.append({"source": _controls[entry["front"]]})
			var rest := _menu_entries(entry["more"])
			if not rest.is_empty():
				var arrow := _new_menu("", "", tr("More of this command"))
				arrow.name = "Arrow"
				arrow.theme_type_variation = &"RibbonArrow"
				arrow.entries = rest
				slot.add_child(arrow)
				held.append_array(rest)
	else:
		var about: Dictionary = RibbonRows.menus()[entry["menu"]]
		held = _menu_entries(entry["of"])
		if not held.is_empty():
			var picture := String(about["icon"])
			var menu := _new_menu(about["title"], picture, about["tip"])
			menu.name = "Menu_" + String(entry["menu"])
			menu.entries = held
			menu.follows = entry["menu"] != &"snap"
			if picture.is_empty():
				menu.icon = held[0]["source"].icon
			slot.add_child(menu)
	if held.is_empty():
		slot.free()
		return null
	slot.set_meta(&"entries", held)
	return slot


## The entries of a [RibbonMenu] for a list of [RibbonRows], without the commands that are not there.
func _menu_entries(list: Array) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for item: Variant in list:
		if item is Dictionary and item.has("heading"):
			if not out.is_empty():
				out.append(item)
		elif item is Dictionary:
			if _controls.has(item["options"]):
				var choice: OptionButton = _controls[item["options"]]
				out.append({"source": choice, "keep": Callable(choice, &"is_of_kinds").bind(item["kinds"]) if item.has("kinds") else Callable()})
		elif _controls.has(item):
			out.append({"source": _controls[item]})
	while not out.is_empty() and out.back().has("heading"):
		out.pop_back()
	return out


func _new_menu(title: String, icon_name: String, tip: String) -> RibbonMenu:
	var menu := RibbonMenu.new()
	menu.text = title + MENU_MARK if not title.is_empty() else MENU_MARK.strip_edges()
	menu.icon = load_icon(icon_name)
	menu.tooltip_text = tr("%s\n%s") % [title, tip] if not title.is_empty() else tip
	menu.allowed = is_allowed
	menu.set_meta(&"title", title)
	return menu


func _place(control: Control, parent: Control) -> void:
	if control.get_parent() != null:
		control.get_parent().remove_child(control)
	parent.add_child(control)
	control.set_meta(PLACED, true)


## The cameras side by side and the menu of the view (T-347). The shell puts this bar over the 3D view.
func view_bar() -> HBoxContainer:
	return _view_bar


func _fill_view_bar() -> void:
	for child in _view_bar.get_children():
		if not child.has_meta(PLACED):
			_view_bar.remove_child(child)
			child.free()
	_view_bar.name = "ViewBar"
	_view_bar.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_view_bar.add_theme_constant_override(&"separation", 8)
	var row := HBoxContainer.new()
	row.name = "Cameras"
	row.add_theme_constant_override(&"separation", -1)
	_view_bar.add_child(row)
	for id: StringName in [CMD_CAMERA_ORBIT, CMD_CAMERA_WAYSIDE, CMD_CAMERA_CAB, CMD_CAMERA_FRONT]:
		if _buttons.has(id):
			_place(_buttons[id], row)
			(_buttons[id] as Button).theme_type_variation = &"SegmentButton"
			(_buttons[id] as Button).icon = null
	_place(_buttons[CMD_VIEW_MODE], _view_bar)
	(_buttons[CMD_VIEW_MODE] as MenuButton).theme_type_variation = &"SegmentButton"
	(_buttons[CMD_VIEW_MODE] as MenuButton).flat = false
	(_buttons[CMD_VIEW_MODE] as MenuButton).icon = null


## Adds the commands another addon brings: `holder.ribbon_controls()` gives them by id, and [RibbonRows] says where each stands. The ribbon
## keeps `holder` out of sight; it still owns what its commands do.
func add_group(group: StringName, holder: Control) -> void:
	_holders[group] = holder
	if holder.get_parent() != null:
		holder.get_parent().remove_child(holder)
	_park.add_child(holder)
	if _layout == null:
		return
	_controls.merge(holder.call(&"ribbon_controls"), true)
	_arrange()
	_apply_compact()
	set_project_open(_project_open)


## What another addon added as `group`, or null.
func added_group(group: StringName) -> Control:
	return _holders.get(group)


func _on_tab_pressed(tab: StringName) -> void:
	_set_active_tab(tab)


## Shows the tab `tab` and hides the others. A tab the ribbon does not hold leaves the active tab as it is.
func set_active_tab(tab: StringName) -> void:
	if tab_ids().has(tab):
		_set_active_tab(tab)


func active_tab() -> StringName:
	return _active_tab


## The tabs the ribbon holds, in order. A tab with no command is not in it.
func tab_ids() -> Array[StringName]:
	var ids: Array[StringName] = []
	for tab in TAB_ORDER:
		if _tab_rows.has(tab) and (_tab_rows[tab] as Node).get_child_count() > 0:
			ids.append(tab)
	return ids


func tab_button(tab: StringName) -> Button:
	return _tab_buttons.get(tab)


## The tab where the command `id` has its place, or &"" for a command the ribbon does not hold and for those over the 3D view.
func tab_of(id: StringName) -> StringName:
	return RibbonRows.tab_of(id) if _controls.has(id) else &""


## The control the user sees for `control`, a command of the ribbon: itself, the menu that holds it, or "More ▾". Null while its tab is not
## the open one.
func stand_in(control: Control) -> Control:
	if control == null or control.is_visible_in_tree():
		return control
	var row: HBoxContainer = _tab_rows.get(_active_tab)
	if row == null:
		return null
	for menu: Node in row.find_children("*", "RibbonMenu", true, false):
		if (menu as RibbonMenu).is_visible_in_tree() and (menu as RibbonMenu).holds(control):
			return menu
	return null


## Where a menu that belongs to the command `id` opens: at the control that stands for it, else at the ribbon.
func anchor_of(id: StringName) -> Control:
	var shown := stand_in(button(id))
	return shown if shown != null else self as Control


## Whether a menu of the ribbon or of the view is open: it holds the keyboard as a dialog does.
func has_open_menu() -> bool:
	if _look_menu.is_open():
		return true
	for root: Node in [self, _view_bar]:
		for found: Node in root.find_children("*", "MenuButton", true, false):
			if (found as MenuButton).get_popup().visible:
				return true
	return false


static func tab_title(tab: StringName) -> String:
	match tab:
		TAB_CONSTRUCT:
			return TranslationServer.translate("Track and junctions")
		TAB_REVIEW:
			return TranslationServer.translate("Review")
		TAB_MODEL:
			return TranslationServer.translate("Model")
		TAB_ANIMATE:
			return TranslationServer.translate("Run", "ribbon tab")
		TAB_DRAWINGS:
			return TranslationServer.translate("Drawings")
		_:
			return TranslationServer.translate("Project", "ribbon tab")


func _set_active_tab(tab: StringName) -> void:
	var held := tab_ids()
	if not held.has(tab):
		tab = held[0] if not held.is_empty() else TAB_HOME
	_active_tab = tab
	for id: StringName in _tab_rows:
		(_tab_rows[id] as Control).visible = id == tab
		var header: Button = _tab_buttons[id]
		header.set_pressed_no_signal(id == tab)
		if id == tab:
			header.add_theme_font_override(&"font", CoypuLook.font(true))
		else:
			header.remove_theme_font_override(&"font")
	_sync_tab_menu()
	fit_row()


## The compact ribbon's tab menu (T-188, contract 9): one radio item per tab, in order, its metadata the tab's id.
func _fill_tab_menu() -> void:
	if _tab_menu == null:
		return
	var popup := _tab_menu.get_popup()
	popup.clear()
	for tab in tab_ids():
		var index := popup.item_count
		popup.add_radio_check_item(tab_title(tab), index)
		popup.set_item_metadata(index, tab)
	_fit_tab_menu()


## The menu names the current tab and checks its item.
func _sync_tab_menu() -> void:
	if _tab_menu == null:
		return
	_tab_menu.text = tab_title(_active_tab) + MENU_MARK
	var popup := _tab_menu.get_popup()
	for index in popup.item_count:
		popup.set_item_checked(index, popup.get_item_metadata(index) == _active_tab)


## One width for the menu, that of its widest tab title, so the commands beside it do not move when the tab changes.
func _fit_tab_menu() -> void:
	if _tab_menu == null:
		return
	_tab_menu.custom_minimum_size.x = 0.0
	var widest := 0.0
	for tab in tab_ids():
		_tab_menu.text = tab_title(tab) + MENU_MARK
		widest = maxf(widest, _tab_menu.get_combined_minimum_size().x)
	_tab_menu.custom_minimum_size.x = widest
	_sync_tab_menu()


func _on_tab_menu_pressed(id: int) -> void:
	var popup := _tab_menu.get_popup()
	var tab: StringName = popup.get_item_metadata(popup.get_item_index(id))
	_set_active_tab(tab)


## The compact ribbon's tab menu (T-188, contract 9), shown in place of the tab headers in the compact preset; null before a build.
func tab_menu() -> MenuButton:
	return _tab_menu


## The Help menu, the last command of the tab Project (T-323).
func help_menu() -> HelpMenu:
	return _help


## The menu Appearance, at the right end of every tab (T-362).
func look_menu() -> LookMenu:
	return _look_menu


## The field of the header (T-352), which the Sandbox style leaves out.
func search_button() -> Button:
	return _search


## Every command with its name and its place, for the command field (T-352): `{name, also, where, run}`, and `reason` where it is off now. The
## choices of lists are left out.
func findable() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var seen := {}
	var titles := RibbonRows.menus()
	var arranged := RibbonRows.tabs()
	for tab: StringName in arranged:
		for group: Array in arranged[tab]:
			for entry: Variant in group:
				var front: StringName = entry.get("front", &"") if entry is Dictionary else entry
				var inside := ""
				if entry is Dictionary:
					inside = String(titles[entry["menu"]]["title"]) if entry.has("menu") else String(name_of(front))
				for id in RibbonRows.ids_of(entry):
					if not seen.has(id) and RibbonRows.tab_of(id) == tab:
						seen[id] = true
						_list_found(out, id, tab_title(tab) if id == front or inside.is_empty() else _inside(tab_title(tab), inside))
	for id: StringName in _controls:
		if not seen.has(id) and id != CMD_SOURCE_BOUNDARIES:  # the menu of the view has it
			_list_found(out, id, tr("3D view") if String(id).begins_with("view.") else "")
	return out


## The name of a command as the ribbon shows it, without the mark of a menu.
func name_of(id: StringName) -> String:
	var control: Control = _controls.get(id)
	if control == null:
		return ""
	return String(control.get("text") if control is MenuButton else control.get_meta(&"title", control.get("text"))).trim_suffix(RibbonMenu.MARK)


static func _inside(outer: String, inner: String) -> String:
	return TranslationServer.translate("%s › %s", "a menu in a tab") % [outer, inner]


func _list_found(out: Array[Dictionary], id: StringName, where: String) -> void:
	var control: Control = _controls.get(id)
	if control == null or not control.visible or control is OptionButton or name_of(id).is_empty():
		return
	if _reader == null:
		_reader = RibbonMenu.new()
		_reader.allowed = is_allowed
		_park.add_child(_reader)
	_reader.entries = [{"source": control}]
	_reader.fill()
	var place := _inside(where, name_of(id)) if control is MenuButton else where
	for found in _reader.listed():
		found["where"] = place
		if control is MenuButton:
			found.erase("also")
		out.append(found)


## The button of a command, of another addon's too; it is parked out of sight while the command stands in a menu ([method stand_in]).
func button(id: StringName) -> Button:
	return _controls.get(id) as Button


## The menu `name` of [method RibbonRows.menus] as it stands in its row, or null.
func menu(name_of_menu: StringName) -> RibbonMenu:
	return _line.find_child("Menu_" + String(name_of_menu), true, false) as RibbonMenu if _line != null else null


## The "More ▾" of the open tab.
func more_button() -> RibbonMenu:
	return _more.get(_active_tab)


## Shows the name of the open project in the header.
func set_project_name(text: String) -> void:
	_project_name.text = text


## What the project's name says under the pointer: its file and its tracks.
func set_project_tip(text: String) -> void:
	_project_name.tooltip_text = text if not text.is_empty() else _project_name.text


## The variant switcher (T-182), whose choices the menu Variants ▾ lists.
func variant_picker() -> VariantPicker:
	return _variant_picker


## The controls of the checks (T-190).
func checks_group() -> ChecksGroup:
	return _checks_group


## Enables or disables the button of one command (T-188: a junction tool is enabled only for a family of its kind).
func set_command_enabled(id: StringName, enabled: bool) -> void:
	if enabled:
		_switched_off.erase(id)
	else:
		_switched_off[id] = true
	_apply_enabled(id)


## The one rule of an empty window (T-299): with no project open, only the commands of [constant WITHOUT_PROJECT] can be pressed.
func set_project_open(open: bool) -> void:
	_project_open = open
	for id: StringName in _buttons:
		_apply_enabled(id)
	for row: HBoxContainer in _tab_rows.values():
		for slot: Control in row.get_children():
			if slot.has_meta(&"entries"):
				_apply_slot_open(slot)
	_queue_fit()


func is_project_open() -> bool:
	return _project_open


## Whether `control`, a command of the ribbon, may be used now: with a project always, else only those that work without one.
func is_allowed(control: Control) -> bool:
	return _project_open or WITHOUT_PROJECT.any(func(id: StringName) -> bool: return _controls.get(id) == control)


static func no_project_text() -> String:
	return TranslationServer.translate("Needs a project: make a new one or open one first.")


func _apply_enabled(id: StringName) -> void:
	var command_button: Button = _buttons.get(id)
	if command_button == null:
		return
	var waits := not _project_open and not WITHOUT_PROJECT.has(id)
	command_button.disabled = waits or _switched_off.has(id)
	var tip := String(command_button.get_meta(&"tip", command_button.tooltip_text))
	command_button.set_meta(&"tip", tip)
	command_button.tooltip_text = tr("%s\n%s") % [tip, no_project_text()] if waits else tip


## What another addon brings takes no press without a project, and a menu none when nothing in it can be used; each control keeps its own
## state for when there is a project.
func _apply_slot_open(slot: Control) -> void:
	for control: Control in slot.get_children():
		if control is RibbonMenu:
			var menu := control as RibbonMenu
			menu.disabled = not menu.sources().any(is_allowed)
			var tip := String(menu.get_meta(&"tip", menu.tooltip_text))
			menu.set_meta(&"tip", tip)
			menu.tooltip_text = tr("%s\n%s") % [tip, no_project_text()] if menu.disabled else tip
		elif not _buttons.values().has(control) and not control is RibbonCopy:
			var open := is_allowed(control)
			control.modulate.a = 1.0 if open else NO_PROJECT_ALPHA
			control.mouse_behavior_recursive = Control.MOUSE_BEHAVIOR_INHERITED if open else Control.MOUSE_BEHAVIOR_DISABLED
	slot.tooltip_text = "" if _project_open else no_project_text()


func is_command_enabled(id: StringName) -> bool:
	return button(id) != null and not button(id).disabled


## The command whose input action `event` presses, or &"" (T-162). The buttons carry no Godot [Shortcut]: [UiShell] matches the key
## here, in the one gate that decides when it may fire. A command routed to the shell (the File group and the Mode menu) is matched by
## its own route and is not returned.
func command_for_key(event: InputEventKey) -> StringName:
	for command: Dictionary in _commands:
		var action: String = command.get("action", "")
		if action.is_empty() or command.get("route", &"") == &"shell" or not InputMap.has_action(action):
			continue
		if event.is_action_pressed(action, false, true):
			return command["id"]
	return &""


func command_ids() -> Array[StringName]:
	var ids: Array[StringName] = []
	for command in _commands:
		ids.append(command["id"])
	return ids


## The `Mode` value of the camera button that is pressed, or -1.
func pressed_camera_mode() -> int:
	for id: StringName in CAMERA_COMMANDS:
		if _buttons.has(id) and (_buttons[id] as Button).button_pressed:
			return CAMERA_COMMANDS[id]
	return -1


## Shows `mode` (a [enum CameraManager.Mode] value) as the pressed camera button without emitting a command.
func set_camera_mode(mode: int) -> void:
	for id: StringName in CAMERA_COMMANDS:
		if _buttons.has(id):
			(_buttons[id] as Button).set_pressed_no_signal(CAMERA_COMMANDS[id] == mode)


## Shows a check command (such as [constant CMD_SOURCE_BOUNDARIES]) as on or off, without emitting a command.
## Changes the label and the tooltip of a command whose meaning follows the selection: Edit design reads Derive design… for an
## import with no design (T-174). The keyboard shortcut does not change.
func relabel(id: StringName, label: String, tip: String) -> void:
	for command in _commands:
		if command["id"] != id:
			continue
		command["label"] = label
		command["short"] = label
		command["tip"] = tip
		var command_button: Button = _buttons.get(id)
		if command_button != null:
			command_button.text = _text_of(command, _compact)
			command_button.set_meta(&"tip", tr("%s\n%s") % [label, tip])
			_apply_enabled(id)
		return


func set_checked(id: StringName, on: bool) -> void:
	if _buttons.has(id):
		(_buttons[id] as Button).set_pressed_no_signal(on)
	if id == CMD_SOURCE_BOUNDARIES:
		_sync_view_checks()


## Whether a check command is shown as on.
func is_checked(id: StringName) -> bool:
	return _buttons.has(id) and (_buttons[id] as Button).button_pressed


## Compact: one row of icon and short label, no group captions (the Sandbox top bar).
func set_compact(compact: bool) -> void:
	_compact = compact
	_apply_compact()


func set_icon_size(px: int) -> void:
	_icon_px = px
	_dress()


func is_compact() -> bool:
	return _compact


## The width the ribbon may take: its parent's, else the window's.
func available_width() -> float:
	var parent := get_parent() as Control
	if parent != null and parent.size.x > 0.0:
		return parent.size.x
	return get_viewport_rect().size.x if is_inside_tree() else size.x


func _queue_fit() -> void:
	if _fit_queued:
		return
	_fit_queued = true
	fit_row.call_deferred()


## Makes the open tab fit [method available_width] (T-264, T-347): first what stands at the right end takes its short form, then the last
## entries of the row leave for "More ▾", and all come back as the width allows.
func fit_row() -> void:
	_fit_queued = false
	var row: HBoxContainer = _tab_rows.get(_active_tab)
	var more: RibbonMenu = _more.get(_active_tab)
	if row == null or more == null or not is_inside_tree():
		return
	var slots: Array[Control] = []
	for child: Control in row.get_children():
		if child.has_meta(&"entries"):
			child.visible = true
			slots.append(child)
	more.visible = false
	more.entries = []
	var limit := available_width() - (2.0 * COMPACT_SPARE_PX if _compact else 0.0)
	for narrow: bool in [false, true]:
		for holder: Control in _holders.values():
			if holder.has_method(&"set_narrow"):
				holder.call(&"set_narrow", narrow or _compact)
		if _row_width() <= limit:
			break
	while _row_width() > limit and slots.size() > 1:
		var leaving: Control = slots.pop_back()
		leaving.visible = false
		more.visible = true
		var list: Array[Dictionary] = []
		list.assign(leaving.get_meta(&"entries"))
		if not more.entries.is_empty():
			list.append({"heading": ""})
		list.append_array(more.entries)
		more.entries = list
	var last_shown := false
	for index in range(row.get_child_count() - 1, -1, -1):
		var child := row.get_child(index) as Control
		if child is VSeparator:
			child.visible = last_shown
		else:
			last_shown = last_shown or child.visible
	more.disabled = not more.sources().any(is_allowed)


## The commands of the open tab that are in "More ▾", as their controls.
func overflow() -> Array[Control]:
	return more_button().sources() if more_button() != null else [] as Array[Control]


## The least width of the ribbon with the open tab.
func _row_width() -> float:
	return get_combined_minimum_size().x


## The text a command's button shows: its full or its short label, and for the menu of the view also the mode when it is not the usual one.
func _text_of(command: Dictionary, short: bool) -> String:
	if command.get("menu", false):
		return (tr("View") if _view_mode == ViewState.REALISTIC else tr("View: %s") % view_mode_label(_view_mode)) + MENU_MARK
	return command["short"] if short else command["label"]


## The name of a [ViewState] mode as the Mode menu and its button show it.
static func view_mode_label(mode: StringName) -> String:
	match mode:
		ViewState.WIREFRAME:
			return TranslationServer.translate("Wireframe")
		ViewState.XRAY:
			return TranslationServer.translate("X-ray")
		ViewState.DIAGNOSTICS:
			return TranslationServer.translate("Diagnostics")
		ViewState.CHECKS:
			return TranslationServer.translate("Checks")
	return TranslationServer.translate("Realistic")


static func quantity_labels() -> Dictionary:
	return {ViewState.CURVATURE: TranslationServer.translate("Curvature"), ViewState.CANT: TranslationServer.translate("Cant"), ViewState.GRADIENT: TranslationServer.translate("Gradient")}


static func scale_labels() -> Dictionary:
	return {ViewState.RAMP: TranslationServer.translate("Ramp"), ViewState.LIMITS: TranslationServer.translate("Limits")}


## Shows `mode` as the Mode menu's current choice (its label and its checked radio item), without emitting anything.
func set_view_mode(mode: StringName) -> void:
	_view_mode = mode
	_sync_view_checks()
	_apply_compact()


## Shows the Diagnostics quantity and scale as the menu's checked radio items, without emitting anything (T-144 C).
func set_view_diagnostics(quantity: StringName, scale: StringName) -> void:
	_view_quantity = quantity
	_view_scale = scale
	_sync_view_checks()


## Checks the radio item of each current choice: the mode, the quantity and the scale. A value is in one group only, so one test does.
func _sync_view_checks() -> void:
	var popup := view_mode_popup()
	if popup != null:
		_check_view_items(popup)


func _check_view_items(popup: PopupMenu) -> void:
	for index in popup.item_count:
		var value: Variant = popup.get_item_metadata(index)
		if value == null:
			continue
		if value == OVERLAYS_ITEM:
			popup.set_item_checked(index, _show_overlays)
		elif value == GROUND_GRID_ITEM:
			popup.set_item_checked(index, Session.view().ground_grid())
		elif value == CMD_SOURCE_BOUNDARIES:
			popup.set_item_checked(index, is_checked(CMD_SOURCE_BOUNDARIES))
		else:
			popup.set_item_checked(index, value == _view_mode or value == _view_quantity or value == _view_scale or value == _look)


## The Mode menu's popup, for the shell's tests and the capture driver; null before the ribbon is built.
func view_mode_popup() -> PopupMenu:
	var menu := _buttons.get(CMD_VIEW_MODE) as MenuButton
	return menu.get_popup() if menu != null else null


## Opens the Mode menu under its button, as a click does (T-144 A). The capture driver uses it, with no OS input.
func open_view_mode_menu() -> void:
	var menu := _buttons.get(CMD_VIEW_MODE) as MenuButton
	if menu != null:
		menu.show_popup()


## Closes the Mode menu if it is open (the capture driver closes it between shots).
func close_view_mode_menu() -> void:
	var popup := view_mode_popup()
	if popup != null:
		popup.hide()


## The Mode menu: the mode radio items, a separator, the Diagnostics quantity and scale radio groups (T-144 C), with a separator between
## the two groups. Each radio item's id is its item index, and its metadata is the value it chooses.
func _fill_view_mode_menu(menu: MenuButton) -> void:
	var popup := menu.get_popup()
	for mode in VIEW_MODE_ITEMS:
		_add_view_radio(popup, view_mode_label(mode), mode)
	popup.add_separator()
	for quantity in QUANTITY_ITEMS:
		_add_view_radio(popup, quantity_labels()[quantity], quantity)
	popup.add_separator()
	for scale in SCALE_ITEMS:
		_add_view_radio(popup, scale_labels()[scale], scale)
	popup.add_separator(TranslationServer.translate("Look"))
	for look in LOOK_ITEMS:
		_add_view_radio(popup, look_label(look), look)
	popup.add_separator()
	var index := popup.item_count
	popup.add_check_item(TranslationServer.translate("Show editing overlays"), index)
	popup.set_item_metadata(index, OVERLAYS_ITEM)
	popup.add_check_item(TranslationServer.translate("Show ground grid"), index + 1)
	popup.set_item_metadata(index + 1, GROUND_GRID_ITEM)
	popup.add_check_item(TranslationServer.translate("Source boundaries"), index + 2)
	popup.set_item_metadata(index + 2, CMD_SOURCE_BOUNDARIES)
	popup.set_item_tooltip(index + 2, TranslationServer.translate("Tint each terrain source (ČÚZK DMR 5G, Copernicus, imported files) and draw its edges on the imagery."))
	popup.id_pressed.connect(_on_view_menu_pressed)
	_check_view_items(popup)


func _add_view_radio(popup: PopupMenu, label: String, value: StringName) -> void:
	var index := popup.item_count
	popup.add_radio_check_item(label, index)
	popup.set_item_metadata(index, value)


## The name of a look as the Look menu and its button show it (T-234).
static func look_label(look: StringName) -> String:
	return TranslationServer.translate("Presentation") if look == ViewState.PRESENTATION else TranslationServer.translate("Engineering")


## Shows `look` as the Mode menu's checked Look item, without emitting anything (T-234).
func set_look(look: StringName) -> void:
	_look = look
	_sync_view_checks()


## Shows whether the editing overlays are on, as the Mode menu's check item, without emitting anything (T-234).
func set_show_overlays(on: bool) -> void:
	_show_overlays = on
	_sync_view_checks()


## The Mode menu follows the view state, so a look chosen elsewhere shows here too (T-234).
func _sync_look_from_view() -> void:
	set_look(Session.view().look())
	set_show_overlays(Session.view().show_overlays())


func _on_view_menu_pressed(id: int) -> void:
	var value: Variant = view_mode_popup().get_item_metadata(view_mode_popup().get_item_index(id))
	if value == OVERLAYS_ITEM:
		overlays_chosen.emit(not _show_overlays)
	elif value == GROUND_GRID_ITEM:
		ground_grid_chosen.emit(not Session.view().ground_grid())
	elif value == CMD_SOURCE_BOUNDARIES:
		RibbonMenu.press(button(CMD_SOURCE_BOUNDARIES))
	elif LOOK_ITEMS.has(value):
		look_chosen.emit(value)
	elif QUANTITY_ITEMS.has(value):
		view_quantity_chosen.emit(value)
	elif SCALE_ITEMS.has(value):
		view_scale_chosen.emit(value)
	else:
		view_mode_chosen.emit(value)


func _build_button(command: Dictionary) -> Button:
	var command_button: Button = MenuButton.new() if command.get("menu", false) else Button.new()
	command_button.name = String(command["id"]).replace(".", "_")
	command_button.theme_type_variation = &"RibbonButton"
	command_button.icon = load_icon(command.get("icon", ""))
	command_button.focus_mode = Control.FOCUS_NONE
	command_button.add_theme_constant_override(&"icon_max_width", _icon_px)
	command_button.set_meta(&"command", command["id"])

	var action: String = command.get("action", "")
	var key_text: String = command.get("keys", shortcut_text(action))
	var tip: String = command.get("tip", "")
	var heading: String = command.get("full", command["label"])
	command_button.tooltip_text = tr("%s%s\n%s") % [heading, tr("  (%s)") % key_text if not key_text.is_empty() else "", tip]
	if command.get("menu", false):
		_fill_view_mode_menu(command_button as MenuButton)
	elif command.get("toggle", false):
		command_button.toggle_mode = true
		command_button.button_group = _camera_group
		command_button.toggled.connect(_on_toggled.bind(command["id"]))
	elif command.get("check", false):
		command_button.toggle_mode = true
		command_button.toggled.connect(_on_checked.bind(command["id"]))
	else:
		command_button.pressed.connect(_on_pressed.bind(command["id"]))
	if command["id"] == CMD_SELECT:
		command_button.toggle_mode = true
	# In a menu a command always has its name, also where its button is an icon alone, and one that tells it from its neighbours.
	command_button.set_meta(&"title", String(command.get("in_menu", command["label"])))
	# A command a later task brings is shown disabled, and its tooltip says so.
	if bool(command.get("disabled", false)):
		_switched_off[command["id"]] = true
	command_button.disabled = _switched_off.has(command["id"])
	return command_button


func _on_pressed(id: StringName) -> void:
	if id == CMD_SELECT:
		end_tools()
		return
	command_invoked.emit(id)


func _on_toggled(is_pressed: bool, id: StringName) -> void:
	if is_pressed:
		command_invoked.emit(id)


## A check button (not in the camera group) reports both states: the shell flips its setting on each press.
func _on_checked(_is_pressed: bool, id: StringName) -> void:
	command_invoked.emit(id)


## Enables or disables the buttons of one group (the File group, while a project switch is in flight).
func set_group_enabled(group: StringName, enabled: bool) -> void:
	for command in _commands:
		if command["group"] == group and _buttons.has(command["id"]):
			set_command_enabled(command["id"], enabled)


## Ends the tool that is on, as the start of another does, and what has no such rule as a second press of its command does.
func end_tools() -> void:
	EventBus.tool_started.emit(self)
	for id in TOOLS:
		var tool_button := button(id)
		if tool_button != null and tool_button.button_pressed:
			RibbonMenu.press(tool_button)
	_show_select()


## Select is on while no tool is (T-347).
func _process(_delta: float) -> void:
	_show_select()


func _show_select() -> void:
	var select: Button = _buttons.get(CMD_SELECT)
	if select == null:
		return
	var free := not TOOLS.any(func(id: StringName) -> bool: return button(id) != null and button(id).button_pressed)
	if select.button_pressed != free:
		select.set_pressed_no_signal(free)


## The compact (Sandbox) ribbon is one row: the tab headers sit left of the commands, so the floating ribbon is no taller than before the
## tabs, and the windows placed under it keep their room (T-174 round 3). It shows its tab headers as one menu (T-188, contract 9).
func _apply_compact() -> void:
	if _layout == null:
		return
	_layout.vertical = not _compact
	_header.theme_type_variation = &"HeaderBarCompact" if _compact else &"HeaderBar"
	for part in _header_parts:
		part.visible = not _compact
	var held := tab_ids()
	for tab: StringName in _tab_buttons:
		(_tab_buttons[tab] as Button).visible = not _compact and held.has(tab)
	_tab_menu.visible = _compact
	_line_margin.theme_type_variation = &"" if _compact else &"RibbonLine"
	for command in _commands:
		if [CMD_UNDO, CMD_REDO].has(command["id"]):
			continue
		(_buttons[command["id"]] as Button).text = "" if _compact and command.get("icon_only", false) else _text_of(command, _compact)
	_dress()
	_fit_tab_menu()
	_fit_tab_headers()
	fit_row()


## Each header keeps the width of its name in the strong letters of the open tab, so the others do not move when the tab changes.
func _fit_tab_headers() -> void:
	for tab: StringName in _tab_buttons:
		var header: Button = _tab_buttons[tab]
		var strong := CoypuLook.font(true).get_string_size(header.text, HORIZONTAL_ALIGNMENT_LEFT, -1, header.get_theme_font_size(&"font_size")).x
		header.custom_minimum_size.x = ceilf(strong + header.get_theme_stylebox(&"normal").get_minimum_size().x)


## One look for every command, whoever brought it: the icon over the name, or beside it in the compact ribbon.
func _dress() -> void:
	for tab: StringName in _tab_rows:
		for found: Node in (_tab_rows[tab] as Node).find_children("*", "Button", true, false):
			_dress_button(found as Button)
	if _end != null:
		for found: Node in _end.get_children():
			_dress_button(found as Button)


func _dress_button(control: Button) -> void:
	control.add_theme_constant_override(&"icon_max_width", _icon_px)
	control.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var beside := _compact and not control.text.is_empty()
	control.icon_alignment = HORIZONTAL_ALIGNMENT_LEFT if beside else HORIZONTAL_ALIGNMENT_CENTER
	control.vertical_icon_alignment = VERTICAL_ALIGNMENT_CENTER if _compact else VERTICAL_ALIGNMENT_TOP
	if control.theme_type_variation == &"RibbonArrow":
		control.icon = null if _compact else _blank(_icon_px)


## A picture of nothing, which puts the arrow of a split button on the line of the names.
static func _blank(px: int) -> Texture2D:
	var nothing := ImageTexture.create_from_image(Image.create_empty(1, px, false, Image.FORMAT_RGBA8))
	nothing.set_size_override(Vector2i(1, px))
	return nothing
