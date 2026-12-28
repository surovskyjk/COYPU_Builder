class_name Ribbon
extends PanelContainer
## The command strip of the shell (T-140): a ribbon in the Engineering style, one floating top bar in the
## Sandbox style. Both are this one node built from one command list ([method default_commands]); only
## [method set_compact] differs (icon beside a short label, no group captions, and the tab headers as one menu button that names
## the current tab, [method tab_menu], T-188).
##
## A group appears only once a task has put a command in it. The File group (T-145 B) is the first: New, Open, Save, Save As,
## Open run and Recent, labelled in the Engineering ribbon, which must fit 1280 px with 24 px to spare. A label's tooltip carries
## its full name (`full`). Adding a command is adding one dictionary to the list.
##
## T-264: the Engineering File group also holds Import pack… (which stays on the Model tab as well), and it takes a "More ▾" menu at the
## widths where its commands do not fit: the ribbon's parent width less [constant FIT_SPARE_PX]. The commands leave the row for the menu
## in the order of [constant FILE_OVERFLOW], and come back as the width allows; Recent never leaves, because its menu opens under it.
##
## A command with `"route": &"shell"` takes its shortcut from [UiShell], which decides when it may fire (not while a text
## field or a dialog has the focus); its button carries no [Shortcut] of its own. `"icon_only"` commands show only their icon
## in the compact (Sandbox) style, with the tooltip.
##
## Every command carries a tooltip and a keyboard shortcut taken from an input action in `project.godot`
## (rebindable there); the tooltip prints the key. The ribbon owns no behaviour: pressing a button emits
## [signal command_invoked] and [UiShell] routes it. The camera buttons are a toggle group that follows
## [method set_camera_mode] (the shell calls it from [signal EventBus.camera_changed], so a key press shows
## up here too).

signal command_invoked(id: StringName)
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

const ICON_DIR := "res://addons/coypu_shell/assets/icons/"

## The File group (T-145 B) is the first group. Its id is [constant FILE_GROUP], so that T-143 can add a Project group.
const FILE_GROUP := &"file"
const ALIGNMENT_GROUP := &"alignment"
## The variant switcher's group (T-182): it holds the [VariantPicker], not command buttons, on Construct after the Alignment group.
const VARIANT_GROUP := &"variant"
const RUNS_GROUP := &"runs"
## The Checks group (T-190): the [ChecksGroup] (the active pack, "Run checks", the open issues), on the Review tab (integration 7: on
## Construct it took the compact ribbon past 1280 px).
const CHECKS_GROUP := &"checks"
## The Topics group (T-230): a control the Review addon brings ([method add_group]), on the Review tab after the Checks group: Add topic,
## Topics, Import BCF… and Export BCF….
const REVIEW_TOPICS_GROUP := &"review_topics"
## The Quantities group (T-214 A): a control the Quantities addon brings ([method add_group]), on the Review tab after the Topics group:
## the price list, Compute quantities with the stale marker, and Table.
const QUANTITIES_GROUP := &"quantities"
## The Measure group (T-202): the measure tool, on the Review tab after the Checks group.
const MEASURE_GROUP := &"measure"
## The Model tab's groups (T-193): the library and its placement tools, then the snap toggles.
const LIBRARY_GROUP := &"library"
const SNAP_GROUP := &"snap"
## The Structures group (T-195): bridges, tunnels, culverts and walls over station ranges, on Construct after the Variant group.
const STRUCTURES_GROUP := &"structures"
## The Sections group (T-180): Build corridor and the cross-section view, on Construct after the Structures group. The Home tab's
## Corridor group keeps only Export envelope: the Engineering Home tab has 33 px to spare at 1280 px.
const SECTIONS_GROUP := &"sections"
## The Systems group (T-198): a control another addon brings ([method add_group]), on the Equip tab.
const SYSTEMS_GROUP := &"systems"
## T-282: the cable routes, the cables and their wiring scheme, on the Equip tab before the systems.
const CABLES_GROUP := &"cables"
## T-330: the ditches, the pipes and the manholes, on the Model tab after the snap toggles.
const DRAINAGE_GROUP := &"drainage"
## The Junctions tab's groups (T-188): the family picker with Import family…, the five placement tools, and Validate topology.
const JUNCTION_FAMILY_GROUP := &"junction_family"
const JUNCTION_TOOLS_GROUP := &"junction_tools"
const TOPOLOGY_GROUP := &"topology"
## The Output group (T-235): the Output mode's entry, on the Animate tab after the Runs group (the Home tab has no room at 1280 px, F187).
const OUTPUT_GROUP := &"output"
## The IFC group (T-227): one IFC menu button on the Model tab after the snap toggles, whose menu holds Export IFC… and Import IFC
## alignments… (the Home tab has no room at 1280 px, F187, and two labelled buttons took the Model tab past it). [UiShell] owns the
## menu, as it owns the Recent menu.
const IFC_GROUP := &"ifc"
## The Sheets group (T-221 A): the Sheets page's toggle, Generate set…, New sheet, Export… and Import template…, on the Drawings tab.
const SHEETS_GROUP := &"sheets"
const GROUP_ORDER: Array[StringName] = [
	FILE_GROUP, &"import", &"corridor", ALIGNMENT_GROUP, VARIANT_GROUP, STRUCTURES_GROUP, SECTIONS_GROUP, CHECKS_GROUP, REVIEW_TOPICS_GROUP,
	QUANTITIES_GROUP, MEASURE_GROUP, JUNCTION_FAMILY_GROUP, JUNCTION_TOOLS_GROUP, TOPOLOGY_GROUP, LIBRARY_GROUP, SNAP_GROUP, DRAINAGE_GROUP, CABLES_GROUP, SYSTEMS_GROUP, IFC_GROUP,
	RUNS_GROUP, OUTPUT_GROUP, SHEETS_GROUP,
	&"view", &"app",
]
## The width the family picker's slot keeps (T-188): the Junctions addon fills the slot, so the ribbon is as wide with the picker as
## without it, and the tests of the shell alone measure it.
const FAMILY_SLOT_PX := 190.0
const FAMILY_SLOT_COMPACT_PX := 150.0

