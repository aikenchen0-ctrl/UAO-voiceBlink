from __future__ import annotations

from pathlib import Path


JAVA_FILE = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "src"
    / "main"
    / "java"
    / "com"
    / "twinkle"
    / "android"
    / "MainActivity.java"
)


def test_audio_initialization_handles_android_error_codes_and_failed_fallbacks():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "resolveAudioBufferSize(" in source
    assert "minBufferSize <= 0" in source
    assert "createAudioRecord(" in source
    assert "MediaRecorder.AudioSource.UNPROCESSED" in source
    assert "MediaRecorder.AudioSource.MIC" in source
    assert "AudioRecord.STATE_INITIALIZED" in source
    assert "Unable to initialize AudioRecord" in source
    assert "createAudioTrack(" in source
    assert "AudioTrack.STATE_INITIALIZED" in source
    assert "Unable to initialize AudioTrack" in source


def test_audio_loop_falls_back_to_mic_when_unprocessed_input_is_silent():
    source = JAVA_FILE.read_text(encoding="utf-8")
    loop_index = source.index("private void runAudioLoop()")
    buffer_index = source.index("private int resolveAudioBufferSize")
    loop_body = source[loop_index:buffer_index]
    fallback_index = source.index("private AudioRecord recreateAudioRecordWithMic")
    create_index = source.index("private AudioRecord createAudioRecord")
    fallback_body = source[fallback_index:create_index]

    assert "private static final int SILENT_INPUT_FALLBACK_CHUNKS = 3;" in source
    assert "private int silentInputChunks = 0;" in source
    assert "silentInputChunks = 0;" in source
    assert "isSilentPcm16(rxPcm16, readBytes)" in loop_body
    assert "silentInputChunks >= SILENT_INPUT_FALLBACK_CHUNKS" in loop_body
    assert 'activeAudioInputSource.equals("UNPROCESSED")' in loop_body
    assert "recorder = recreateAudioRecordWithMic(recorder, recordBuffer);" in loop_body
    assert 'Log.i(TAG, "AudioRecord UNPROCESSED returned silence; falling back to MIC")' in loop_body
    assert "private boolean isSilentPcm16(byte[] data, int byteCount)" in source
    assert "private AudioRecord recreateAudioRecordWithMic(AudioRecord currentRecorder, int bufferSizeBytes)" in source
    assert "createAudioRecordForSource(MediaRecorder.AudioSource.MIC, \"MIC\", bufferSizeBytes)" in fallback_body


def test_audio_input_output_device_extras_route_android_audio_devices():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import android.media.AudioDeviceInfo;" in source
    assert "import android.media.AudioManager;" in source
    assert "private int requestedInputDeviceId = -1;" in source
    assert "private int requestedOutputDeviceId = -1;" in source
    assert "requestedInputDeviceId = inputDevice;" in source
    assert "requestedOutputDeviceId = outputDevice;" in source
    assert "findAudioDeviceById(AudioManager.GET_DEVICES_INPUTS, requestedInputDeviceId)" in source
    assert "findAudioDeviceById(AudioManager.GET_DEVICES_OUTPUTS, requestedOutputDeviceId)" in source
    assert "recorder.setPreferredDevice(preferredInput)" in source
    assert "player.setPreferredDevice(preferredOutput)" in source
    assert "private AudioDeviceInfo findAudioDeviceById(int flags, int deviceId)" in source
    assert "audioManager.getDevices(flags)" in source


def test_android_audio_runtime_metadata_is_written_after_python_session_metadata():
    source = JAVA_FILE.read_text(encoding="utf-8")
    loop_index = source.index("private void runAudioLoop()")
    camera_index = source.index("private void startCameraRecording")
    loop_body = source[loop_index:camera_index]
    finally_body = loop_body[loop_body.index("finally {") :]
    audio_metadata_index = source.index("private void writeAndroidAudioMetadata")
    read_index = source.index("private int readFullAudioRecordPcm16")
    metadata_body = source[audio_metadata_index:read_index]

    assert "private String activeAudioInputSource = \"\";" in source
    assert "writeAndroidAudioMetadata(recorder, player, recordBuffer, trackBuffer);" in finally_body
    assert finally_body.index("closePythonSession(audioLoopShutdownReason)") < finally_body.index(
        "writeAndroidAudioMetadata(recorder, player, recordBuffer, trackBuffer);"
    )
    assert 'metadata.put("android_audio_runtime", androidAudio)' in metadata_body
    assert 'androidAudio.put("input_backend", "AudioRecord")' in metadata_body
    assert 'androidAudio.put("output_backend", "AudioTrack")' in metadata_body
    assert 'androidAudio.put("input_source", activeAudioInputSource)' in metadata_body
    assert 'androidAudio.put("requested_input_device_id", requestedInputDeviceId)' in metadata_body
    assert 'androidAudio.put("requested_output_device_id", requestedOutputDeviceId)' in metadata_body
    assert 'androidAudio.put("routed_input_device_id", audioDeviceId(recorder.getRoutedDevice()))' in metadata_body
    assert 'androidAudio.put("routed_output_device_id", audioDeviceId(player.getRoutedDevice()))' in metadata_body
    assert 'androidAudio.put("record_buffer_size_bytes", recordBuffer)' in metadata_body
    assert 'androidAudio.put("track_buffer_size_bytes", trackBuffer)' in metadata_body


def test_audio_loop_uses_pcm16_tx_bridge_without_per_sample_tx_conversion():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'callAttr("next_tx_pcm16", chunkSize)' in source
    assert 'callAttr("process_rx_pcm16_summary_with_cached_tx", rxPcm16, readBytes, chunkSize)' in source
    assert "byte[] txPcm16" in source
    assert ".toJava(byte[].class)" in source
    assert "pyListToFloats" not in source
    assert "floatsToPcm16" not in source
    assert 'callAttr("next_tx_chunk", CHUNK_SIZE).asList()' not in source


def test_audio_loop_uses_pcm16_rx_bridge_without_per_sample_rx_conversion():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "byte[] rxPcm16" in source
    assert 'callAttr("process_rx_pcm16_summary_with_cached_tx", rxPcm16, readBytes, chunkSize)' in source
    assert "short[] rxShorts" not in source
    assert "pcm16ToFloats" not in source
    assert "float[] rxFloats" not in source


