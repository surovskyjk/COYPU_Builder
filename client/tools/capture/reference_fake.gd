class_name ReferenceFake
extends RefCounted
## A stand-in for the backend's reference methods (T-312), for the pictures and the unit tests: it holds the references of the wire
## contract in memory, answers a [ReferenceStore]'s requests and records them. All names are made up.

const HASH := "00000000000000000000000000000000000000000000000000000000000000aa"

var references: Array[Dictionary] = []
var roots := {}  # name -> folder, "" when this computer has none
var project_bytes := 0
var embedded_bytes := 0
var requests: Array[Dictionary] = []  # {method, params}
## The next answer to a method, an error dictionary {code, key, message} or a result, in place of the usual one.
var answers := {}


static func file(file_name: String, root := "", path := "", state := "", size := 1000) -> Dictionary:
	return {"name": file_name, "size": size, "sha256": HASH, "root": root, "path": path, "state": state, "reason_key": null}


static func entry(source_id: String, source_name: String, kind: String, storage: String, state: String, bytes: int, files: Array, info: Dictionary = {}) -> Dictionary:
	var full := {"code": "", "revision": "", "status": "", "suitability": "", "discipline": "", "author": "", "note": ""}
	full.merge(info, true)
	return {
		"source_id": source_id, "name": source_name, "kind": kind, "format_id": "", "storage": storage, "state": state, "files": files,
		"info": full, "bytes": bytes, "stored_bytes": bytes if storage != ReferenceText.LINKED else 0,
	}


## One reference in each state a team meets, with their named folder.
static func team_project() -> ReferenceFake:
	var fake := ReferenceFake.new()
	fake.roots = {"projectdata": "/shared/projectdata", "surveys": ""}
	fake.references = [
		entry("s-1", "Terrain, survey of May", "terrain", "linked", "ok", 1_240_000_000,
			[file("terrain_north.tif", "projectdata", "terrain/terrain_north.tif", "ok"), file("terrain_south.tif", "projectdata", "terrain/terrain_south.tif", "ok")],
			{"code": "DMO-SUR-0001", "revision": "P02", "status": "shared", "suitability": "S2", "discipline": "survey", "author": "Survey team"}),
		entry("s-2", "Kerbs and track, base map", "basemap", "linked", "changed", 18_400_000,
			[file("base_map.dxf", "project", "demo_files/base_map.dxf", "changed")], {"revision": "P05", "status": "wip"}),
		entry("s-3", "Point cloud of the junction", "terrain", "linked", "root_unmapped", 3_850_000_000,
			[file("junction.laz", "surveys", "clouds/junction.laz", "root_unmapped")], {"revision": "P01", "status": "shared"}),
		entry("s-4", "Platform building", "models", "linked", "missing", 64_000_000, [file("platform.ifc", "project", "../models/platform.ifc", "missing")],
			{"revision": "C01", "status": "published"}),
		entry("s-5", "Aerial photograph", "imagery", "embedded", "embedded", 212_000_000, [file("aerial.tif")]),
		entry("s-6", "Buildings", "buildings", "online", "embedded", 0, []),
	]
	fake.project_bytes = 226_000_000
	fake.embedded_bytes = 212_000_000
	return fake


## Gives `store` this backend instead of the real one.
func serve(store: ReferenceStore) -> void:
	store.requester = request
	store.online = func() -> bool: return true
	store.job_ids = func() -> String: return "job-fake"


func held_reference(source_id: String) -> Dictionary:
	for held in references:
		if held["source_id"] == source_id:
			return held
	return {}


func methods() -> Array:
	return requests.map(func(sent: Dictionary) -> String: return sent["method"])


## The params of the last request of `method`, or {}.
func last(method: String) -> Dictionary:
	for index in range(requests.size() - 1, -1, -1):
		if requests[index]["method"] == method:
			return requests[index]["params"]
	return {}


func request(method: String, params: Dictionary) -> IpcEnvelope:
	requests.append({"method": method, "params": params.duplicate(true)})
	if answers.has(method):
		var answer: Dictionary = answers[method]
		answers.erase(method)
		return _envelope(method, answer)
	var held := held_reference(String(params.get("source_id", "")))
	match method:
		"reference.list", "reference.check":
			var known: Array = []
			for root: String in roots:
				known.append({"name": root, "mapped": not String(roots[root]).is_empty()})
			return _envelope(method, {"revision": 1, "references": references, "project_bytes": project_bytes, "embedded_bytes": embedded_bytes, "roots": known})
		"reference.set_storage":
			held["storage"] = params["storage"]
			held["state"] = "embedded" if params["storage"] == "embedded" else "ok"
			for held_file: Dictionary in held["files"]:
				var linked: bool = params["storage"] == "linked"
				held_file.merge({"root": "project" if linked else "", "path": "demo_files/" + String(held_file["name"]) if linked else "", "state": held["state"]}, true)
			return _envelope(method, held)
		"reference.locate":
			held["state"] = "ok"
			return _envelope(method, held)
		"reference.reload":
			held["state"] = "ok"
			return _envelope(method, {"reference": held, "added": 3, "changed": 1, "unchanged": 40, "removed": 2, "warnings": [], "warning_refs": []})
		"reference.set_info":
			held["info"] = params["info"]
			return _envelope(method, held)
		"reference.set_root":
			roots[params["name"]] = String(params["folder"]) if params["folder"] != null else ""
			return _envelope(method, {"roots": _places()})
		"reference.roots":
			return _envelope(method, {"roots": _places()})
		"project.pack":
			return _envelope(method, {"path": params["path"], "form": params["form"], "bytes": 1_480_000_000,
				"files": [{"source_id": "", "path": "demo.coypub", "size": 1}, {"source_id": "s-1", "path": "links/terrain_north.tif", "size": 1}],
				"left_out": [{"source_id": "s-4", "name": "platform.ifc", "reason_key": "reference.file_missing", "message": "'platform.ifc' is not where its link says"}]})
	return _envelope(method, {})


func _places() -> Array:
	return roots.keys().map(func(root: String) -> Dictionary: return {"name": root, "folder": roots[root] if not String(roots[root]).is_empty() else null})


static func _envelope(method: String, answer: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.method = method
	envelope.type = "err" if answer.has("code") and answer.has("message") and not answer.has("status") else "res"
	envelope.error = answer if envelope.type == "err" else {}
	envelope.result = answer.duplicate(true) if envelope.type == "res" else {}
	envelope.blobs = {}
	return envelope
