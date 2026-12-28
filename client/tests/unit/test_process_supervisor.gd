extends GdUnitTestSuite
## Unit tests for the pure parts of `IpcProcessSupervisor` (T-126): the spawn arguments and the startup
## line. No process is started. The token must never be among the spawn arguments (ADR 0010).

const _LINE := '{"port": 51234, "token": "tok-abc_123", "pid": 4242, "protocol": "2"}'


func test_spawn_arguments_add_the_port_and_the_app_to_watch() -> void:
	var base := PackedStringArray(["run", "--project", "/projects/b", "coypu-builder-backend", "serve"])
	var full := IpcProcessSupervisor.build_args(base)
	assert_array(full).is_equal(
		["run", "--project", "/projects/b", "coypu-builder-backend", "serve", "--port", "0", "--exit-with-parent", str(OS.get_process_id())]
	)


func test_spawn_arguments_carry_no_token_option_and_do_not_mutate_the_input() -> void:
	var base := PackedStringArray(["serve"])
	var full := IpcProcessSupervisor.build_args(base)
	assert_int(base.size()).is_equal(1)
	for arg in full:
		assert_bool(arg.contains("token")).is_false()


func test_startup_line_yields_port_and_token() -> void:
	var parsed := IpcProcessSupervisor.parse_startup_line(_LINE)
	assert_int(parsed["port"]).is_equal(51234)
	assert_str(parsed["token"]).is_equal("tok-abc_123")
	assert_int(parsed["pid"]).is_equal(4242)


func test_startup_line_without_a_token_yields_an_empty_one() -> void:
	var parsed := IpcProcessSupervisor.parse_startup_line('{"port": 7, "pid": 1, "protocol": "2"}')
	assert_int(parsed["port"]).is_equal(7)
	assert_str(parsed["token"]).is_empty()
	assert_int(parsed["pid"]).is_equal(1)


func test_lines_that_are_not_startup_lines_are_ignored() -> void:
	assert_that(IpcProcessSupervisor.parse_startup_line("")).is_equal({})
	assert_that(IpcProcessSupervisor.parse_startup_line("not json")).is_equal({})
	assert_that(IpcProcessSupervisor.parse_startup_line("[1, 2]")).is_equal({})
	assert_that(IpcProcessSupervisor.parse_startup_line('{"status": "ok"}')).is_equal({})


# --- T-159: the startup accumulator, the output ring, the token scrub and the log folder ----------------


func test_a_partial_startup_chunk_stays_pending_until_its_newline_arrives() -> void:
	var first := IpcProcessSupervisor.split_first_line('{"port": 7, "to'.to_utf8_buffer())
	assert_bool(first["found"]).is_false()
	var second := IpcProcessSupervisor.split_first_line('{"port": 7, "token": "t"}\n'.to_utf8_buffer())
	assert_bool(second["found"]).is_true()
	assert_str((second["line"] as PackedByteArray).get_string_from_utf8()).is_equal('{"port": 7, "token": "t"}\n')
	assert_int((second["rest"] as PackedByteArray).size()).is_equal(0)


func test_two_lines_in_one_chunk_are_split_in_order() -> void:
	var chunk := "first\nsecond\n".to_utf8_buffer()
	var one := IpcProcessSupervisor.split_first_line(chunk)
	assert_str((one["line"] as PackedByteArray).get_string_from_utf8()).is_equal("first\n")
	var two := IpcProcessSupervisor.split_first_line(one["rest"])
	assert_str((two["line"] as PackedByteArray).get_string_from_utf8()).is_equal("second\n")
	assert_int((two["rest"] as PackedByteArray).size()).is_equal(0)


func test_bytes_after_the_newline_are_the_rest_and_stay_unparsed() -> void:
	var split := IpcProcessSupervisor.split_first_line("line\nabc".to_utf8_buffer())
	assert_bool(split["found"]).is_true()
	assert_str((split["rest"] as PackedByteArray).get_string_from_utf8()).is_equal("abc")