def test_publish_result_uses_active_mode_result_instead_of_always_blink():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'private String detectorMode = "blink";' in source
    assert "detectorMode = mode;" in source
    publish_body = source[source.index("private void publishResult"):source.index("private void setStatus")]
    assert 'dictValue(result, "is_event")' in publish_body
    assert 'dictValue(result, "event_id")' in publish_body
    assert 'dictValue(result, "time_s")' in publish_body
    assert 'dictValue(result, "score")' in publish_body
    assert 'optionalDoubleValue(result, "detector_score", score)' in publish_body
    assert 'optionalStringValue(result, "score_source", "detector_score")' in publish_body
    assert 'dictValue(result, "threshold")' in publish_body
    assert 'dictValue(result, "motion_energy")' in publish_body
    assert "private PyObject dictValue(PyObject dict, String key)" in source
    assert "private double optionalDoubleValue(PyObject dict, String key, double defaultValue)" in source
    assert "private String optionalStringValue(PyObject dict, String key, String defaultValue)" in source
    assert 'dict.callAttr("get", key)' in source
    assert 'result.get("is_event")' not in publish_body
    assert 'result.get(detectorMode)' not in publish_body
    assert 'result.get("blink")' not in publish_body
    assert '"WAVE DETECTED"' in publish_body
    assert '"BLINK CANDIDATE"' in publish_body


def test_activity_embeds_realtime_acoustic_blink_visualization_without_touching_core():
    source = JAVA_FILE.read_text(encoding="utf-8")
    build_ui_body = source[source.index("private void buildUi()"):source.index("private Button buildMarkerButton")]
    publish_body = source[source.index("private void publishResult"):source.index("private PyObject dictValue")]
    visualization_body = source[
        source.index("private static class AcousticBlinkVisualizationView"):
        source.index("private PyObject dictValue")
    ]

    assert "import android.graphics.Canvas;" in source
    assert "import android.graphics.Paint;" in source
    assert "private AcousticBlinkVisualizationView acousticVisualizationView;" in source
    assert "acousticVisualizationView = new AcousticBlinkVisualizationView(this);" in build_ui_body
    assert "root.addView(acousticVisualizationView" in build_ui_body
    assert "acousticVisualizationView.clear();" in source
    assert "dictValue(result, \"score\").toDouble()" in publish_body
    assert "dictValue(result, \"time_s\").toDouble()" in publish_body
    assert "optionalDoubleValue(result, \"fmcw_score\", 0.0)" in publish_body
    assert "dictValue(result, \"threshold\").toDouble()" in publish_body
    assert "dictValue(result, \"motion_energy\").toDouble()" in publish_body
    assert "acousticVisualizationView.addSample(timeS, score, threshold, motion, fmcwScore, isEvent, eventId);" in publish_body
    assert "private static class AcousticBlinkVisualizationView extends View" in source
    assert "private static final int MAX_SAMPLES = 160;" in visualization_body
    assert "private final double[] timeHistory = new double[MAX_SAMPLES];" in visualization_body
    assert "private final double[] fmcwHistory = new double[MAX_SAMPLES];" in visualization_body
    assert "protected void onDraw(Canvas canvas)" in visualization_body
    assert "drawSeries(canvas, scoreHistory" in visualization_body
    assert "drawSeries(canvas, fmcwHistory" in visualization_body
    assert "drawSeries(canvas, thresholdHistory" in visualization_body
    assert "drawSeries(canvas, motionHistory" in visualization_body
    assert "eventHistory[index] = isEvent;" in visualization_body
    assert "timeHistory[index] = finiteOrZero(timeS);" in visualization_body
    assert visualization_body.index("drawSeries(canvas, scoreHistory") < visualization_body.index("drawSeries(canvas, fmcwHistory")


def test_audio_record_short_reads_are_accumulated_to_source_chunk_boundary():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private int readFullAudioRecordPcm16(AudioRecord recorder, byte[] data)" in source
    assert "while (offset < data.length && running.get())" in source
    assert "recorder.read(data, offset, data.length - offset)" in source
    assert "AudioRecord read failed" in source
    assert "int readBytes = readFullAudioRecordPcm16(recorder, rxPcm16)" in source
    assert 'callAttr("process_rx_pcm16_summary_with_cached_tx", rxPcm16, readBytes, chunkSize)' in source
    assert "recorder.read(rxPcm16, 0, rxPcm16.length)" not in source


def test_audio_track_short_writes_are_completed_or_reported():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private void writeAllAudioTrackPcm16(AudioTrack player, byte[] data)" in source
    assert "while (offset < data.length)" in source
    assert "player.write(data, offset, data.length - offset)" in source
    assert "AudioTrack write failed" in source
    assert "writeAllAudioTrackPcm16(player, txPcm16)" in source
    assert "player.write(txPcm16, 0, txPcm16.length)" not in source


def test_start_stop_controls_session_lifecycle():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'new Kwarg("auto_start_session", false)' in source
    assert 'boolean autoStart = booleanExtra("auto_start", false, "auto_start", "auto-start")' in source
    assert "if (autoStart) {" in source
    assert "startDetection();" in source
    assert 'engine.callAttr("start_session_dir")' in source
    assert 'stopDetection("user_stop")' in source
    assert 'audioLoopShutdownReason = shutdownReason' in source
    assert "closePythonSession(audioLoopShutdownReason)" in source
    assert 'stopDetection("android_activity_destroyed")' in source


def test_activity_destroy_preserves_android_destroy_shutdown_reason():
    source = JAVA_FILE.read_text(encoding="utf-8")
    destroy_index = source.index("protected void onDestroy()")
    toggle_index = source.index("private void buildUi()")
    destroy_body = source[destroy_index:toggle_index]
    no_arg_stop_index = source.index("private void stopDetection()")
    reason_stop_index = source.index("private void stopDetection(String shutdownReason)")
    close_index = source.index("private synchronized void closePythonSession")
    no_arg_stop_body = source[no_arg_stop_index:reason_stop_index]
    reason_stop_body = source[reason_stop_index:close_index]

    assert 'stopDetection("android_activity_destroyed")' in destroy_body
    assert "stopDetection();" not in destroy_body
    assert 'closePythonSession("android_activity_destroyed")' not in destroy_body
    assert 'stopDetection("user_stop")' in no_arg_stop_body
    assert "audioLoopShutdownReason = shutdownReason" in reason_stop_body


def test_activity_stop_closes_active_session_before_lifecycle_stops_camerax():
    source = JAVA_FILE.read_text(encoding="utf-8")
    stop_index = source.index("protected void onStop()")
    permissions_index = source.index("public void onRequestPermissionsResult")
    stop_body = source[stop_index:permissions_index]

    assert "if (running.get()) {" in stop_body
    assert 'stopDetection("android_activity_stopped")' in stop_body
    assert stop_body.index('stopDetection("android_activity_stopped")') < stop_body.index(
        "lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_STOP)"
    )


