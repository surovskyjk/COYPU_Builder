extends Node
## Autoload `EventBus`: typed cross-cutting signals, no logic and no state of its own. Later tasks add
## signals here as new state mirrors appear; they do not add direct cross-autoload calls — a caller that
## changes shared state emits here itself (see `Session.set_project_info`, `Backend._set_state`).

signal backend_state_changed(state: int)          # Backend.State
signal backend_error(code: String, message: String)
signal project_changed()                          # Session.project_info replaced
signal alignments_changed()
signal alignment_table_ready(alignment_id: String)
signal runs_changed()
signal run_table_ready(run_id: String)
signal catalogue_ready()
signal trainset_ready(trainset_id: String)
signal layers_changed()
signal track_mesh_ready(alignment_id: String)
signal playback_state_changed()                   # PlaybackController: TimelineState.is_playing() flipped
signal playback_time_changed(t: float)             # PlaybackController: TimelineState.time() changed
signal camera_changed(mode: int)                  # CameraManager.Mode
signal source_boundaries_changed(on: bool)        # Session.set_source_boundaries: the terrain's boundary overlay (T-135 B)
signal data_sources_changed()                     # Session.set_data_sources: the terrain and imagery sources in view (T-135 B)
signal status_message(text: String)               # a plain sentence for the status bar, from any scene object (T-135 B)
signal sources_changed(kind: String)              # ImportDialog: a source was imported; kind "terrain" | "imagery" (T-136 B)
signal project_state_changed()                    # Session.project_state: the name, path, dirty flag or id moved (T-145 B)
signal project_switched_elsewhere()               # Session: a joined connection replaced the project (F70); the shell reloads it
signal source_list_changed()                      # Session.sources() replaced, or one entry changed (T-142)
signal project_warnings_changed()                # Session.refresh_project_warnings: the project's warnings were read again (fix round 1, N3)
signal selection_changed()                        # Session.selection() changed (T-142)
signal terrain_listed(terrain_revision: int, imagery_revision: int)  # TerrainField finished a listing (T-142)
signal view_changed()                            # Session.view(): the mode, quantity or scale moved (T-144)
signal variants_changed()                        # Session.variants() or the active variant changed (T-182)
signal corridor_built(design_id: String)          # CorridorEditor: a build of the design finished and is shown (T-322)
signal corridor_region_selected(design_id: String, station_from: float, station_to: float)  # CorridorEditor: a section region chosen in the Inspector (T-322)
signal tool_started(owner: Object)               # a tool editor began a tool: every other editor ends its own active tool (T-199 item 18)
# The shared cursor (T-175): a station of `alignment_id` hovered in the profile (source &"profile") or on the track in the 3D or
# plan view (source &"view"); a NaN station ends the hover. Each side shows the other's station and never re-emits it.
signal station_hovered(alignment_id: String, station: float, source: StringName)
