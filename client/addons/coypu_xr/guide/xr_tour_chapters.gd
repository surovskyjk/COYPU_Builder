class_name XrTourChapters
extends RefCounted
## The tour's chapters and steps, and every word of theirs (T-325, contract 1): the card, the list of chapters, the desktop's mirror and the
## tests read them here. What a step waits for is [XrTourSteps]'.

enum Chapter { TRACK, RIDE, MEASURE, REMARK, MODEL, COMFORT }
enum Step {
	LOOK, JUMPS, TURN, RECENTRE,
	ENTER, START, STOP, NEXT_STOP, GET_OUT,
	TAKE_MEASURE, RAILS, CLEAR,
	TAKE_MARKUP, MARK, FILL, SAVE, SEE,
	TABLE, MOVE, SCALE, WALK_THERE,
	TURNING, EDGES, SITTING, TEXT,
}

const COUNT := 6
const STEPS := {
	Chapter.TRACK: [Step.LOOK, Step.JUMPS, Step.TURN, Step.RECENTRE],
	Chapter.RIDE: [Step.ENTER, Step.START, Step.STOP, Step.NEXT_STOP, Step.GET_OUT],
	Chapter.MEASURE: [Step.TAKE_MEASURE, Step.RAILS, Step.CLEAR],
	Chapter.REMARK: [Step.TAKE_MARKUP, Step.MARK, Step.FILL, Step.SAVE, Step.SEE],
	Chapter.MODEL: [Step.TABLE, Step.MOVE, Step.SCALE, Step.WALK_THERE],
	Chapter.COMFORT: [Step.TURNING, Step.EDGES, Step.SITTING, Step.TEXT],
}
## The choice each step of the last chapter is about.
const CHOICES := {
	Step.TURNING: XrPanelUi.TURN, Step.EDGES: XrPanelUi.VIGNETTE, Step.SITTING: XrPanelUi.POSTURE, Step.TEXT: XrPanelUi.TEXT_SIZE,
}


static func chapter_of(step: Step) -> Chapter:
	for chapter: Chapter in STEPS:
		if (STEPS[chapter] as Array).has(step):
			return chapter
	return Chapter.TRACK


static func title_of(chapter: Chapter) -> String:
	match chapter:
		Chapter.TRACK:
			return TranslationServer.translate("On the track")
		Chapter.RIDE:
			return TranslationServer.translate("The ride")
		Chapter.MEASURE:
			return TranslationServer.translate("Measuring")
		Chapter.REMARK:
			return TranslationServer.translate("A markup")
		Chapter.MODEL:
			return TranslationServer.translate("The model")
	return TranslationServer.translate("Comfort")


static func step_title(step: Step) -> String:
	match step:
		Step.LOOK:
			return TranslationServer.translate("Look around")
		Step.JUMPS:
			return TranslationServer.translate("Jump along the track")
		Step.TURN:
			return TranslationServer.translate("Turn on the spot")
		Step.RECENTRE:
			return TranslationServer.translate("Come back to a good position")
		Step.ENTER:
			return TranslationServer.translate("Enter the cab")
		Step.START:
			return TranslationServer.translate("Start the train")
		Step.STOP:
			return TranslationServer.translate("Stop the train")
		Step.NEXT_STOP:
			return TranslationServer.translate("Go to the next stop")
		Step.GET_OUT:
			return TranslationServer.translate("Get out")
		Step.TAKE_MEASURE:
			return TranslationServer.translate("Switch measuring on")
		Step.RAILS:
			return TranslationServer.translate("Measure between the rails")
		Step.CLEAR:
			return TranslationServer.translate("Read the result and clear it")
		Step.TAKE_MARKUP:
			return TranslationServer.translate("Switch markups on")
		Step.MARK:
			return TranslationServer.translate("Mark what you see")
		Step.FILL:
			return TranslationServer.translate("Say what it is about")
		Step.SAVE:
			return TranslationServer.translate("Save it")
		Step.SEE:
			return TranslationServer.translate("Find it again")
		Step.TABLE:
			return TranslationServer.translate("Put the line on a table")
		Step.MOVE:
			return TranslationServer.translate("Move the model")
		Step.SCALE:
			return TranslationServer.translate("Turn it and scale it")
		Step.WALK_THERE:
			return TranslationServer.translate("Walk to a place on it")
		Step.TURNING:
			return TranslationServer.translate("How you turn")
		Step.EDGES:
			return TranslationServer.translate("Dark edges in motion")
		Step.SITTING:
			return TranslationServer.translate("Sitting or standing")
	return TranslationServer.translate("Size of the text")


