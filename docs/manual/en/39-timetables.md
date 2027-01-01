# 39. Timetables

[Contents](index.md) · [Česky](../cs/39-timetables.md)

The **Timetable** tab in the bottom panel holds the trips of the lines and the duties of the vehicles in two
tables, as a transport company prints them:

- the **line timetable** (the switch at **Line**) has the stops in rows and the trips in columns, one direction at a time;
- the **vehicle timetable** (the switch at **Vehicle**) has what each vehicle does all day, from the depot to the depot.

You type in them as in a spreadsheet, and the trips of any part of the day can then run in the 3D view as
[several trains at once](05-kinematic-playback.md#several-trains-at-once). A timetable is part of the project, and
each change of it is one undo step.

![The vehicle timetable: the first duty with its trips, their departures, arrivals and layovers, and the day's numbers under the table](../img/39-timetables.png)

The line, its direction and the days stand beside the switch, and all other commands are in the menu **⋯** at the
end of the row. For more room click **In a window** in the row of the tabs. Closing the window puts the table back.

## A worked example

A tram line with five stops, a trip every ten minutes from 6:00 to 8:00 both ways, and the vehicles for it.

1. Open the **Timetable** tab, click **New timetable…**, give it a name and click **Make**. The **New line**
   dialog opens.
2. Type the number `4` and this list of stops. The number after the semicolon is the running time from the stop
   before, in minutes. A list copied from two columns of a spreadsheet goes in as it is.

   ```
   Mill
   Market; 2
   Station; 3
   School; 1:30
   Woodside; 2
   ```

   Leave **Trips go back over the same stops** on and click **Add**.
3. Click **Add trips…**. The dialog offers 6:00 to 8:00 every 10 minutes with the numbers 1, 3, 5 and so on, and
   shows the 13 trips it will make. Click **Add**.
4. Press **Ctrl+A** in the table and choose **⋯ ▸ Trips ▸ Copy to the other direction…**. With a layover of 5
   minutes, trip 2 departs from Woodside at 6:13:30, five minutes after trip 1 arrives there.
5. Trip 7 is to leave two minutes later: go to its 6:30 and type `632`, then **Enter**. Its other times follow.
6. Switch to **Vehicle** and click **Make duties…**. The dialog says how many vehicles the day needs before
   anything is stored. Click **Make duties**.

The line under the table shows the day's trips, vehicles and vehicle hours. Point at it for the duties and the
kilometres too.

## Typing

| Key | What it does |
|---|---|
| Arrows, Tab, Enter | Move; with Shift the arrows choose a range |
| Ctrl+arrow, Home, End, Ctrl+A | Go to the end of the filled cells, to the first or last column; choose everything |
| F2, or a double click | Changes the text in the cell; typing replaces it |
| Esc | Leaves the cell as it was |
| Ctrl+C, Ctrl+X, Ctrl+V | Copies, cuts and pastes, also to and from a spreadsheet program |
| Ctrl+D | Fills the range down from its first row, or to the right when it is one row |
| Ctrl+Enter | Writes the typed text into the whole range |
| Ctrl+S | Takes over the cell you are in and saves the project, also in the table's own window |
| Delete | Empties the cells; on whole columns or rows it takes the trips, stops or duties out |

- Half past six is `630`, `6:30` or `6.30`. After midnight go on: `25:10` is ten past one of the next night, and
  the day ends at 30:00. A trip that left at 23:50 may also have `0:02` typed at its next stop, which becomes 24:02.
- `|` means that the trip passes the stop. An empty cell at the end means that the trip ends before it.
- `+5` typed on a range shifts it by five minutes, `-5` back, `+30s` by half a minute.
- A wrong value stays in its cell with a red sign, with the reason under the table, and is never stored.
- The letters and numbers at the edges choose a whole column or row. The right button has the commands.

**In the line timetable**, a trip runs on the line's planned times, in the columns **min** (from the stop before)
and **dwell s**, until you type other times. The first stop's time moves such a trip whole; any other cell changes
that stop alone, and the trip then has times of its own. A time typed in the grey columns on the right adds a trip,
and a name in the last row adds a stop. **Days** takes the codes of the day types, such as `W Sa`, which **Day
types…** in the menu **⋯ ▸ Timetable** changes.

**To paste a timetable from a spreadsheet**, copy it with the names of the stops in its first column and the trips'
numbers in its first row. Each time then goes to its stop and its trip, wherever you paste, and a new number adds a
trip. Capitals and accents in the names do not matter. If the line does not have one of the stops, nothing is pasted
and the status bar names it. A paste that would add stops asks first.

**In the vehicle timetable**, type another number in **Duty** to move a trip to that duty, or drag the trip by the
handle at its left. A new number makes a new duty, no number takes the trip out. The trips without a duty are at the
end of the table. In a duty's first row type when it leaves the depot and when it is back.

## Times from a computed run

**⋯ ▸ Line ▸ Times from a run…** takes the stops and the planned times from a run you computed, rounded up to the
step you choose, so no trip is planned faster than its vehicle can go. A new line can take them too: choose its
**Run there**.

**⋯ ▸ Show as trains…** makes a plan of the trips that depart in a part of the day, for example from 7:00 to 8:00, and
opens it in the **Trains** tab. Only a direction with a run can be shown. The status bar names the trips left out:
those without a run, and those that serve only a part of the line.

## What the check finds

When the check finds something, **Issues** under the table opens the list beside it; a click goes to the cell, which has a small mark in its corner. The
check finds times that go back, a trip faster than its run, two trips with one number, a trip without a duty, and
in a duty trips that overlap, a trip that starts elsewhere than the last one ended, and a layover under the least
one.

## Files

**Export…** and **Import…** are in the menu **⋯ ▸ Timetable**.

- **Workbook (XLSX)** and **Table (CSV)** hold both tables as you see them. Change them in a spreadsheet program
  and read them back.
- **GTFS**, the open exchange format, carries timetables to and from route planners and other programs.
- **PDF** is for printing.

**Read it into the open timetable** is on when the file is an export of that timetable. The file's trips and duties
replace those with the same numbers. What the file does not hold stays: other lines, the other direction, other days.
The dialog says how many trips, stops, lines and duties were added, changed and deleted. **When something would be
deleted, it asks first** and names it.

- A cell that cannot be read keeps the value the timetable has. The dialog lists it with its sheet, row and column.
  When a trip, a stop or a duty would be deleted because of such a cell, nothing is imported until you correct it.
- In a spreadsheet you may type a time as here: `630`, `6:30` or `7.05`. A running time is in minutes: `2` or
  `0:02:00`. A whole number as a dwell is in seconds.
- Change times in the **line** sheet. A time changed only in the **vehicle** sheet changes nothing, and the dialog
  names such trips.

---

Previous: [Working in a team](38-working-in-a-team.md) · Next: [How accurate is it?](40-accuracy.md)