## The tabs of the ribbon (T-174 round 2): Home holds the groups the shell shipped with, Construct holds the alignment design and the
## variant switcher (T-182), Review the checks (T-190, integration 7), Junctions the junction tools (T-188), Model the library and the
## placement tools (T-193), Equip the cables and the systems (T-289), Animate the runs the shared engines compute (T-170 B2).
const TAB_HOME := &"home"
const TAB_CONSTRUCT := &"construct"
const TAB_REVIEW := &"review"
## The Model tab (T-193, D14): the library browser, the placement tools and their snap toggles.
const TAB_MODEL := &"model"
## The Equip tab (T-289): the cables and the systems by rule, which took the Model tab past 1280 px. It shows once an addon brings a group.
const TAB_EQUIP := &"equip"
## The Junctions tab (T-188, D25): the family picker, the placement tools and the topology check.
const TAB_JUNCTIONS := &"junctions"
const TAB_ANIMATE := &"animate"
## The Drawings tab (T-221 A): the sheets of the project, last in the ribbon.
const TAB_DRAWINGS := &"drawings"
const TAB_ORDER: Array[StringName] = [TAB_HOME, TAB_CONSTRUCT, TAB_REVIEW, TAB_JUNCTIONS, TAB_MODEL, TAB_EQUIP, TAB_ANIMATE, TAB_DRAWINGS]
## The groups that hold a control instead of commands, each with its tab. Such a group is built only when its tab is: a tab with
## commands, or a tab of [constant CONTROL_TABS] whose partner tab holds commands.
const CONTROL_GROUPS := {VARIANT_GROUP: TAB_CONSTRUCT, CHECKS_GROUP: TAB_REVIEW}
## The tabs that hold only control groups, each with the tab whose commands bring it: Review comes with Construct, as the designs it
## checks do, and Equip with Model.
const CONTROL_TABS := {TAB_REVIEW: TAB_CONSTRUCT, TAB_EQUIP: TAB_MODEL}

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
const CMD_IFC_MENU := &"ifc.menu"
## The IFC menu's entries. They are not ribbon buttons: [UiShell]'s IFC menu routes them as commands.
const CMD_IFC_EXPORT := &"ifc.export"
const CMD_GLTF_EXPORT := &"gltf.export"
const CMD_IFC_IMPORT_ALIGNMENTS := &"ifc.import_alignments"
## The Drawings group's commands (T-221 A). [SheetsEditor] routes them; Sheets is a check button that shows or hides the Sheets page.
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
## The room the Engineering ribbon keeps beside its widest tab (review item 4 of T-174).
const FIT_SPARE_PX := 24.0
## The File commands that leave the row for the "More ▾" menu when the group does not fit, first to leave first (T-264).
const FILE_OVERFLOW: Array[StringName] = [CMD_IMPORT_PACK, CMD_FILE_PACK, CMD_FILE_OPEN_RUN, CMD_REFERENCES, CMD_FILE_SAVE_AS]
## The Home commands the compact ribbon has no room for (T-312). The Data sources popover, the Layers menu and the status bar lead to the
## References window there, and that window has "Pack project…".
const NOT_IN_COMPACT: Array[StringName] = [CMD_FILE_PACK, CMD_REFERENCES]
## The icon of the File group's "More ▾" menu button (T-268).
const FILE_MORE_ICON := "file_more"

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
	CMD_SETTINGS,
]
## The groups that hold controls instead of commands and need a project, as the commands above do.
const PROJECT_GROUPS: Array[StringName] = [
	VARIANT_GROUP, CHECKS_GROUP, REVIEW_TOPICS_GROUP, QUANTITIES_GROUP, SYSTEMS_GROUP, CABLES_GROUP, DRAINAGE_GROUP, JUNCTION_FAMILY_GROUP,
]
const NO_PROJECT_ALPHA := 0.5

