class_name VehicleLivery
extends RefCounted
## The six made-up liveries (T-310), the patterns of `vehicle_livery.gdshaderinc`: which one a car wears when it states none.

enum { BAND, SWEEP, HALVES, RIBBON, LINED, SLATS }

const KEYS: Array[String] = ["band", "sweep", "halves", "ribbon", "lined", "slats"]


## The livery of the car `spec`: the one it states in `livery`, else the usual one of its look.
static func of(spec: Dictionary, look: StringName) -> int:
	var stated := KEYS.find(str(spec.get("livery", "")))
	if stated >= 0:
		return stated
	match look:
		VehicleLook.EMU_END, VehicleLook.EMU_MID:
			return SWEEP
		VehicleLook.TRAM_LOWFLOOR_END, VehicleLook.TRAM_LOWFLOOR_MID:
			return SLATS
		VehicleLook.TRAM_CLASSIC_END, VehicleLook.BUS:
			return HALVES
		VehicleLook.COACH:
			return LINED
		VehicleLook.TROLLEYBUS:
			return RIBBON
	return BAND
