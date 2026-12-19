extends GdUnitTestSuite
## T-250 contract 9 (F221): the backend fixture refuses a request it could not send at once, instead of waiting for a reply to an
## empty id, which never comes.

## Far under the fixture's 10 s reply timeout: a refusal that waits for it fails this bound.
const _AT_ONCE_MS := 1000.0


func test_a_request_that_was_not_sent_is_refused_at_once() -> void:
	var fixture := BackendFixture.new()  # never started: it has no client, so nothing can be sent
	var started := Time.get_ticks_msec()
	var reply: IpcEnvelope = await fixture.request("project.get", {})
	var waited_ms := float(Time.get_ticks_msec() - started)
	assert_str(reply.type).is_equal("err")
	assert_str(String(reply.error.get("code", ""))).is_equal(BackendFixture.NOT_SENT_CODE)
	assert_str(String(reply.error.get("message", ""))).contains("project.get")
	assert_str(reply.method).is_equal("project.get")
	assert_float(waited_ms).is_less(TimingBudget.scaled(self, _AT_ONCE_MS))
