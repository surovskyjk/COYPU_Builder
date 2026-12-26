class_name RealityMeshStyle
extends RefCounted
## How much of the photogrammetric meshes is drawn at once (T-319): a level of detail that stands for a number of triangles and an amount of
## picture memory. The 3D view ([RealityMeshField]) and the choice in the Layers panel ([RealityMeshControls]) share one. How opaque a mesh is
## belongs to its source.

signal changed()

const LAYER_ID := "reality_mesh"
## The levels: the most triangles, and the most pixels of the pictures (5.3 bytes each on the graphics card with their smaller copies).
const TRIANGLES: Array[int] = [1_000_000, 3_000_000, 8_000_000]
const PIXELS: Array[int] = [60_000_000, 160_000_000, 400_000_000]
const DETAIL_DEFAULT := 1
const DETAIL_VR := 0

var _detail := DETAIL_DEFAULT


func detail() -> int:
	return _detail


func set_detail(detail: int) -> void:
	var kept := clampi(detail, 0, TRIANGLES.size() - 1)
	if kept == _detail:
		return
	_detail = kept
	changed.emit()


## The most `{triangles, pixels}` a view in `look` holds: those of the level, and in VR, where each is drawn twice, 90 times a second, no more
## than the lowest level's.
func budget_for(look: StringName) -> Dictionary:
	var level := mini(_detail, DETAIL_VR) if look == ViewState.VR else _detail
	return {"triangles": TRIANGLES[level], "pixels": PIXELS[level]}


static func detail_name(level: int) -> String:
	match level:
		0:
			return TranslationServer.translate("Low", "mesh detail")
		1:
			return TranslationServer.translate("Medium", "mesh detail")
	return TranslationServer.translate("High", "mesh detail")
