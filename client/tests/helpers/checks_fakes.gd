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


static func envelope(type: String, result: Dictionary, error: Dictionary = {}) -> IpcEnvelope:
	var reply := IpcEnvelope.new()
	reply.type = type
	reply.result = result
	reply.error = error
	return reply