def test_audio_loop_closes_python_session_when_thread_exits():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    reason_stop_index = source.index('private void stopDetection(String shutdownReason)')
    loop_index = source.index('private void runAudioLoop()')
    buffer_index = source.index('private int resolveAudioBufferSize')
    start_body = source[start_index:stop_index]
    no_arg_stop_body = source[stop_index:reason_stop_index]
    reason_stop_body = source[reason_stop_index:loop_index]
    loop_body = source[loop_index:buffer_index]
    finally_body = loop_body[loop_body.index("finally {") :]

    assert 'private volatile String audioLoopShutdownReason = "audio_loop_stopped"' in source
    assert 'audioLoopShutdownReason = "audio_loop_stopped"' in start_body
    assert 'stopDetection("user_stop")' in no_arg_stop_body
    assert 'audioLoopShutdownReason = shutdownReason' in reason_stop_body
    assert 'audioLoopShutdownReason = "audio_loop_error: " + ex.getMessage()' in loop_body
    assert "closePythonSession(audioLoopShutdownReason)" in loop_body
    assert finally_body.index("closePythonSession(audioLoopShutdownReason)") < finally_body.index("runOnUiThread")


def test_python_session_close_is_idempotent_across_android_threads():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    close_index = source.index('private synchronized void closePythonSession')
    marker_index = source.index('private void writeManualMarker')
    start_body = source[start_index:stop_index]
    close_body = source[close_index:marker_index]

    assert "private volatile boolean pythonSessionActive = false" in source
    assert "pythonSessionActive = true" in start_body
    assert "private synchronized void closePythonSession(String reason)" in source
    assert "if (engine == null || !pythonSessionActive)" in close_body
    assert "pythonSessionActive = false" in close_body
    assert close_body.index("pythonSessionActive = false") < close_body.index('engine.callAttr("stop_session", reason)')


def test_android_runtime_config_can_override_source_cli_equivalent_parameters():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private int sampleRate" in source
    assert "private int chunkSize" in source
    assert "private float maxDurationS" in source
    assert "intExtra(" in source
    assert "floatExtra(" in source
    assert "stringExtra(" in source
    assert "booleanExtra(" in source
    assert 'intExtra("sample_rate", DEFAULT_SAMPLE_RATE, "sample_rate", "sample-rate")' in source
    assert 'floatExtra("frequency", 18_500.0f)' in source
    assert 'floatExtra("duration_s", -1.0f, "duration")' in source
    assert 'intExtra("input_device", -1, "input_device", "input-device")' in source
    assert 'intExtra("output_device", -1, "output_device", "output-device")' in source
    assert 'intExtra("camera_index", 0, "camera_index", "camera-index")' in source
    assert 'choiceExtra("camera_backend", "auto", new String[]{"auto", "any", "avfoundation"}, "camera_backend", "camera-backend")' in source
    assert 'intExtra("camera_width", defaultCameraWidth(), "camera_width", "camera-width")' in source
    assert 'intExtra("camera_height", defaultCameraHeight(), "camera_height", "camera-height")' in source
    assert 'floatExtra("camera_fps", 30.0f, "camera_fps", "camera-fps")' in source
    assert 'booleanExtra("list_cameras", false, "list_cameras", "list-cameras")' in source
    assert 'intExtra("camera_probe_count", 5, "camera_probe_count", "camera-probe-count")' in source
    assert 'floatExtra("visual_ear_threshold", 0.22f, "visual_ear_threshold", "visual-ear-threshold")' in source
    assert 'intExtra("visual_consecutive_frames", 3, "visual_consecutive_frames", "visual-consecutive-frames")' in source
    assert 'floatExtra("visual_min_detection_confidence", 0.5f, "visual_min_detection_confidence", "visual-min-detection-confidence")' in source
    assert 'floatExtra("visual_min_tracking_confidence", 0.5f, "visual_min_tracking_confidence", "visual-min-tracking-confidence")' in source
    assert 'choiceExtra("fmcw_emission", "linear", new String[]{"linear", "linear_tukey", "cw_fmcw_hybrid", "triangle"}, "fmcw_emission", "fmcw-emission")' in source
    assert 'new Kwarg("sample_rate", sampleRate)' in source
    assert 'new Kwarg("chunk_size", chunkSize)' in source
    assert 'new Kwarg("tone_hz", toneHz)' in source
    assert 'new Kwarg("input_device", inputDevice)' in source
    assert 'new Kwarg("output_device", outputDevice)' in source
    assert 'new Kwarg("camera_index", cameraIndex)' in source
    assert 'new Kwarg("camera_backend", cameraBackend)' in source
    assert 'new Kwarg("camera_width", cameraWidth)' in source
    assert 'new Kwarg("camera_height", cameraHeight)' in source
    assert 'new Kwarg("camera_fps", cameraFps)' in source
    assert 'new Kwarg("list_cameras", listCameras)' in source
    assert 'new Kwarg("camera_probe_count", cameraProbeCount)' in source
    assert 'new Kwarg("visual_ear_threshold", visualEarThreshold)' in source
    assert 'new Kwarg("visual_consecutive_frames", visualConsecutiveFrames)' in source
    assert 'new Kwarg("visual_min_detection_confidence", visualMinDetectionConfidence)' in source
    assert 'new Kwarg("visual_min_tracking_confidence", visualMinTrackingConfidence)' in source
    assert 'new Kwarg("fmcw_freq_low", fmcwFreqLow)' in source
    assert 'new Kwarg("fmcw_freq_high", fmcwFreqHigh)' in source
    assert 'new Kwarg("fmcw_chirp_duration", fmcwChirpDuration)' in source
    assert 'new Kwarg("fmcw_lowpass_cutoff", fmcwLowpassCutoff)' in source
    assert 'new Kwarg("fmcw_motion_amplitude_floor", fmcwMotionAmplitudeFloor)' in source
    assert 'new Kwarg("fmcw_emission", fmcwEmission)' in source
    assert 'new Kwarg("twinkle_fmcw_min_amplitude", twinkleFmcwMinAmplitude)' in source
    assert 'new Kwarg("twinkle_fmcw_min_score", twinkleFmcwMinScore)' in source
    assert 'new Kwarg("twinkle_fmcw_phase_pair_weight", twinkleFmcwPhasePairWeight)' in source
    assert 'new Kwarg("twinkle_fmcw_max_amplitude_delta_ratio", twinkleFmcwMaxAmplitudeDeltaRatio)' in source
    assert 'new Kwarg("twinkle_fmcw_min_range_spread_ratio", twinkleFmcwMinRangeSpreadRatio)' in source
    assert 'new Kwarg("twinkle_fmcw_refractory_s", twinkleFmcwRefractoryS)' in source
    assert 'new Kwarg("twinkle_fmcw_use_orthogonality", twinkleFmcwUseOrthogonality)' in source
    assert 'new Kwarg("max_duration_s", maxDurationS < 0.0f ? null : maxDurationS)' in source