func test_the_ring_keeps_only_its_last_64_KiB_and_ends_with_the_last_chunk() -> void:
	var ring := PackedByteArray()
	var chunk := PackedByteArray()
	chunk.resize(1024)
	chunk.fill(120)
	for index in range(200):
		ring = IpcProcessSupervisor.bounded_ring(ring, chunk, IpcProcessSupervisor.OUTPUT_RING_BYTES)
	ring = IpcProcessSupervisor.bounded_ring(ring, "END".to_utf8_buffer(), IpcProcessSupervisor.OUTPUT_RING_BYTES)
	assert_int(ring.size()).is_equal(IpcProcessSupervisor.OUTPUT_RING_BYTES)
	assert_str(ring.slice(ring.size() - 3).get_string_from_utf8()).is_equal("END")


func test_a_ring_cut_never_starts_inside_a_utf8_character() -> void:
	var text := "".lpad(40000, "č")
	var ring := IpcProcessSupervisor.bounded_ring(PackedByteArray(), text.to_utf8_buffer(), 65535)
	assert_int(ring.size()).is_equal(65534)
	assert_bool((ring[0] & 0xC0) == 0x80).is_false()


func test_the_ring_cut_moves_to_a_line_boundary_within_4_KiB() -> void:
	var bytes := PackedByteArray()
	bytes.resize(70000)
	bytes.fill(120)
	var first := 70000 - 65536
	bytes[first + 300] = 10
	var tail := IpcProcessSupervisor.tail_bytes(bytes, 65536)
	assert_int(tail.size()).is_equal(70000 - (first + 301))
	assert_int(tail[0]).is_equal(120)


func test_a_tail_shorter_than_its_count_is_returned_whole_even_with_a_newline_at_its_end() -> void:
	var line := "boom-early\r\n".to_utf8_buffer()
	assert_int(IpcProcessSupervisor.tail_bytes(line, 2048).size()).is_equal(line.size())
	assert_str(IpcProcessSupervisor.tail_bytes(line, 2048).get_string_from_utf8()).is_equal("boom-early\r\n")


func test_the_ring_cut_keeps_a_cut_at_the_nominal_point_when_no_line_boundary_is_near() -> void:
	var bytes := PackedByteArray()
	bytes.resize(70000)
	bytes.fill(120)
	bytes[70000 - 65536 + 5000] = 10
	var tail := IpcProcessSupervisor.tail_bytes(bytes, 65536)
	assert_int(tail.size()).is_equal(65536)


func test_a_token_split_across_two_reads_is_scrubbed_once_assembled() -> void:
	var token := "tok-split-2026-secret"
	var ring := IpcProcessSupervisor.bounded_ring(PackedByteArray(), "boom tok-split-".to_utf8_buffer(), 65536)
	ring = IpcProcessSupervisor.bounded_ring(ring, "2026-secret\n".to_utf8_buffer(), 65536)
	var scrubbed := IpcProcessSupervisor.scrub_bytes(ring, token).get_string_from_utf8()
	assert_str(scrubbed).is_equal("boom <token>\n")
	assert_bool(scrubbed.contains(token)).is_false()


func test_an_empty_token_scrubs_nothing() -> void:
	var bytes := "text".to_utf8_buffer()
	assert_str(IpcProcessSupervisor.scrub_bytes(bytes, "").get_string_from_utf8()).is_equal("text")


func test_output_that_is_not_utf8_decodes_without_an_engine_error() -> void:
	var latin := PackedByteArray([0x66, 0xE8, 0x63, 0x68, 0x0A])
	assert_str(IpcProcessSupervisor._text_of(latin)).is_equal("f?ch\n")
	assert_str(IpcProcessSupervisor._text_of("ok č".to_utf8_buffer())).is_equal("ok č")


func test_the_log_folder_is_per_user_and_never_the_runtime_folder() -> void:
	var folder := IpcProcessSupervisor.default_log_dir()
	assert_str(folder).is_not_empty()
	assert_str(folder).is_not_equal(IpcDiscovery.runtime_dir())
	assert_bool(folder.ends_with("logs")).is_true()
