class_name TourPlacement
extends RefCounted
## Where the tutorial's card goes (T-323): beside what it points at, never over it, inside the window, and clear of an open dialog. Pure.

const GAP_PX := 14.0
const EDGE_PX := 8.0


## The card's place for a card of `card` pixels in a window of `window` pixels. `target` is what the ring goes round, empty for none;
## `blocked` are dialogs over the window, and `giving_way` is what the card covers rather than those: the map. Without room beside the target the card takes the corner that covers least of it.
static func place(window: Vector2, target: Rect2, card: Vector2, blocked: Array[Rect2] = [], giving_way: Array[Rect2] = []) -> Vector2:
	var inside := Rect2(Vector2.ONE * EDGE_PX, (window - card - Vector2.ONE * EDGE_PX * 2.0).max(Vector2.ZERO))
	var best := inside.end
	var least := INF
	for at: Vector2 in _candidates(target, card, inside):
		var spot := Rect2(at.clamp(inside.position, inside.end).round(), card)
		var cost := spot.get_center().distance_to(target.get_center() if target.has_area() else window)
		if target.has_area():
			cost += 1.0e6 * _covered(spot, target.grow(GAP_PX * 0.5))
		for rect in blocked:
			cost += 1.0e4 * _covered(spot, rect)
		for rect in giving_way:
			cost += 1.0e2 * _covered(spot, rect)
		if cost < least:
			least = cost
			best = spot.position
	return best


## Whether the card at `at` covers nothing of the target or the dialogs.
static func is_clear(at: Vector2, card: Vector2, target: Rect2, blocked: Array[Rect2] = []) -> bool:
	var spot := Rect2(at, card)
	if target.has_area() and spot.intersects(target):
		return false
	for rect in blocked:
		if spot.intersects(rect):
			return false
	return true


## How far a dialog of `size` at `x` moves sideways so that the card fits beside it in a window `width` wide; 0 when it fits, or never can.
static func shift_of_dialog(width: float, x: float, size: float, card: float) -> float:
	var need := card + GAP_PX + EDGE_PX
	if x >= need or width - x - size >= need:
		return 0.0
	var room := width - size - EDGE_PX
	return room - x if room >= need else 0.0


static func _candidates(target: Rect2, card: Vector2, inside: Rect2) -> Array[Vector2]:
	var out: Array[Vector2] = []
	if target.has_area():
		var centre := target.get_center() - card * 0.5
		for y: float in [target.position.y, centre.y, target.end.y - card.y]:
			out.append(Vector2(target.end.x + GAP_PX, y))
			out.append(Vector2(target.position.x - GAP_PX - card.x, y))
		for x: float in [target.position.x, centre.x, target.end.x - card.x]:
			out.append(Vector2(x, target.end.y + GAP_PX))
			out.append(Vector2(x, target.position.y - GAP_PX - card.y))
	for x: float in [inside.position.x, inside.get_center().x, inside.end.x]:
		for y: float in [inside.position.y, inside.get_center().y, inside.end.y]:
			out.append(Vector2(x, y))
	return out


static func _covered(spot: Rect2, rect: Rect2) -> float:
	var over := spot.intersection(rect)
	return over.size.x * over.size.y