def test_android_runtime_defaults_match_source_cli_defaults():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'String mode = choiceExtra("mode", "blink", new String[]{"wave", "blink"})' in source
    assert 'String signalMode = choiceExtra("signal_mode", "uao_pulse", new String[]{"tone", "fmcw", "uao_pulse"}, "signal_mode", "signal-mode")' in source
    assert 'float toneHz = floatExtra("frequency", 18_500.0f)' in source
    assert 'float amplitude = floatExtra("amplitude", 0.12f)' in source


def test_android_runtime_rejects_invalid_source_cli_choice_values_before_session_start():
    source = JAVA_FILE.read_text(encoding="utf-8")
    initialize_index = source.index("private void initializePython()")
    resolver_index = source.index("private int resolveChunkSize")
    initialize_body = source[initialize_index:resolver_index]

    assert 'choiceExtra("mode", "blink", new String[]{"wave", "blink"})' in initialize_body
    assert (
        'choiceExtra("blink_method", "twinkle", '
        'new String[]{"old_twinkle", "blinklistener", "bump", "twinkle", "shape", "motion", '
        '"pulse", "hybridpulse", "hybridcluster", "highrecall", "neural", "nerual", "both"}, '
        '"blink_method", "blink-method")'
    ) in initialize_body
    assert 'choiceExtra("signal_mode", "uao_pulse", new String[]{"tone", "fmcw", "uao_pulse"}, "signal_mode", "signal-mode")' in initialize_body
    assert (
        'choiceExtra("fmcw_emission", "linear", '
        'new String[]{"linear", "linear_tukey", "cw_fmcw_hybrid", "triangle"}, '
        '"fmcw_emission", "fmcw-emission")'
    ) in initialize_body
    assert "private String choiceExtra(" in source
    assert "Invalid value for " in source


def test_python_engine_initialization_failure_keeps_android_controls_disabled():
    source = JAVA_FILE.read_text(encoding="utf-8")
    initialize_index = source.index("private void initializePython()")
    resolver_index = source.index("private int resolveChunkSize")
    initialize_body = source[initialize_index:resolver_index]
    assert "private void handleInitializePythonFailure" in source
    failure_index = source.index("private void handleInitializePythonFailure")
    helper_body = source[failure_index:resolver_index]

    assert "try {" in initialize_body[: initialize_body.index('engine = bridge.callAttr(')]
    assert "handleInitializePythonFailure(ex);" in initialize_body
    assert "return;" in initialize_body[initialize_body.index("handleInitializePythonFailure(ex);") :]
    assert "private void handleInitializePythonFailure(Exception ex)" in source
    assert "Log.i(TAG, \"initializePython failed: \" + ex.getMessage())" in helper_body
    assert "engine = null;" in helper_body
    assert "pythonSessionActive = false;" in helper_body
    assert "running.set(false);" in helper_body
    assert "toggleButton.setEnabled(false);" in helper_body
    assert "toggleButton.setText(\"Start\");" in helper_body
    assert "setMarkerButtonsEnabled(false);" in helper_body
    assert "keepScreenOn(false);" in helper_body
    assert 'setStatus("Python initialization failed", ex.getMessage());' in helper_body


def test_android_runtime_config_exposes_full_bridge_supported_detector_surface():
    source = JAVA_FILE.read_text(encoding="utf-8")

    expected = [
        ("wave_history_size", "waveHistorySize"),
        ("wave_min_history", "waveMinHistory"),
        ("wave_threshold_k", "waveThresholdK"),
        ("wave_min_energy", "waveMinEnergy"),
        ("wave_refractory_s", "waveRefractoryS"),
        ("wave_baseline_freeze_s", "waveBaselineFreezeS"),
        ("wave_detection_hold_s", "waveDetectionHoldS"),
        ("blink_history_size", "blinkHistorySize"),
        ("blink_min_history", "blinkMinHistory"),
        ("blink_baseline_freeze_s", "blinkBaselineFreezeS"),
        ("blink_short_window", "blinkShortWindow"),
        ("twinkle_candidate_windows", "twinkleCandidateWindows"),
        ("twinkle_min_candidate_votes", "twinkleMinCandidateVotes"),
        ("blink_phase_pair_lag", "blinkPhasePairLag"),
        ("twinkle_peak_gate_enabled", "twinklePeakGateEnabled"),
        ("twinkle_peak_min_ratio", "twinklePeakMinRatio"),
        ("twinkle_max_peak_score", "twinkleMaxPeakScore"),
        ("twinkle_max_motion_energy", "twinkleMaxMotionEnergy"),
        ("twinkle_max_sign_changes", "twinkleMaxSignChanges"),
        ("twinkle_large_motion_score", "twinkleLargeMotionScore"),
        ("twinkle_large_motion_energy", "twinkleLargeMotionEnergy"),
        ("twinkle_large_motion_suppress_s", "twinkleLargeMotionSuppressS"),
        ("shape_smoothing_window", "shapeSmoothingWindow"),
        ("shape_detection_window", "shapeDetectionWindow"),
        ("shape_min_edge_len_s", "shapeMinEdgeLenS"),
        ("shape_max_edge_len_s", "shapeMaxEdgeLenS"),
        ("shape_edge_sigma_k", "shapeEdgeSigmaK"),
        ("shape_refractory_s", "shapeRefractoryS"),
        ("neural_model_path", "neuralModelPath"),
        ("no_camera", "noCamera"),
        ("no_visual_labels", "noVisualLabels"),
        ("input_device", "inputDevice"),
        ("output_device", "outputDevice"),
        ("camera_index", "cameraIndex"),
        ("camera_backend", "cameraBackend"),
        ("camera_width", "cameraWidth"),
        ("camera_height", "cameraHeight"),
        ("camera_fps", "cameraFps"),
        ("list_cameras", "listCameras"),
        ("camera_probe_count", "cameraProbeCount"),
        ("visual_ear_threshold", "visualEarThreshold"),
        ("visual_consecutive_frames", "visualConsecutiveFrames"),
        ("visual_min_detection_confidence", "visualMinDetectionConfidence"),
        ("visual_min_tracking_confidence", "visualMinTrackingConfidence"),
    ]

    for extra_name, variable_name in expected:
        assert f'"{extra_name}"' in source
        assert f'new Kwarg("{extra_name}", {variable_name})' in source