## What to do in `step`, in two short sentences at the most. `facts` is what [method XrTourSteps.facts] tells: the hands, the next stop,
## what was measured.
static func text_of(step: Step, facts: Dictionary) -> String:
	var panel_button := XrActions.control_name(XrActions.UPPER, facts["holding"])
	var train_button := XrActions.control_name(XrActions.LOWER, facts["pointing"])
	match step:
		Step.LOOK:
			return TranslationServer.translate("Everything here has its true size. Look at the orange marker: turn your head, or push the stick to the side.")
		Step.JUMPS:
			return TranslationServer.translate("Push the stick forward, aim at the nearest ring and let the stick go. Follow the rings for %s.") \
					% Fmt.length_m(XrTourSteps.JUMPS_M, 0)
		Step.TURN:
			return TranslationServer.translate("Push the stick to the side, then let it go. You turn, and the place you stand on stays the same.")
		Step.RECENTRE:
			return TranslationServer.translate("Hold the button %s for about a second. Do so whenever you feel lost or stand badly.") % panel_button
		Step.ENTER:
			return TranslationServer.translate("Open the panel with the button %s, then point at Cab and pull the trigger. You will sit at the driver's place.") \
					% panel_button
		Step.START:
			return TranslationServer.translate("Press the button %s. The train starts, and you ride with it.") % train_button
		Step.STOP:
			if bool(facts.get("standing", false)):
				return TranslationServer.translate("The train stands. Press the button %s to start it, and once more to stop it.") % train_button
			return TranslationServer.translate("Press the button %s again. The train stops at once.") % train_button
		Step.NEXT_STOP:
			return TranslationServer.translate("Open the panel and press %s among the places. The train is there at once.") % facts.get("stop", "")
		Step.GET_OUT:
			return TranslationServer.translate("Open the panel and press Walk. You will stand on the ground beside the train.")
		Step.TAKE_MEASURE:
			return TranslationServer.translate("Open the panel, press Tools, then Measure. After that, each pull of the trigger sets a point.")
		Step.RAILS:
			return TranslationServer.translate("Point at the top of one marked rail and pull the trigger. Then do the same on the other rail.")
		Step.CLEAR:
			return TranslationServer.translate("You measured %s: the rails are %s apart inside, and %s between their middles. Press Clear on the panel, under Tools, then Next.") \
					% [facts.get("measured", ""), facts.get("inner", ""), facts.get("middle", "")]
		Step.TAKE_MARKUP:
			return TranslationServer.translate("Open the panel, press Tools, then Markup. A markup keeps a place, a short text and a picture of your view.")
		Step.MARK:
			if bool(facts.get("object", false)):
				return TranslationServer.translate("Point at the framed object and pull the trigger.")
			return TranslationServer.translate("Point at the ring on the ground and pull the trigger.")
		Step.FILL:
			return TranslationServer.translate("Choose on the panel what kind of markup it is, and one of the short texts.")
		Step.SAVE:
			return TranslationServer.translate("Press Save on the panel. The markup becomes a review topic of the project.")
		Step.SEE:
			if bool(facts.get("deleting", false)):
				return TranslationServer.translate("Deleting…")
			return TranslationServer.translate("Your markup has a marker in the model now. On the desktop it is on the Review tab, under Topics.")
		Step.TABLE:
			return TranslationServer.translate("Open the panel and press Table. The line becomes a model before you.")
		Step.MOVE:
			return TranslationServer.translate("Hold the grip button of one controller and move your hand. The model goes with it.")
		Step.SCALE:
			return TranslationServer.translate("Hold both grip buttons. Move your hands apart to enlarge the model, or around each other to turn it.")
		Step.WALK_THERE:
			return TranslationServer.translate("Move the place you want under the ring in the middle of the table. Then press Walk on the panel.")
		Step.TURNING:
			return TranslationServer.translate("Turning by steps is the calmest. Change it with the first button, and try it with the stick.")
		Step.EDGES:
			return TranslationServer.translate("The edges of the view darken while a ride or a smooth turn moves you. It helps against feeling sick.")
		Step.SITTING:
			return TranslationServer.translate("Sitting raises your eyes to the height of a standing person. Choose what you are doing now.")
	return TranslationServer.translate("Choose the size you read without effort. This card changes with it.")
