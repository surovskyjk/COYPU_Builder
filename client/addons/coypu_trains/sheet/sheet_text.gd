class_name SheetText
extends RefCounted
## A range of cells as the text spreadsheet programs put on the clipboard: rows end with a line break, cells are parted by a tab, and a cell
## that holds either, or a quotation mark, stands in quotation marks with each of its own doubled (T-311).

## The most a paste reads.
const MAX_CELLS := 400000


## The rows of `text`, each an Array of texts, padded to one width. Empty for an empty text.
static func parse(text: String) -> Array[PackedStringArray]:
	var out: Array[PackedStringArray] = []
	if text.is_empty():
		return out
	var body := text.replace("\r\n", "\n").replace("\r", "\n")
	if not body.contains("\""):
		for line: String in body.trim_suffix("\n").split("\n"):
			out.append(line.split("\t"))
		return _padded(out)
	var row := PackedStringArray()
	var at := 0
	var size := body.length()
	while at <= size:
		var cell := ""
		if at < size and body[at] == "\"":
			var end := at + 1
			while end < size:
				var next := body.find("\"", end)
				if next < 0:
					end = -1
					break
				if next + 1 < size and body[next + 1] == "\"":
					end = next + 2
					continue
				end = next
				break
			# A mark that never closes, or that text follows, is a mark the cell begins with, not a quoted cell.
			if end > 0 and end < size and (end + 1 == size or body[end + 1] == "\t" or body[end + 1] == "\n"):
				cell = body.substr(at + 1, end - at - 1).replace("\"\"", "\"")
				at = end + 1
			else:
				var stop := _next_stop(body, at)
				cell = body.substr(at, stop - at)
				at = stop
		else:
			var stop := _next_stop(body, at)
			cell = body.substr(at, stop - at)
			at = stop
		row.append(cell)
		if at >= size:
			out.append(row)
			break
		if body[at] == "\n":
			out.append(row)
			row = PackedStringArray()
			if at + 1 == size:
				break
		at += 1
	return _padded(out)


## The text of `rows` for the clipboard.
static func format(rows: Array[PackedStringArray]) -> String:
	var lines := PackedStringArray()
	for row: PackedStringArray in rows:
		var cells := PackedStringArray()
		for cell: String in row:
			if cell.contains("\t") or cell.contains("\n") or cell.begins_with("\""):
				cells.append("\"" + cell.replace("\"", "\"\"") + "\"")
			else:
				cells.append(cell)
		lines.append("\t".join(cells))
	return "\n".join(lines)


static func _next_stop(body: String, from: int) -> int:
	var tab := body.find("\t", from)
	var line := body.find("\n", from)
	if tab < 0:
		tab = body.length()
	if line < 0:
		line = body.length()
	return mini(tab, line)


static func _padded(rows: Array[PackedStringArray]) -> Array[PackedStringArray]:
	var width := 0
	for row: PackedStringArray in rows:
		width = maxi(width, row.size())
	for i in rows.size():
		if rows[i].size() < width:
			var row := rows[i]
			row.resize(width)
			rows[i] = row
	return rows