def test_android_runtime_config_accepts_source_cli_style_extra_aliases():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'choiceExtra("mode", "blink", new String[]{"wave", "blink"})' in source
    assert (
        'choiceExtra("blink_method", "twinkle", '
        'new String[]{"old_twinkle", "blinklistener", "bump", "twinkle", "shape", "motion", '
        '"pulse", "hybridpulse", "hybridcluster", "highrecall", "neural", "nerual", "both"}, '
        '"blink_method", "blink-method")'
    ) in source
    assert 'choiceExtra("signal_mode", "uao_pulse", new String[]{"tone", "fmcw", "uao_pulse"}, "signal_mode", "signal-mode")' in source
    assert 'intExtra("sample_rate", DEFAULT_SAMPLE_RATE, "sample_rate", "sample-rate")' in source
    assert 'intExtra("chunk_size", DEFAULT_CHUNK_SIZE, "chunk_size", "chunk-size")' in source
    assert 'floatExtra("duration_s", -1.0f, "duration")' in source
    assert 'intExtra("input_device", -1, "input_device", "input-device")' in source
    assert 'intExtra("output_device", -1, "output_device", "output-device")' in source
    assert 'intExtra("camera_index", 0, "camera_index", "camera-index")' in source
    assert 'choiceExtra("camera_backend", "auto", new String[]{"auto", "any", "avfoundation"}, "camera_backend", "camera-backend")' in source
    assert 'intExtra("camera_width", defaultCameraWidth(), "camera_width", "camera-width")' in source
    assert 'intExtra("camera_height", defaultCameraHeight(), "camera_height", "camera-height")' in source
    assert 'floatExtra("camera_fps", 30.0f, "camera_fps", "camera-fps")' in source
    assert 'booleanExtra("list_cameras", false, "list_cameras", "list-cameras")' in source
    assert 'intExtra("camera_probe_count", 5, "camera_probe_count", "camera-probe-count")' in source
    assert 'floatExtra("visual_ear_threshold", 0.22f, "visual_ear_threshold", "visual-ear-threshold")' in source
    assert 'intExtra("visual_consecutive_frames", 3, "visual_consecutive_frames", "visual-consecutive-frames")' in source
    assert 'floatExtra("visual_min_detection_confidence", 0.5f, "visual_min_detection_confidence", "visual-min-detection-confidence")' in source
    assert 'floatExtra("visual_min_tracking_confidence", 0.5f, "visual_min_tracking_confidence", "visual-min-tracking-confidence")' in source
    assert 'floatExtra("frequency", 18_500.0f)' in source
    assert 'floatExtra("amplitude", 0.12f)' in source
    assert 'floatExtra("fmcw_freq_low", 17_000.0f, "fmcw_freq_low", "fmcw-freq-low")' in source
    assert 'floatExtra("fmcw_freq_high", 23_000.0f, "fmcw_freq_high", "fmcw-freq-high")' in source
    assert 'floatExtra("fmcw_chirp_duration", 0.05f, "fmcw_chirp_duration", "fmcw-chirp-duration")' in source
    assert 'floatExtra("fmcw_lowpass_cutoff", 5_000.0f, "fmcw_lowpass_cutoff", "fmcw-lowpass-cutoff")' in source
    assert 'intExtra("fmcw_range_bin", 15, "fmcw_range_bin", "fmcw-range-bin")' in source
    assert 'floatExtra("fmcw_motion_amplitude_floor", 0.02f, "fmcw_motion_amplitude_floor", "fmcw-motion-amplitude-floor")' in source
    assert 'choiceExtra("fmcw_emission", "linear", new String[]{"linear", "linear_tukey", "cw_fmcw_hybrid", "triangle"}, "fmcw_emission", "fmcw-emission")' in source
    assert 'floatExtra("wave_threshold_k", 8.0f, "threshold_k", "threshold-k")' in source
    assert 'floatExtra("wave_min_energy", 0.015f, "min_energy", "min-energy")' in source
    assert 'floatExtra("blink_threshold_k", 2.5f, "blink_threshold_k", "blink-threshold-k")' in source
    assert 'floatExtra("blink_min_score", 0.006f, "blink_min_score", "blink-min-score")' in source
    assert 'floatExtra("blink_refractory_s", 1.05f, "blink_refractory", "blink-refractory")' in source
    assert 'floatExtra("blink_absolute_score_floor", 0.0f, "blink_absolute_score_floor", "blink-absolute-score-floor")' in source
    assert 'floatExtra("blink_phase_step_floor", 0.015f, "blink_phase_step_floor", "blink-phase-step-floor")' in source
    assert 'floatExtra("blink_startup_ignore_s", 0.0f, "blink_startup_ignore", "blink-startup-ignore")' in source
    assert 'floatExtra("blink_release_ratio", 0.4f, "blink_release_ratio", "blink-release-ratio")' in source
    assert 'booleanExtra("twinkle_peak_gate_enabled", true, true, "blink_disable_twinkle_peak_gate", "blink-disable-twinkle-peak-gate")' in source
    assert 'floatExtra("twinkle_peak_min_ratio", 1.0f, "blink_twinkle_peak_min_ratio", "blink-twinkle-peak-min-ratio")' in source
    assert 'floatExtra("twinkle_max_peak_score", 1.2f, "blink_twinkle_max_peak_score", "blink-twinkle-max-peak-score")' in source
    assert 'floatExtra("twinkle_max_motion_energy", 0.22f, "blink_twinkle_max_motion_energy", "blink-twinkle-max-motion-energy")' in source
    assert 'intExtra("twinkle_max_sign_changes", 2, "blink_twinkle_max_sign_changes", "blink-twinkle-max-sign-changes")' in source
    assert 'floatExtra("twinkle_large_motion_score", 1.5f, "blink_twinkle_large_motion_score", "blink-twinkle-large-motion-score")' in source
    assert 'floatExtra("twinkle_large_motion_energy", 0.18f, "blink_twinkle_large_motion_energy", "blink-twinkle-large-motion-energy")' in source
    assert 'floatExtra("twinkle_large_motion_suppress_s", 0.75f, "blink_twinkle_large_motion_suppress", "blink-twinkle-large-motion-suppress")' in source
    assert 'floatExtra("twinkle_fmcw_min_amplitude", 0.005f, "blink_twinkle_fmcw_min_amplitude", "blink-twinkle-fmcw-min-amplitude")' in source
    assert 'floatExtra("twinkle_fmcw_min_score", 0.09f, "blink_twinkle_fmcw_min_score", "blink-twinkle-fmcw-min-score")' in source
    assert 'floatExtra("twinkle_fmcw_phase_pair_weight", 0.5f, "blink_twinkle_fmcw_phase_pair_weight", "blink-twinkle-fmcw-phase-pair-weight")' in source
    assert 'floatExtra("twinkle_fmcw_max_amplitude_delta_ratio", 0.45f, "blink_twinkle_fmcw_max_amplitude_delta_ratio", "blink-twinkle-fmcw-max-amplitude-delta-ratio")' in source
    assert 'floatExtra("twinkle_fmcw_min_range_spread_ratio", 0.0f, "blink_twinkle_fmcw_min_range_spread_ratio", "blink-twinkle-fmcw-min-range-spread-ratio")' in source
    assert 'floatExtra("twinkle_fmcw_refractory_s", 1.3f, "blink_twinkle_fmcw_refractory", "blink-twinkle-fmcw-refractory")' in source
    assert 'booleanExtra("twinkle_fmcw_use_intra_chirp_phase_pair", false, "blink_twinkle_fmcw_use_intra_chirp_phase_pair", "blink-twinkle-fmcw-use-intra-chirp-phase-pair")' in source
    assert 'booleanExtra("twinkle_fmcw_use_orthogonality", false, "blink_twinkle_fmcw_use_orthogonality", "blink-twinkle-fmcw-use-orthogonality")' in source
    assert 'booleanExtra("no_camera", false, "no_camera", "no-camera")' in source
    assert 'booleanExtra("no_visual_labels", false, "no_visual_labels", "no-visual-labels")' in source
    assert 'stringExtra("twinkle_candidate_windows", "", "blink_candidate_windows", "blink-candidate-windows")' in source
    assert 'stringExtra("neural_model_path", "", "neural_model_path", "neural-model-path")' in source
    assert 'intExtra("twinkle_min_candidate_votes", 1, "blink_min_candidate_votes", "blink-min-candidate-votes")' in source
    assert 'intExtra("shape_smoothing_window", 5, "shape_smoothing_window", "shape-smoothing-window")' in source
    assert 'intExtra("shape_detection_window", 30, "shape_detection_window", "shape-detection-window")' in source
    assert 'floatExtra("shape_min_edge_len_s", 0.05f, "shape_min_edge_len_s", "shape-min-edge-len-s")' in source
    assert 'floatExtra("shape_max_edge_len_s", 0.5f, "shape_max_edge_len_s", "shape-max-edge-len-s")' in source
    assert 'floatExtra("shape_edge_sigma_k", 3.0f, "shape_edge_sigma_k", "shape-edge-sigma-k")' in source
    assert 'floatExtra("shape_refractory_s", 0.5f, "shape_refractory_s", "shape-refractory-s")' in source