var _commands: Array[Dictionary] = []
var _project_open := true
var _switched_off := {}             # command id -> true: disabled by its owner, whether a project is open or not
var _buttons := {}                  # command id -> Button
var _captions: Array[Label] = []
var _separators: Array[Control] = []
var _camera_group := ButtonGroup.new()
var _tab_bar: HBoxContainer
var _layout: BoxContainer
var _tab_group := ButtonGroup.new()
var _tab_buttons := {}              # tab id -> Button
var _tab_rows := {}                 # tab id -> HBoxContainer of its groups
var _active_tab: StringName = TAB_HOME
var _compact := false
var _icon_px := 18
var _view_mode: StringName = ViewState.REALISTIC
var _look: StringName = ViewState.ENGINEERING
var _show_overlays := false
var _view_quantity: StringName = ViewState.CURVATURE
var _view_scale: StringName = ViewState.RAMP
var _variant_picker: VariantPicker
var _checks_group: ChecksGroup
var _added_groups := {}             # group id -> {tab, control}: the groups other addons bring (T-198)
var _family_slot: HBoxContainer
## The compact ribbon's tab headers as one menu (T-188, contract 9): it names the current tab and lists the tabs.
var _tab_menu: MenuButton
var _help := HelpMenu.new()  # T-323; one for the ribbon's life, so a rebuild keeps its sources
var _file_more: MenuButton
var _file_import_pack: Button
var _overflowed: Array[StringName] = []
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
			"id": CMD_EDIT_DESIGN, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Edit design"), "short": TranslationServer.translate("Edit"),
			"icon": "alignment_design", "check": true,
			"tip": TranslationServer.translate("Edit the selected alignment design: drag a PI in the 3D view, or type its values in the Inspector. Esc leaves."),
		},
		{
			"id": CMD_DRAW_DESIGN, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Draw design"), "short": TranslationServer.translate("Draw"),
			"icon": "draw_design", "check": true,
			"tip": TranslationServer.translate("Draw a new design: click its points in the 3D view, double-click or press Enter to finish. Backspace removes the last point, Esc cancels."),
		},
		{
			"id": CMD_IMPORT_CSV, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Import CSV…"), "full": TranslationServer.translate("Import PIs and VPIs from CSV…"),
			"short": TranslationServer.translate("CSV in"), "icon": "csv_import",
			"tip": TranslationServer.translate("Read the PIs and VPIs of a design from CSV files: a new design, or the selected design's replaced."),
		},
		{
			"id": CMD_EXPORT_CSV, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Export CSV…"), "full": TranslationServer.translate("Export PIs and VPIs to CSV…"),
			"short": TranslationServer.translate("CSV out"), "icon": "csv_export",
			"tip": TranslationServer.translate("Write the PIs and VPIs of the selected design to CSV files."),
		},
		{
			"id": CMD_ADD_PARALLEL, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Parallel track…"),
			"full": TranslationServer.translate("Add parallel track…"), "short": TranslationServer.translate("Parallel"), "icon": "parallel_track",
			"tip": TranslationServer.translate("Add a track derived from the selected design, on its left or right at a spacing: it follows every edit of the design until it is detached."),
		},
		{
			"id": CMD_CAMERA_PLAN, "group": ALIGNMENT_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Plan view"), "short": TranslationServer.translate("Plan"),
			"icon": "camera_plan", "toggle": true,
			"tip": TranslationServer.translate("Look straight down, north up, with the chainage and the curves labelled. Middle-drag or Space+drag pans, the wheel zooms. Orbit returns to 3D."),
		},
		{
			"id": CMD_PLACE_STRUCTURE, "group": STRUCTURES_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Structure…"),
			"full": TranslationServer.translate("Place a structure…"), "short": TranslationServer.translate("Structure", "compact ribbon"), "icon": "structure_bridge",
			"check": true,
			"tip": TranslationServer.translate("Place a bridge, tunnel, culvert or wall on the selected design: pick its family, then click its start and its end on the track. Esc cancels."),
		},
		{
			"id": CMD_BUILD_CORRIDOR, "group": SECTIONS_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Build corridor"),
			"short": TranslationServer.translate("Build"), "icon": "corridor_build", "icon_only": true,
			"tip": TranslationServer.translate("Build the corridor of the selected design from its sections: its surfaces in 3D and its volumes. Press again to cancel."),
		},
		{
			"id": CMD_CROSS_SECTION, "group": SECTIONS_GROUP, "tab": TAB_CONSTRUCT, "label": TranslationServer.translate("Cross-section"),
			"short": TranslationServer.translate("Section"), "icon": "cross_section", "check": true, "icon_only": true,
			"tip": TranslationServer.translate("Show the cross-section at the cursor's station. The wheel steps along the track, Shift+wheel by 100 m."),
		},
		{
			"id": CMD_MEASURE, "group": MEASURE_GROUP, "tab": TAB_REVIEW, "label": TranslationServer.translate("Measure"),
			"short": TranslationServer.translate("Measure"), "icon": "measure", "action": "tool_measure", "check": true,
			"tip": TranslationServer.translate("Measure distances, paths, areas and offsets in the 3D or the plan view, snapped to tracks, structure ends and objects. Esc cancels, a second Esc leaves."),
		},
		{
			"id": CMD_RUNS_COMPUTE, "group": RUNS_GROUP, "tab": TAB_ANIMATE, "label": TranslationServer.translate("Compute runs"),
			"short": TranslationServer.translate("Compute"), "icon": "runs_compute",
			"tip": TranslationServer.translate("Run the shared COYPU engines on the selected alignment with the project's vehicles. Press again to cancel."),
		},
		{
			"id": CMD_OUTPUT, "group": OUTPUT_GROUP, "tab": TAB_ANIMATE, "label": TranslationServer.translate("Output"),
			"short": TranslationServer.translate("Output"), "icon": "output_render", "check": true,
			"tip": TranslationServer.translate("Render stills, 360° panoramas and camera-path videos of the view, once the view has settled."),
		},
		{
			"id": CMD_LIBRARY, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Library"),
			"short": TranslationServer.translate("Library"), "icon": "library", "check": true,
			"tip": TranslationServer.translate("Show the library: search the items and assemblies, filter them by kind and mode, and mark favourites."),
		},
		{
			"id": CMD_PLACE, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Place"),
			"full": TranslationServer.translate("Place an object"), "short": TranslationServer.translate("Place"), "icon": "place_object", "check": true,
			"tip": TranslationServer.translate("Place the chosen library item: click to place it, Ctrl+click to place another. R turns it, H changes the height reference, Esc ends."),
		},
		{
			"id": CMD_ARRAY, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Array"),
			"full": TranslationServer.translate("Array along a track"), "short": TranslationServer.translate("Array"), "icon": "array_objects", "check": true,
			"tip": TranslationServer.translate("Place the chosen item along a track: click the start and the end, set the side, offset and spacing, then press Enter."),
		},
		{
			"id": CMD_SCATTER, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Scatter"),
			"full": TranslationServer.translate("Scatter in an area"), "short": TranslationServer.translate("Scatter"), "icon": "scatter_objects", "check": true,
			"tip": TranslationServer.translate("Scatter the chosen item in an area: click its corners, press Enter to close it, set the density, then press Enter again."),
		},
		{
			"id": CMD_IMPORT_MODEL, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Import…"),
			"full": TranslationServer.translate("Import a model…"), "short": TranslationServer.translate("Import"), "icon": "import_model",
			"icon_only": true,
			"tip": TranslationServer.translate("Import a 3D model (glTF, GLB, OBJ or IFC) into the library, with its licence and attribution."),
		},
		{
			"id": CMD_IMPORT_PACK, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Import pack…"),
			"short": TranslationServer.translate("Pack"), "icon": "import_pack",
			"tip": TranslationServer.translate("Import a catalogue pack, a folder or a ZIP of sections, items, assemblies, layout rules and rule packs, into the project."),
		},
		{
			"id": CMD_ADD_LABEL, "group": LIBRARY_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Label"),
			"full": TranslationServer.translate("Add a place label"), "short": TranslationServer.translate("Label"), "icon": "add_label", "check": true,
			"icon_only": true,
			"tip": TranslationServer.translate("Name a place in the 3D view: click it, then type its name. On a track the label follows the design. Esc ends."),
		},
		{
			"id": CMD_SNAP_TRACK, "group": SNAP_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Track"),
			"full": TranslationServer.translate("Snap to tracks"), "short": TranslationServer.translate("Track"), "icon": "snap_track", "check": true,
			"tip": TranslationServer.translate("Snap the pointer to the nearest track within 20 m."),
		},
		{
			"id": CMD_SNAP_HEIGHT, "group": SNAP_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Height"),
			"full": TranslationServer.translate("Height reference"), "short": TranslationServer.translate("Height"), "icon": "snap_height",
			"tip": TranslationServer.translate("The height an object is placed at: the item's own, the top of rail, the formation, the ground, or the pointer's. H changes it."),
		},
		{
			"id": CMD_SNAP_ATTACH, "group": SNAP_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("Attach"),
			"full": TranslationServer.translate("Snap to attach points"), "short": TranslationServer.translate("Attach"), "icon": "snap_attach", "check": true,
			"tip": TranslationServer.translate("Snap to an attach point of a placed object within 0.5 m, such as a mast's bracket."),
		},
		{
			"id": CMD_IFC_MENU, "group": IFC_GROUP, "tab": TAB_MODEL, "label": TranslationServer.translate("IFC"),
			"full": TranslationServer.translate("IFC 4.3 ▸"), "short": TranslationServer.translate("IFC"), "icon": "ifc_export", "opens_menu": true,
			"tip": TranslationServer.translate("Export the project as an IFC 4.3 or a glTF file, write a setting-out table, or import the alignments of an IFC file."),
		},
		{
			"id": CMD_JUNCTION_IMPORT_FAMILY, "group": JUNCTION_FAMILY_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Import family…"),
			"full": TranslationServer.translate("Import a junction family…"), "short": TranslationServer.translate("Import"), "icon": "junction_family_import",
			"icon_only": true,
			"tip": TranslationServer.translate("Read a junction family file (coypu/junction/1) into the project, so that it can be placed."),
		},
		{
			"id": CMD_JUNCTION_TURNOUT, "group": JUNCTION_TOOLS_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Turnout"),
			"short": TranslationServer.translate("Turnout"), "icon": "junction_turnout", "check": true,
			"tip": TranslationServer.translate("Place a turnout of the chosen family: point at a track, and the side you point at gives the hand. Tab turns the direction, Shift snaps to 0.1 m, Alt does not snap. Click to place, Esc ends."),
		},
		{
			"id": CMD_JUNCTION_CROSSOVER, "group": JUNCTION_TOOLS_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Crossover"),
			"short": TranslationServer.translate("Crossover"), "icon": "junction_crossover", "check": true,
			"tip": TranslationServer.translate("Place a crossover: click the first track at the station, then point at the second track and click. Esc ends."),
		},
		{
			"id": CMD_JUNCTION_SCISSORS, "group": JUNCTION_TOOLS_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Scissors"),
			"short": TranslationServer.translate("Scissors"), "icon": "junction_scissors", "check": true,
			"tip": TranslationServer.translate("Place a scissors crossover: click the first track at the station, then point at the second track and click. Esc ends."),
		},
		{
			"id": CMD_JUNCTION_DIAMOND, "group": JUNCTION_TOOLS_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Diamond"),
			"short": TranslationServer.translate("Diamond"), "icon": "junction_diamond", "check": true,
			"tip": TranslationServer.translate("Place a diamond where two tracks cross: the tool snaps to the crossing nearest the pointer, within 20 m. Click to place, Esc ends."),
		},
		{
			"id": CMD_JUNCTION_SLIP, "group": JUNCTION_TOOLS_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Slip"),
			"short": TranslationServer.translate("Slip"), "icon": "junction_slip", "check": true,
			"tip": TranslationServer.translate("Place a single or double slip where two straight tracks cross, within 20 m of the pointer. Tab turns a single slip. Click to place, Esc ends."),
		},
		{
			"id": CMD_TOPOLOGY_VALIDATE, "group": TOPOLOGY_GROUP, "tab": TAB_JUNCTIONS, "label": TranslationServer.translate("Validate topology"),
			"full": TranslationServer.translate("Validate the topology"), "short": TranslationServer.translate("Validate"), "icon": "topology_validate",
			"tip": TranslationServer.translate("Check the network of the active mode, derived from its tracks and junctions, and list what is wrong."),
		},
		{
			"id": CMD_SHEETS, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("Sheets"),
			"short": TranslationServer.translate("Sheets"), "icon": "sheets_page", "action": "sheets_toggle", "check": true,
			"tip": TranslationServer.translate("Show the project's drawing sheets in place of the 3D view, or go back to the view."),
		},
		{
			"id": CMD_SHEETS_GENERATE, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("Generate set…"),
			"short": TranslationServer.translate("Generate"), "icon": "sheets_generate", "action": "sheets_generate_set",
			"tip": TranslationServer.translate("Generate a sheet set of an alignment's drawings from a drawing set definition."),
		},
		{
			"id": CMD_SHEETS_NEW_SHEET, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("New sheet"),
			"short": TranslationServer.translate("New sheet"), "icon": "sheet_new", "action": "sheets_new_sheet",
			"tip": TranslationServer.translate("Add an empty sheet to the selected sheet set, with a template and a style."),
		},
		{
			"id": CMD_SHEETS_EXPORT, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("Export…"),
			"full": TranslationServer.translate("Export drawings…"), "short": TranslationServer.translate("Export"), "icon": "drawing_export",
			"action": "sheets_export",
			"tip": TranslationServer.translate("Export the selected sheets or the whole set as PDF, DXF or SVG files."),
		},
		{
			"id": CMD_MODEL_DXF, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("Model as DXF…"),
			"full": TranslationServer.translate("Export the model as DXF…"), "short": TranslationServer.translate("Model DXF"), "icon": "model_dxf_export",
			"tip": TranslationServer.translate("Export the model in true coordinates as one DXF: alignments, rails, break lines, structures and objects."),
		},
		{
			"id": CMD_SHEETS_IMPORT_TEMPLATE, "group": SHEETS_GROUP, "tab": TAB_DRAWINGS, "label": TranslationServer.translate("Import template…"),
			"short": TranslationServer.translate("Template"), "icon": "template_import", "action": "sheets_import_template",
			"tip": TranslationServer.translate("Import a sheet template, a drawing style or a drawing set definition from a file."),
		},
		{
			"id": CMD_CAMERA_ORBIT, "group": &"view", "label": TranslationServer.translate("Orbit"), "short": TranslationServer.translate("Orbit"), "icon": "camera_orbit",
			# Integration 7: the compact (Sandbox) ribbon shows the camera toggles as icons, their names in the tooltips, so the Home row
			# keeps inside 1280 px beside the Review tab's header.
			"action": "camera_mode_orbit", "toggle": true, "icon_only": true,
			"tip": TranslationServer.translate("Orbit camera: drag to rotate, wheel to zoom, middle-drag to pan."),
		},
		{
			"id": CMD_CAMERA_WAYSIDE, "group": &"view", "label": TranslationServer.translate("Wayside"), "short": TranslationServer.translate("Wayside"),
			"icon": "camera_wayside", "action": "camera_mode_wayside", "toggle": true, "icon_only": true,
			"tip": TranslationServer.translate("Wayside camera: a fixed observer beside the track that watches the train pass."),
		},
		{
			"id": CMD_CAMERA_CAB, "group": &"view", "label": TranslationServer.translate("Cab"), "short": TranslationServer.translate("Cab"), "icon": "camera_cab",
			"action": "camera_mode_cab", "toggle": true, "icon_only": true,
			"tip": TranslationServer.translate("Cab camera: the driver's seat in the lead car. Drag to look around; click the keys on the desk."),
		},
		{
			"id": CMD_CAMERA_FRONT, "group": &"view", "label": TranslationServer.translate("In front"), "short": TranslationServer.translate("In front"), "icon": "camera_front",
			"action": "camera_mode_front", "toggle": true, "icon_only": true,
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
			"tip": TranslationServer.translate("Language, interface style, panel translucency and other settings."),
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
			if is_instance_valid(_help) and _help.get_parent() == null:
				_help.free()
		NOTIFICATION_RESIZED:
			_queue_fit()
		NOTIFICATION_PARENTED:
			var parent := get_parent() as Control
			if parent != null and not parent.resized.is_connected(_queue_fit):
				parent.resized.connect(_queue_fit)


## (Re)builds the groups from `commands`. Groups with no command are not created.
func build(commands: Array[Dictionary]) -> void:
	if _help.get_parent() != null:
		_help.get_parent().remove_child(_help)
	for child in get_children():
		child.queue_free()
	_buttons.clear()
	_captions.clear()
	_separators.clear()
	_tab_buttons.clear()
	_tab_rows.clear()
	_variant_picker = null
	_checks_group = null
	_family_slot = null
	_tab_menu = null
	_file_more = null
	_file_import_pack = null
	_overflowed.clear()
	_switched_off.clear()
	_commands = commands
	for entry: Dictionary in _added_groups.values():
		var added: Control = entry["control"]
		if added.get_parent() != null:
			added.get_parent().remove_child(added)

	var layout := BoxContainer.new()
	layout.name = "Layout"
	layout.vertical = true
	_layout = layout
	layout.add_theme_constant_override(&"separation", 2)
	add_child(layout)
	_tab_bar = HBoxContainer.new()
	_tab_bar.name = "Tabs"
	_tab_bar.add_theme_constant_override(&"separation", 4)
	layout.add_child(_tab_bar)
	_tab_menu = MenuButton.new()
	_tab_menu.name = "TabMenu"
	# As the tab headers it stands for, the menu takes no keyboard focus: the focus moves only between the shell's regions (T-162).
	_tab_menu.focus_mode = Control.FOCUS_NONE
	_tab_menu.theme_type_variation = &"RibbonButton"
	_tab_menu.tooltip_text = tr("The ribbon's tabs")
	_tab_menu.get_popup().id_pressed.connect(_on_tab_menu_pressed)
	_tab_bar.add_child(_tab_menu)

	for tab in TAB_ORDER:
		if _tab_has_commands(tab, commands) or _tab_has_commands(CONTROL_TABS.get(tab, &""), commands):
			_add_tab(tab, layout)

	_tab_bar.add_child(_help)

	for group in GROUP_ORDER:
		var members: Array[Dictionary] = []
		for command in commands:
			if command["group"] == group:
				members.append(command)
		var tab: StringName = CONTROL_GROUPS.get(group, &"") if members.is_empty() else _tab_of_members(members)
		if not _tab_rows.has(tab):
			continue
		var row: HBoxContainer = _tab_rows[tab]
		if row.get_child_count() > 0:
			var divider := VSeparator.new()
			row.add_child(divider)
			_separators.append(divider)
		if group == JUNCTION_FAMILY_GROUP:
			row.add_child(_build_family_group(members))
		else:
			row.add_child(_build_group(group, members) if not members.is_empty() else _build_control_group(group))
	for group: StringName in _added_groups:
		_insert_added(group)
	_fill_tab_menu()
	_set_active_tab(_active_tab)
	_apply_compact()
	set_project_open(_project_open)


## Adds a group another addon builds (T-198: the Systems group): `control` sits in `tab`'s row at the group's place in
## [constant GROUP_ORDER], with its caption. A control with `set_compact(bool)` follows the compact style. A rebuild keeps it; a tab the
## ribbon does not hold keeps it parked until a rebuild brings the tab. A group the tab already shows with commands of its own (T-237:
## Enter VR in the View group) takes the control at the end of its command row, under its one caption.
func add_group(group: StringName, tab: StringName, control: Control) -> void:
	_added_groups[group] = {"tab": tab, "control": control}
	_insert_added(group)
	_fill_tab_menu()
	_apply_compact()
	if PROJECT_GROUPS.has(group):
		_apply_group_open(group)


## The control another addon added as `group`, or null.
func added_group(group: StringName) -> Control:
	var entry: Dictionary = _added_groups.get(group, {})
	return entry.get("control")


func _insert_added(group: StringName) -> void:
	var entry: Dictionary = _added_groups[group]
	var row: HBoxContainer = _tab_rows.get(entry["tab"])
	if row == null:
		return
	for child: Node in row.get_children():
		if child.has_meta(&"group") and child.get_meta(&"group") == group and child.has_node(^"Commands"):
			child.get_node(^"Commands").add_child(entry["control"] as Control)
			return
	var column := _group_column(group)
	column.add_child(entry["control"] as Control)
	_add_caption(column, group)
	var at := row.get_child_count()
	for child: Node in row.get_children():
		if child.has_meta(&"group") and GROUP_ORDER.find(child.get_meta(&"group")) > GROUP_ORDER.find(group):
			at = child.get_index()
			break
	if at == row.get_child_count():
		if at > 0:
			row.add_child(_added_divider())
		row.add_child(column)
	else:
		row.add_child(column)
		row.move_child(column, at)
		var divider := _added_divider()
		row.add_child(divider)
		row.move_child(divider, at + 1)


func _added_divider() -> VSeparator:
	var divider := VSeparator.new()
	_separators.append(divider)
	return divider


## A tab of the ribbon (ribbon.gd, T-174 round 2): Home holds the groups of the commands the shell shipped before, Construct
## the alignment design, Review the checks, Model the placement tools (T-193), Animate the computed runs (T-170 B2). Only the active
## tab's row is shown; a command keeps its id on any tab.
func _tab_has_commands(tab: StringName, commands: Array[Dictionary]) -> bool:
	for command in commands:
		if _tab_of_command(command) == tab:
			return true
	return false


func _add_tab(tab: StringName, layout: BoxContainer) -> void:
	var header := Button.new()
	header.name = "Tab_" + String(tab)
	header.text = tab_title(tab)
	header.toggle_mode = true
	header.button_group = _tab_group
	# Like every ribbon command, a tab header takes no keyboard focus: the focus moves only between the shell's regions (T-162).
	header.focus_mode = Control.FOCUS_NONE
	header.tooltip_text = tab_title(tab)
	header.pressed.connect(_on_tab_pressed.bind(tab))
	_tab_bar.add_child(header)
	_tab_buttons[tab] = header

	var row := HBoxContainer.new()
	row.name = "Groups" if tab == TAB_HOME else "Groups_" + String(tab)
	row.add_theme_constant_override(&"separation", 6)
	layout.add_child(row)
	_tab_rows[tab] = row


func _on_tab_pressed(tab: StringName) -> void:
	_set_active_tab(tab)


## Shows the tab `tab` and hides the others. A tab the ribbon does not hold leaves the active tab as it is.
func set_active_tab(tab: StringName) -> void:
	if _tab_rows.has(tab):
		_set_active_tab(tab)


func active_tab() -> StringName:
	return _active_tab


## The tabs the ribbon holds, in order. A tab with no command and no group is not in it.
func tab_ids() -> Array[StringName]:
	var ids: Array[StringName] = []
	for tab in TAB_ORDER:
		if _tab_rows.has(tab) and (_tab_rows[tab] as Node).get_child_count() > 0:
			ids.append(tab)
	return ids


func tab_button(tab: StringName) -> Button:
	return _tab_buttons.get(tab)


## The tab that holds the command `id`, or &"" for a command the ribbon does not hold.
func tab_of(id: StringName) -> StringName:
	for command in _commands:
		if command["id"] == id:
			return _tab_of_command(command)
	return &""


static func tab_title(tab: StringName) -> String:
	match tab:
		TAB_CONSTRUCT:
			return TranslationServer.translate("Construct")
		TAB_REVIEW:
			return TranslationServer.translate("Review")
		TAB_MODEL:
			return TranslationServer.translate("Model")
		TAB_EQUIP:
			return TranslationServer.translate("Equip")
		TAB_JUNCTIONS:
			return TranslationServer.translate("Junctions", "ribbon tab")
		TAB_ANIMATE:
			return TranslationServer.translate("Animate")
		TAB_DRAWINGS:
			return TranslationServer.translate("Drawings")
		_:
			return TranslationServer.translate("Home")


static func _tab_of_command(command: Dictionary) -> StringName:
	return command.get("tab", TAB_HOME)


func _tab_of_members(members: Array[Dictionary]) -> StringName:
	return _tab_of_command(members[0])


func _set_active_tab(tab: StringName) -> void:
	if not _tab_rows.has(tab):
		tab = _first_tab()
	_active_tab = tab
	for id: StringName in _tab_rows:
		(_tab_rows[id] as Control).visible = id == tab
		(_tab_buttons[id] as Button).set_pressed_no_signal(id == tab)
	_sync_tab_menu()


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


## The Help menu at the end of the tab headers (T-323).
func help_menu() -> HelpMenu:
	return _help


func _first_tab() -> StringName:
	for id in tab_ids():
		return id
	return TAB_HOME


func button(id: StringName) -> Button:
	return _buttons.get(id)


## The variant switcher on the Construct tab (T-182), or null when the ribbon holds no Construct tab.
func variant_picker() -> VariantPicker:
	return _variant_picker


## The Checks group on the Construct tab (T-190), or null when the ribbon holds no Construct tab.
func checks_group() -> ChecksGroup:
	return _checks_group


## The slot of the Junctions tab's family picker (T-188): the Junctions addon adds its picker here. Null when the ribbon holds no
## Junctions tab.
func family_slot() -> HBoxContainer:
	return _family_slot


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
	for group: StringName in PROJECT_GROUPS:
		_apply_group_open(group)
	_fill_file_more()


func is_project_open() -> bool:
	return _project_open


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
	if id == CMD_IMPORT_PACK and _file_import_pack != null and is_instance_valid(_file_import_pack):
		_file_import_pack.disabled = command_button.disabled
		_file_import_pack.tooltip_text = command_button.tooltip_text


## A group of controls takes no press and no focus without a project; each control keeps its own state for when there is one.
func _apply_group_open(group: StringName) -> void:
	for row: Node in _tab_rows.values():
		var column := row.get_node_or_null(NodePath(_group_node_name(group))) as Control
		if column == null:
			continue
		column.modulate.a = 1.0 if _project_open else NO_PROJECT_ALPHA
		column.mouse_filter = Control.MOUSE_FILTER_PASS if _project_open else Control.MOUSE_FILTER_STOP
		column.tooltip_text = "" if _project_open else no_project_text()
		for child: Node in column.get_children():
			if child is Control:
				var state := Control.MOUSE_BEHAVIOR_INHERITED if _project_open else Control.MOUSE_BEHAVIOR_DISABLED
				(child as Control).mouse_behavior_recursive = state
				(child as Control).focus_behavior_recursive = (
					Control.FOCUS_BEHAVIOR_INHERITED if _project_open else Control.FOCUS_BEHAVIOR_DISABLED
				)


func is_command_enabled(id: StringName) -> bool:
	return _buttons.has(id) and not (_buttons[id] as Button).disabled


## The tab that holds the group `group`, or &"" for a group the ribbon does not hold.
func tab_of_group(group: StringName) -> StringName:
	for tab: StringName in _tab_rows:
		if (_tab_rows[tab] as Node).has_node(NodePath(_group_node_name(group))):
			return tab
	return &""


## The groups of the tab `tab`, in the order the row shows them.
func groups_of(tab: StringName) -> Array[StringName]:
	var found: Array[StringName] = []
	if not _tab_rows.has(tab):
		return found
	for child: Node in (_tab_rows[tab] as Node).get_children():
		if child.has_meta(&"group"):
			found.append(child.get_meta(&"group"))
	return found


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


## Whether a check command is shown as on.
func is_checked(id: StringName) -> bool:
	return _buttons.has(id) and (_buttons[id] as Button).button_pressed


## Compact: one row of icon and short label, no group captions (the Sandbox top bar).
func set_compact(compact: bool) -> void:
	_compact = compact
	_apply_compact()


func set_icon_size(px: int) -> void:
	_icon_px = px
	for id: StringName in _buttons:
		(_buttons[id] as Button).add_theme_constant_override(&"icon_max_width", px)
	for extra: Button in [_file_more, _file_import_pack]:
		if extra != null and is_instance_valid(extra):
			extra.add_theme_constant_override(&"icon_max_width", px)


func is_compact() -> bool:
	return _compact


func _build_group(group: StringName, members: Array[Dictionary]) -> Control:
	var column := _group_column(group)
	var row := HBoxContainer.new()
	row.name = "Commands"
	row.add_theme_constant_override(&"separation", 2)
	row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	column.add_child(row)

	for command in members:
		var command_button := _build_button(command)
		row.add_child(command_button)
		_buttons[command["id"]] = command_button
	if group == FILE_GROUP:
		_add_file_overflow(row)

	_add_caption(column, group)
	return column


## The File group's own Import pack… button and its "More ▾" menu (T-264).
func _add_file_overflow(row: HBoxContainer) -> void:
	for command in _commands:
		if command["id"] == CMD_IMPORT_PACK:
			_file_import_pack = _build_button(command)
			_file_import_pack.name = "file_import_pack_file"
			_file_import_pack.text = _text_of(command, false)
			_file_import_pack.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
			_file_import_pack.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
			row.add_child(_file_import_pack)
	_file_more = MenuButton.new()
	_file_more.name = "FileMore"
	_file_more.theme_type_variation = &"RibbonButton"
	_file_more.focus_mode = Control.FOCUS_NONE
	_file_more.text = tr("More") + MENU_MARK
	# T-268 (F368): an icon over its text, as its neighbours have, so the button lines up with them.
	_file_more.icon = load_icon(FILE_MORE_ICON)
	_file_more.add_theme_constant_override(&"icon_max_width", _icon_px)
	_file_more.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_file_more.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
	_file_more.tooltip_text = tr("More File commands\nThe File commands the ribbon has no room for at this width.")
	_file_more.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_file_more.visible = false
	_file_more.get_popup().id_pressed.connect(_on_file_more_pressed)
	row.add_child(_file_more)


## The File group's "More ▾" menu button, or null before the ribbon is built.
func file_more_button() -> MenuButton:
	return _file_more


## The File group's own Import pack… button (the Model tab keeps [method button]'s), or null.
func file_import_pack_button() -> Button:
	return _file_import_pack


## The File commands the "More ▾" menu holds, in its order.
func file_overflow() -> Array[StringName]:
	return _overflowed.duplicate()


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
	fit_file_group.call_deferred()


## Moves the File commands that do not fit [method available_width] into the "More ▾" menu, and back as the width allows (T-264). The
## compact (Sandbox) ribbon shows every File command as an icon and has no menu.
func fit_file_group() -> void:
	_fit_queued = false
	_fit_added_groups()
	if _file_more == null or not is_instance_valid(_file_more):
		return
	var home: HBoxContainer = _tab_rows.get(TAB_HOME)
	var file_buttons: Array[Button] = []
	for id: StringName in FILE_OVERFLOW:
		var shown := _file_button(id)
		if shown != null:
			shown.visible = true
			file_buttons.append(shown)
	if _file_import_pack != null:
		_file_import_pack.visible = not _compact
	for id: StringName in NOT_IN_COMPACT:
		if _buttons.has(id):
			(_buttons[id] as Button).visible = not _compact
	_overflowed.clear()
	_file_more.visible = false
	if not _compact and home != null:
		var limit := available_width() - FIT_SPARE_PX
		for id: StringName in FILE_OVERFLOW:
			if _row_width(home) <= limit:
				break
			var leaving := _file_button(id)
			if leaving == null:
				continue
			leaving.visible = false
			_overflowed.append(id)
			_file_more.visible = true
	_fill_file_more()


## T-282: the groups other addons add (`set_compact(bool)`) show their menu in the labelled ribbon too where their tab's row does not fit
## [method available_width], the one added last first, and their buttons again as the width allows. The Home tab has its "More ▾" menu.
func _fit_added_groups() -> void:
	if _compact:
		return
	var limit := available_width() - FIT_SPARE_PX
	var groups := _added_groups.values()
	groups.reverse()
	for tab: StringName in _tab_rows:
		var own := groups.filter(func(entry: Dictionary) -> bool:
			return entry["tab"] == tab and (entry["control"] as Control).has_method(&"set_compact"))
		if tab == TAB_HOME or own.is_empty():
			continue
		for entry: Dictionary in own:
			(entry["control"] as Control).call(&"set_compact", false)
		for entry: Dictionary in own:
			if _row_width(_tab_rows[tab]) <= limit:
				break
			(entry["control"] as Control).call(&"set_compact", true)


func _file_button(id: StringName) -> Button:
	return _file_import_pack if id == CMD_IMPORT_PACK else _buttons.get(id) as Button


## The ribbon's least width with `row` as its tab: the row or the tab strip, whichever is wider, inside the ribbon's panel.
func _row_width(row: Control) -> float:
	var tabs := _tab_bar.get_combined_minimum_size().x if _tab_bar != null else 0.0
	var panel := get_theme_stylebox(&"panel")
	var margins := panel.get_minimum_size().x if panel != null else 0.0
	return maxf(row.get_combined_minimum_size().x, tabs) + margins


func _fill_file_more() -> void:
	if _file_more == null:
		return
	var popup := _file_more.get_popup()
	popup.clear()
	for index in _overflowed.size():
		var id := _overflowed[index]
		var command := _command_of(id)
		popup.add_icon_item(load_icon(command.get("icon", "")), String(command.get("label", id)), index)
		popup.set_item_icon_max_width(index, _icon_px)
		popup.set_item_tooltip(index, String(command.get("tip", "")))
		var source := _buttons.get(id) as Button
		popup.set_item_disabled(index, source != null and source.disabled)


func _command_of(id: StringName) -> Dictionary:
	for command in _commands:
		if command["id"] == id:
			return command
	return {}


func _on_file_more_pressed(index: int) -> void:
	if index >= 0 and index < _overflowed.size():
		command_invoked.emit(_overflowed[index])


## The Variant group: the variant switcher, centred in the row's height. Like the ribbon's buttons, its dropdown and its "Variants…"
## take no keyboard focus (T-162): the focus moves only between the shell's regions.
func _build_variant_group() -> Control:
	var column := _group_column(VARIANT_GROUP)
	var picker := VariantPicker.create()
	picker.size_flags_vertical = Control.SIZE_SHRINK_CENTER | Control.SIZE_EXPAND
	picker.manage_requested.connect(variants_requested.emit)
	picker.ready.connect(_unfocus_picker.bind(picker), CONNECT_ONE_SHOT)
	column.add_child(picker)
	_variant_picker = picker
	_add_caption(column, VARIANT_GROUP)
	return column


## A group that holds a control (T-182, T-190): the variant switcher or the checks' controls.
func _build_control_group(group: StringName) -> Control:
	if group == CHECKS_GROUP:
		return _build_checks_group()
	return _build_variant_group()


## The Checks group (T-190): its controls take no keyboard focus, as the ribbon's buttons do not (T-162).
func _build_checks_group() -> Control:
	var column := _group_column(CHECKS_GROUP)
	_checks_group = ChecksGroup.new()
	_checks_group.set_compact(_compact)
	column.add_child(_checks_group)
	_add_caption(column, CHECKS_GROUP)
	return column


## The Family group (T-188): the slot the Junctions addon puts its family picker in, at a fixed width, and Import family… beside it.
func _build_family_group(members: Array[Dictionary]) -> Control:
	var column := _group_column(JUNCTION_FAMILY_GROUP)
	var row := HBoxContainer.new()
	row.name = "Commands"
	row.add_theme_constant_override(&"separation", 2)
	row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	column.add_child(row)
	_family_slot = HBoxContainer.new()
	_family_slot.name = "FamilySlot"
	_family_slot.size_flags_vertical = Control.SIZE_SHRINK_CENTER | Control.SIZE_EXPAND
	_family_slot.custom_minimum_size.x = FAMILY_SLOT_COMPACT_PX if _compact else FAMILY_SLOT_PX
	row.add_child(_family_slot)
	for command in members:
		var command_button := _build_button(command)
		row.add_child(command_button)
		_buttons[command["id"]] = command_button
	_add_caption(column, JUNCTION_FAMILY_GROUP)
	return column


func _unfocus_picker(picker: VariantPicker) -> void:
	picker.dropdown().focus_mode = Control.FOCUS_NONE
	picker.manage_button().focus_mode = Control.FOCUS_NONE


func _group_column(group: StringName) -> VBoxContainer:
	var column := VBoxContainer.new()
	column.name = _group_node_name(group)
	column.set_meta(&"group", group)
	column.add_theme_constant_override(&"separation", 0)
	return column


static func _group_node_name(group: StringName) -> String:
	return String(group).capitalize() + "Group"


func _add_caption(column: VBoxContainer, group: StringName) -> void:
	var caption := Label.new()
	caption.name = "Caption"
	caption.text = group_titles().get(group, String(group).capitalize())
	caption.theme_type_variation = &"GroupCaption"
	caption.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	caption.mouse_filter = Control.MOUSE_FILTER_IGNORE
	column.add_child(caption)
	_captions.append(caption)


## The text a command's button shows: the view's current mode for the Mode menu, else its full or short label. A button that
## opens a menu the shell owns (the IFC menu) carries the menu mark, as the Mode and Systems menus do.
func _text_of(command: Dictionary, short: bool) -> String:
	if command.get("menu", false):
		return view_mode_label(_view_mode) + MENU_MARK
	var text: String = command["short"] if short else command["label"]
	return text + MENU_MARK if command.get("opens_menu", false) else text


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


static func group_titles() -> Dictionary:
	return {
		FILE_GROUP: TranslationServer.translate("File"), &"import": TranslationServer.translate("Import", "ribbon group"), &"corridor": TranslationServer.translate("Corridor"),
		ALIGNMENT_GROUP: TranslationServer.translate("Alignment"), STRUCTURES_GROUP: TranslationServer.translate("Structures"),
		SECTIONS_GROUP: TranslationServer.translate("Sections"),
		VARIANT_GROUP: TranslationServer.translate("Variant"),
		RUNS_GROUP: TranslationServer.translate("Runs", "ribbon group"),
		OUTPUT_GROUP: TranslationServer.translate("Output", "ribbon group"),
		CHECKS_GROUP: TranslationServer.translate("Checks"),
		REVIEW_TOPICS_GROUP: TranslationServer.translate("Topics", "ribbon group"),
		QUANTITIES_GROUP: TranslationServer.translate("Quantities", "ribbon group"),
		MEASURE_GROUP: TranslationServer.translate("Measure"),
		LIBRARY_GROUP: TranslationServer.translate("Library", "ribbon group"), SNAP_GROUP: TranslationServer.translate("Snap"),
		SYSTEMS_GROUP: TranslationServer.translate("Systems"),
		CABLES_GROUP: TranslationServer.translate("Cables"),
		DRAINAGE_GROUP: TranslationServer.translate("Drainage"),
		IFC_GROUP: TranslationServer.translate("IFC", "ribbon group"),
		SHEETS_GROUP: TranslationServer.translate("Sheets", "ribbon group"),
		JUNCTION_FAMILY_GROUP: TranslationServer.translate("Family"), JUNCTION_TOOLS_GROUP: TranslationServer.translate("Place", "ribbon group"),
		TOPOLOGY_GROUP: TranslationServer.translate("Network"),
		&"view": TranslationServer.translate("View"), &"app": TranslationServer.translate("Application"),
	}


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


## Gives the Mode button one width: that of its widest label, of all four modes (T-144 A, review item 5). The labels are measured with
## the button's own font, icon and padding, so the neighbouring buttons do not move when the mode changes.
func _fit_view_mode_button() -> void:
	var menu := _buttons.get(CMD_VIEW_MODE) as MenuButton
	if menu == null:
		return
	menu.custom_minimum_size.x = 0.0
	var shown := menu.text
	var widest := 0.0
	for mode in ViewState.MODES:
		menu.text = view_mode_label(mode) + MENU_MARK
		widest = maxf(widest, menu.get_combined_minimum_size().x)
	menu.text = shown
	menu.custom_minimum_size.x = widest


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
	var key_text := shortcut_text(action)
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
	# A command a later task brings is shown disabled, and its tooltip says so.
	if bool(command.get("disabled", false)):
		_switched_off[command["id"]] = true
	command_button.disabled = _switched_off.has(command["id"])
	return command_button


func _on_pressed(id: StringName) -> void:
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


func _apply_compact() -> void:
	# The compact (Sandbox) ribbon is one row: the tab headers sit left of the commands, so the floating ribbon is no taller than before the
	# tabs, and the windows placed under it keep their room (T-174 round 3).
	if _layout != null:
		_layout.vertical = not _compact
		_layout.add_theme_constant_override(&"separation", 0 if _compact else 2)
		_tab_bar.add_theme_constant_override(&"separation", 0 if _compact else 4)
		var held := tab_ids()
		for tab: StringName in _tab_buttons:
			var header: Button = _tab_buttons[tab]
			header.theme_type_variation = &"RibbonButton" if _compact else &""
			# The compact ribbon shows its tab headers as one menu (T-188, contract 9); the labelled ribbon keeps its tab strip.
			header.visible = not _compact and held.has(tab)
		if _tab_menu != null:
			_tab_menu.visible = _compact
			_fit_tab_menu()
		_help.set_compact(_compact)
	if _family_slot != null:
		_family_slot.custom_minimum_size.x = FAMILY_SLOT_COMPACT_PX if _compact else FAMILY_SLOT_PX
	for caption in _captions:
		caption.visible = not _compact
	if _checks_group != null:
		_checks_group.set_compact(_compact)
	for entry: Dictionary in _added_groups.values():
		var added: Control = entry["control"]
		if added.has_method(&"set_compact"):
			added.call(&"set_compact", _compact)
	for divider in _separators:
		divider.visible = true
	for command in _commands:
		var command_button: Button = _buttons.get(command["id"])
		if command_button == null:
			continue
		if _compact:
			command_button.text = "" if command.get("icon_only", false) else _text_of(command, true)
			command_button.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER if command.get("icon_only", false) else HORIZONTAL_ALIGNMENT_LEFT
			command_button.vertical_icon_alignment = VERTICAL_ALIGNMENT_CENTER
		else:
			command_button.text = _text_of(command, false)
			command_button.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
			command_button.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
	_fit_view_mode_button()
	fit_file_group()
