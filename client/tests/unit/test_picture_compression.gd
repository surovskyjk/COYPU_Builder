extends GdUnitTestSuite
## Pictures are compressed on worker threads without ever waiting for each other (T-341). The engine's GPU compressor sits on one of these
## threads and lends it to other tasks, so a picture could wait for the compressor under it on the same thread, for ever.

const _WAIT_S := 30.0
const _PICTURES := 48


func test_the_gpu_compressor_is_off() -> void:
	assert_bool(ProjectSettings.get_setting_with_override("rendering/textures/vram_compression/compress_with_gpu")).is_false()


## Every worker is busy with pictures at once, which stopped them all with the GPU compressor on.
func test_many_pictures_at_once_are_all_compressed() -> void:
	var picture := Image.create_empty(TerrainMaterial.IMAGE_SIZE, TerrainMaterial.IMAGE_SIZE, false, Image.FORMAT_RGB8)
	picture.fill(Color(0.4, 0.5, 0.3))
	var sources := PackedByteArray()
	sources.resize(TerrainMaterial.SOURCE_SIZE * TerrainMaterial.SOURCE_SIZE)
	var jpeg := picture.save_jpg_to_buffer()
	var jobs: Dictionary = {}
	for i in _PICTURES:
		var job := {"jpeg": jpeg, "alpha": PackedByteArray(), "source_index": sources}
		jobs[WorkerThreadPool.add_task(TerrainMaterial.decode_job.bind(job), true, "picture")] = job
	var until := Time.get_ticks_msec() + int(_WAIT_S * 1000.0)
	var waiting := jobs.keys()
	while not waiting.is_empty() and Time.get_ticks_msec() < until:
		await get_tree().process_frame
		waiting = waiting.filter(func(task: int) -> bool: return not WorkerThreadPool.is_task_completed(task))
	assert_int(waiting.size()).append_failure_message("pictures that never came").is_equal(0)
	for task: int in jobs:
		if task not in waiting:
			WorkerThreadPool.wait_for_task_completion(task)
			assert_bool(jobs[task]["compressed"]).is_true()