def test_android_duration_extra_stops_recording_like_source_duration():
    source = JAVA_FILE.read_text(encoding="utf-8")
    loop_index = source.index('private void runAudioLoop()')
    read_index = source.index('private int readFullAudioRecordPcm16')
    loop_body = source[loop_index:read_index]

    assert "long recordingStartedAtMs = System.currentTimeMillis()" in loop_body
    assert "maxDurationS >= 0.0f" in loop_body
    assert 'audioLoopShutdownReason = "duration_elapsed"' in loop_body
    assert "running.set(false)" in loop_body


def test_android_twinkle_fmcw_defaults_match_source_config_until_overridden():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'booleanExtra("twinkle_fmcw_use_intra_chirp_phase_pair", false, "blink_twinkle_fmcw_use_intra_chirp_phase_pair", "blink-twinkle-fmcw-use-intra-chirp-phase-pair")' in source
    assert 'floatExtra("blink_min_score", 0.006f, "blink_min_score", "blink-min-score")' in source
    assert 'floatExtra("twinkle_fmcw_min_score", 0.09f, "blink_twinkle_fmcw_min_score", "blink-twinkle-fmcw-min-score")' in source
    assert 'floatExtra("twinkle_fmcw_refractory_s", 1.3f, "blink_twinkle_fmcw_refractory", "blink-twinkle-fmcw-refractory")' in source


def test_android_session_root_prefers_external_app_files_and_falls_back_to_internal_files():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'stringExtra("session_root", "", "session_root", "session-root")' in source
    assert "if (!requestedSessionRoot.isEmpty())" in source
    assert "return new File(requestedSessionRoot)" in source
    assert "getExternalFilesDir(null)" in source
    assert "new File(externalFilesDir, \"sessions\")" in source
    assert "getFilesDir()" in source
    assert "new File(getFilesDir(), \"sessions\")" in source
    assert 'new Kwarg("session_root", sessionRoot.getAbsolutePath())' in source


def test_start_stop_surface_current_session_directory_for_adb_pull_workflow():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private String currentSessionDir" in source
    assert 'currentSessionDir = engine.callAttr("start_session_dir").toString()' in source
    assert 'session.get("session_dir")' not in source
    assert 'setStatus("Recording", currentSessionDir)' in source
    assert 'setStatus("Stopped", currentSessionDir)' in source


def test_marker_buttons_are_enabled_only_while_a_recording_session_is_active():
    source = JAVA_FILE.read_text(encoding="utf-8")

    ready_index = source.index('setStatus("Ready"')
    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    close_index = source.index('private synchronized void closePythonSession')

    initialize_python_body = source[ready_index - 200 : ready_index + 200]
    start_body = source[start_index:stop_index]
    stop_body = source[stop_index:close_index]

    assert "setMarkerButtonsEnabled(false)" in initialize_python_body
    assert "setMarkerButtonsEnabled(true)" in start_body
    assert "setMarkerButtonsEnabled(false)" in stop_body
    assert "setMarkerButtonsEnabled(false)" in start_body.split('setStatus("Session not started"')[0]


def test_start_detection_failure_closes_partially_opened_python_session():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    start_body = source[start_index:stop_index]
    catch_body = start_body[start_body.index("} catch (Exception ex) {") :]

    assert 'closePythonSession("session_start_error:" + ex.getMessage())' in catch_body
    assert "running.set(false)" in catch_body
    assert "toggleButton.setText(\"Start\")" in catch_body
    assert "setMarkerButtonsEnabled(false)" in catch_body
    assert "keepScreenOn(false)" in catch_body
    assert 'setStatus("Session not started", ex.getMessage())' in catch_body


