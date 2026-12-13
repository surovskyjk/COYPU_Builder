class_name ChecksFakes
extends RefCounted
## Fake check results for the T-190 client tests: an issue as `checks.issues` sends one, and a reply envelope. Each value is the test's
## own; nothing here evaluates a rule.


static func issue(id: String, design: String, s_from: Variant, s_to: Variant, severity := "error", check := "radius.min") -> Dictionary:
	return {
		"id": id, "check": check, "family": "alignment", "severity": severity, "key": "check." + check, "objects": [design],
		"unit": "m", "args": {"design": design, "pi": 2}, "message": "english", "s_from": s_from, "s_to": s_to, "value": 200.0,
		"limit": 250.0, "note": "", "accepted": false,
	}


## A gauge infringement of `object` on `design` (T-203), as the backend sends one: the object and the design, the station of the worst
## cut, and whether the outline was widened.
static func gauge_issue(id: String, object: String, design: String, s_from: float, s_to: float, widened := 1) -> Dictionary:
	return {
		"id": id, "check": "clearance.gauge", "family": "clearance", "severity": "error", "key": "checks.gauge_infringement",
		"objects": [object, design], "unit": "m", "args": {"design": design, "object": object, "at": s_from, "widened": widened},
		"message": "english", "s_from": s_from, "s_to": s_to, "value": -0.05, "limit": 0.1, "note": "", "accepted": false,
	}


## A clash of objects `a` and `b` near `design` (T-203).
static func clash_issue(id: String, a: String, b: String, design: String, s_from: float, s_to: float) -> Dictionary:
	return {
		"id": id, "check": "clash.objects", "family": "clashes", "severity": "error", "key": "checks.clash", "objects": [a, b],
		"unit": "m", "args": {"design": design, "a": a, "b": b}, "message": "english", "s_from": s_from, "s_to": s_to, "value": 0.1,
		"limit": 0.01, "note": "", "accepted": false,
	}


static func envelope(type: String, result: Dictionary, error: Dictionary = {}) -> IpcEnvelope:
	var reply := IpcEnvelope.new()
	reply.type = type
	reply.result = result
	reply.error = error
	return reply