def test_start_detection_resets_android_camera_runtime_state_for_each_new_session():
    source = JAVA_FILE.read_text(encoding="utf-8")
    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    assert 'private void resetAndroidCameraSessionState' in source
    reset_index = source.index('private void resetAndroidCameraSessionState')
    close_index = source.index('private synchronized void closePythonSession')
    start_body = source[start_index:stop_index]
    reset_body = source[reset_index:close_index]

    assert "resetAndroidCameraSessionState();" in start_body
    assert start_body.index("resetAndroidCameraSessionState();") < start_body.index("if (cameraRequestedByIntent) {")
    assert "activeCameraOutputFile = null;" in reset_body
    assert "pendingCameraVideoSaved = null;" in reset_body
    assert "pendingCameraRuntimeError = null;" in reset_body
    assert "androidFrameAnalysisBound = false;" in reset_body
    assert "selectedCameraId = \"\";" in reset_body


def test_camera_finalize_is_ignored_when_it_no_longer_belongs_to_current_session():
    source = JAVA_FILE.read_text(encoding="utf-8")
    reset_index = source.index("private void resetAndroidCameraSessionState")
    close_index = source.index("private synchronized void closePythonSession")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    finalize_index = source.index("private void handleVideoRecordEvent")
    stop_index = source.index("private void stopCameraRecording")

    reset_body = source[reset_index:close_index]
    start_body = source[start_index:analyze_index]
    finalize_body = source[finalize_index:stop_index]

    assert "private String activeCameraSessionDir = \"\";" in source
    assert "activeCameraSessionDir = \"\";" in reset_body
    assert "String cameraSessionDir = currentSessionDir;" in start_body
    assert "activeCameraSessionDir = cameraSessionDir;" in start_body
    assert "if (!isCurrentCameraRecordingSession()) {" in finalize_body
    assert finalize_body.index("if (!isCurrentCameraRecordingSession()) {") < finalize_body.index(
        "pendingCameraVideoSaved"
    )
    assert "private boolean isCurrentCameraRecordingSession()" in source
    assert "activeCameraSessionDir.equals(currentSessionDir)" in source


def test_android_marker_buttons_write_source_compatible_labels():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'buildMarkerButton("Blink", () -> writeManualMarker("blink", "b"))' in source
    assert 'buildMarkerButton("Motion", () -> writeManualMarker("large_motion", "w"))' in source
    assert 'buildMarkerButton("Marker", () -> writeManualMarker("manual", "m"))' in source
    assert '"manual_blink"' not in source
    assert '"manual_large_motion"' not in source
    assert '"manual_marker"' not in source


def test_screen_stays_awake_only_while_recording():
    source = JAVA_FILE.read_text(encoding="utf-8")

    start_index = source.index('private void startDetection()')
    stop_index = source.index('private void stopDetection()')
    loop_index = source.index('private void runAudioLoop()')
    buffer_index = source.index('private int resolveAudioBufferSize')

    start_body = source[start_index:stop_index]
    stop_body = source[stop_index:loop_index]
    loop_body = source[loop_index:buffer_index]

    assert "import android.view.WindowManager;" in source
    assert "WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON" in source
    assert "private void keepScreenOn(boolean enabled)" in source
    assert "keepScreenOn(true)" in start_body
    assert "keepScreenOn(false)" in stop_body
    assert "keepScreenOn(false)" in loop_body


def test_fmcw_chunk_size_defaults_to_one_chirp_like_source_cli():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "private int resolveChunkSize(String signalMode, int sampleRate, float fmcwChirpDuration, int uaoPulseIntervalSamples)" in source
    resolver = source[source.index("private int resolveChunkSize"):source.index("private File resolveSessionRoot")]
    assert 'intExtra("chunk_size", DEFAULT_CHUNK_SIZE, "chunk_size", "chunk-size")' in resolver
    assert '"fmcw".equals(signalMode)' in resolver
    assert "Math.round(sampleRate * fmcwChirpDuration)" in resolver
    assert resolver.index('"fmcw".equals(signalMode)') < resolver.index('intExtra("chunk_size"')
    assert "chunkSize = resolveChunkSize(signalMode, sampleRate, fmcwChirpDuration, uaoPulseIntervalSamples)" in source


def test_android_accepts_uao_pulse_signal_mode_and_defaults_to_paper_interval():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert 'choiceExtra("signal_mode", "uao_pulse", new String[]{"tone", "fmcw", "uao_pulse"}' in source
    assert 'int uaoPulseIntervalSamples = intExtra("uao_pulse_interval_samples", 2000' in source
    assert 'new Kwarg("uao_pulse_interval_samples", uaoPulseIntervalSamples)' in source
    resolver = source[source.index("private int resolveChunkSize"):source.index("private File resolveSessionRoot")]
    assert '"uao_pulse".equals(signalMode)' in resolver
    assert "return uaoPulseIntervalSamples;" in resolver


def test_activity_reinitializes_from_new_intent_for_adb_smoke_restarts():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import android.content.Intent;" in source
    assert "protected void onNewIntent(Intent intent)" in source
    on_new_intent = source[source.index("protected void onNewIntent"):source.index("private void buildUi()")]
    assert "super.onNewIntent(intent)" in on_new_intent
    assert "setIntent(intent)" in on_new_intent
    assert 'stopDetection("android_new_intent")' in on_new_intent
    assert "initializePython()" in on_new_intent


def test_main_activity_has_runtime_logs_for_real_device_smoke_diagnosis():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert "import android.util.Log;" in source
    assert 'private static final String TAG = "TwinkleAndroid";' in source
    expected_logs = [
        "onCreate",
        "initializePython start",
        "initializePython ready",
        "startDetection",
        "session started",
        "runAudioLoop start",
        "AudioRecord initialized",
        "AudioTrack initialized",
        "first audio chunk processed",
        "duration elapsed",
        "closePythonSession",
    ]
    for message in expected_logs:
        assert f'Log.i(TAG, "{message}' in source or f'Log.d(TAG, "{message}' in source


def test_permission_denial_resets_android_controls_and_session_state():
    source = JAVA_FILE.read_text(encoding="utf-8")
    permissions_index = source.index("public void onRequestPermissionsResult")
    destroy_index = source.index("protected void onDestroy()")
    permissions_body = source[permissions_index:destroy_index]
    denied_body = permissions_body[permissions_body.index("} else {") :]

    assert 'setStatus("Permission denied", "Grant microphone and camera permissions to run the requested session.");' in denied_body
    assert "running.set(false);" in denied_body
    assert "toggleButton.setEnabled(false);" in denied_body
    assert "toggleButton.setText(\"Start\");" in denied_body
    assert "setMarkerButtonsEnabled(false);" in denied_body
    assert "keepScreenOn(false);" in denied_body


def test_android_stage_diagnostics_extra_is_passed_to_python_bridge():
    source = JAVA_FILE.read_text(encoding="utf-8")

    assert (
        'boolean androidStageDiagnostics = booleanExtra("android_stage_diagnostics", '
        'false, "android_stage_diagnostics", "android-stage-diagnostics")'
    ) in source
    assert 'new Kwarg("android_stage_diagnostics", androidStageDiagnostics)' in source


def test_camera_finalize_error_records_failed_android_camera_metadata():
    source = JAVA_FILE.read_text(encoding="utf-8")
    finalize_index = source.index("private void handleVideoRecordEvent")
    stop_index = source.index("private void stopCameraRecording")
    metadata_index = source.index("private void writeAndroidCameraMetadata")
    read_audio_index = source.index("private int readFullAudioRecordPcm16")
    finalize_body = source[finalize_index:stop_index]
    metadata_body = source[metadata_index:read_audio_index]

    assert 'writeAndroidCameraMetadata(false, "camera_finalize_error:" + finalized.getError())' in finalize_body
    assert "writeAndroidCameraMetadata(true, null)" in finalize_body
    assert 'metadata.put("video_saved", videoSaved)' in metadata_body
    assert 'androidCamera.put("video_saved", videoSaved)' in metadata_body
    assert 'metadata.put("video_saved", true)' not in metadata_body
    assert 'androidCamera.put("video_saved", true)' not in metadata_body


def test_camera_stop_error_records_failed_android_camera_metadata():
    source = JAVA_FILE.read_text(encoding="utf-8")
    stop_index = source.index("private void stopCameraRecording")
    quality_index = source.index("private Quality androidCameraQuality")
    stop_body = source[stop_index:quality_index]

    assert "activeCameraRecording.stop()" in stop_body
    assert 'writeAndroidCameraMetadata(false, "camera_stop_error:" + ex.getMessage())' in stop_body
    assert 'Log.i(TAG, "camera recording stop failed: " + ex.getMessage())' in stop_body


def test_camera_stop_error_detaches_active_recording_without_losing_pending_output_path():
    source = JAVA_FILE.read_text(encoding="utf-8")
    stop_index = source.index("private void stopCameraRecording")
    quality_index = source.index("private Quality androidCameraQuality")
    stop_body = source[stop_index:quality_index]
    catch_body = stop_body[stop_body.index("} catch (Exception ex) {") :]

    assert 'pendingCameraRuntimeError = "camera_stop_error:" + ex.getMessage();' in catch_body
    assert "activeCameraRecording = null;" in catch_body
    assert "activeCameraSessionDir = \"\";" in catch_body
    assert "activeCameraOutputFile = null;" not in catch_body
    assert catch_body.index('pendingCameraRuntimeError = "camera_stop_error:" + ex.getMessage();') < catch_body.index(
        "activeCameraSessionDir = \"\";"
    )


def test_camera_stop_recording_is_idempotent_until_camerax_finalize_arrives():
    source = JAVA_FILE.read_text(encoding="utf-8")
    reset_index = source.index("private void resetAndroidCameraSessionState")
    close_index = source.index("private synchronized void closePythonSession")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    finalize_index = source.index("private void handleVideoRecordEvent")
    stop_index = source.index("private void stopCameraRecording")
    quality_index = source.index("private Quality androidCameraQuality")

    reset_body = source[reset_index:close_index]
    start_body = source[start_index:analyze_index]
    finalize_body = source[finalize_index:stop_index]
    stop_body = source[stop_index:quality_index]

    assert "private boolean activeCameraStopRequested = false;" in source
    assert "activeCameraStopRequested = false;" in reset_body
    assert "activeCameraStopRequested = false;" in start_body
    assert "activeCameraStopRequested = false;" in finalize_body
    assert "if (activeCameraRecording == null || activeCameraStopRequested) {" in stop_body
    assert "activeCameraStopRequested = true;" in stop_body
    assert stop_body.index("activeCameraStopRequested = true;") < stop_body.index("activeCameraRecording.stop();")


def test_camera_start_error_is_preserved_until_python_metadata_exists():
    source = JAVA_FILE.read_text(encoding="utf-8")
    close_index = source.index("private synchronized void closePythonSession")
    marker_index = source.index("private void writeManualMarker")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    close_body = source[close_index:marker_index]
    start_body = source[start_index:analyze_index]

    assert "private String pendingCameraRuntimeError;" in source
    assert "activeCameraOutputFile = outputFile;" in start_body
    assert 'pendingCameraRuntimeError = "camera_start_error:" + ex.getMessage();' in start_body
    assert "writeAndroidCameraMetadata(false, pendingCameraRuntimeError)" in start_body
    assert "engine.callAttr(\"stop_session\", reason)" in close_body
    assert "if (pendingCameraRuntimeError != null) {" in close_body
    assert "writeAndroidCameraMetadata(false, pendingCameraRuntimeError)" in close_body


def test_camera_finalize_result_is_preserved_until_python_metadata_exists():
    source = JAVA_FILE.read_text(encoding="utf-8")
    close_index = source.index("private synchronized void closePythonSession")
    marker_index = source.index("private void writeManualMarker")
    finalize_index = source.index("private void handleVideoRecordEvent")
    stop_index = source.index("private void stopCameraRecording")
    start_index = source.index("private void startCameraRecording")
    analyze_index = source.index("private void analyzeCameraFrame")
    close_body = source[close_index:marker_index]
    finalize_body = source[finalize_index:stop_index]
    start_body = source[start_index:analyze_index]

    assert "private Boolean pendingCameraVideoSaved;" in source
    assert "pendingCameraVideoSaved = null;" in start_body
    assert "pendingCameraVideoSaved = false;" in finalize_body
    assert 'pendingCameraRuntimeError = "camera_finalize_error:" + finalized.getError();' in finalize_body
    assert "pendingCameraVideoSaved = true;" in finalize_body
    assert "pendingCameraRuntimeError = null;" in finalize_body
    assert "if (pendingCameraVideoSaved != null) {" in close_body
    assert "writeAndroidCameraMetadata(pendingCameraVideoSaved, pendingCameraRuntimeError)" in close_body
