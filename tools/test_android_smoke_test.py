from __future__ import annotations

from pathlib import Path
import sys
import wave

import android_smoke_test


def test_smoke_test_builds_source_cli_style_intent_extras(tmp_path):
    apk = tmp_path / "app-debug.apk"
    apk.write_bytes(b"apk")
    session_root = tmp_path / "sessions"
    adb = tmp_path / "Sdk" / "platform-tools" / "adb.exe"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        mode="blink",
        signal_mode="fmcw",
        duration_s=1.5,
        session_root=session_root,
        extra=["blink-method=twinkle", "fmcw-emission=triangle"],
        adb=str(adb),
    )

    assert commands[0] == [str(adb), "shell", "am", "force-stop", "com.twinkle.android"]
    assert commands[1] == [str(adb), "install", "-r", str(apk)]
    assert [
        str(adb),
        "shell",
        "pm",
        "clear-permission-flags",
        "com.twinkle.android",
        "android.permission.CAMERA",
        "user-set",
        "user-fixed",
    ] in commands
    assert [str(adb), "shell", "pm", "grant", "com.twinkle.android", "android.permission.RECORD_AUDIO"] in commands
    assert [str(adb), "shell", "pm", "grant", "com.twinkle.android", "android.permission.CAMERA"] in commands
    assert [str(adb), "shell", "appops", "set", "com.twinkle.android", "RECORD_AUDIO", "allow"] in commands
    assert [str(adb), "shell", "appops", "set", "com.twinkle.android", "CAMERA", "allow"] in commands
    assert commands[-2] == [str(adb), "shell", "am", "force-stop", "com.twinkle.android"]
    start = commands[-1]
    assert start[:9] == [
        str(adb),
        "shell",
        "am",
        "start",
        "-S",
        "-f",
        "0x10008000",
        "-n",
        "com.twinkle.android/.MainActivity",
    ]
    assert _contains_extra(start, "--es", "mode", "blink")
    assert _contains_extra(start, "--es", "signal-mode", "fmcw")
    assert _contains_extra(start, "--ef", "duration", "1.5")
    assert _contains_extra(start, "--es", "session-root", str(session_root))
    assert _contains_extra(start, "--ez", "auto-start", "true")
    assert _contains_extra(start, "--es", "blink-method", "twinkle")
    assert _contains_extra(start, "--es", "fmcw-emission", "triangle")


def test_smoke_test_defaults_to_uao_pulse_signal_mode(tmp_path):
    apk = tmp_path / "app-debug.apk"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        adb="adb",
    )

    assert _contains_extra(commands[-1], "--es", "signal-mode", "uao_pulse")


def test_smoke_test_can_enable_android_stage_diagnostics(tmp_path):
    apk = tmp_path / "app-debug.apk"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        android_stage_diagnostics=True,
        adb="adb",
    )

    assert _contains_extra(commands[-1], "--ez", "android-stage-diagnostics", "true")


def test_smoke_test_builds_typed_integer_intent_extras(tmp_path):
    apk = tmp_path / "app-debug.apk"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        int_extra=["input-device=99999", "output-device=99998"],
        adb="adb",
    )

    start = commands[-1]
    assert _contains_extra(start, "--ei", "input-device", "99999")
    assert _contains_extra(start, "--ei", "output-device", "99998")


def test_smoke_test_builds_typed_float_intent_extras(tmp_path):
    apk = tmp_path / "app-debug.apk"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        float_extra=["camera-fps=24", "visual-ear-threshold=0.19"],
        adb="adb",
    )

    start = commands[-1]
    assert _contains_extra(start, "--ef", "camera-fps", "24")
    assert _contains_extra(start, "--ef", "visual-ear-threshold", "0.19")


def test_smoke_test_builds_typed_boolean_intent_extras(tmp_path):
    apk = tmp_path / "app-debug.apk"

    commands = android_smoke_test.build_smoke_commands(
        apk=apk,
        bool_extra=["android-camera-runtime-enabled=true", "no-camera=false"],
        adb="adb",
    )

    start = commands[-1]
    assert _contains_extra(start, "--ez", "android-camera-runtime-enabled", "true")
    assert _contains_extra(start, "--ez", "no-camera", "false")


def test_smoke_test_rejects_malformed_extra():
    try:
        android_smoke_test.parse_extra("missing_equals")
    except ValueError as exc:
        assert "KEY=VALUE" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_smoke_test_builds_latest_session_and_pull_commands(tmp_path):
    local_output = tmp_path / "pulled"
    device_session_root = "/sdcard/Android/data/com.twinkle.android/files/sessions"
    adb = tmp_path / "Sdk" / "platform-tools" / "adb.exe"

    latest = android_smoke_test.build_latest_session_command(device_session_root, adb=str(adb))
    pull = android_smoke_test.build_pull_command(
        f"{device_session_root}/hp_wave_20260622_010203",
        local_output,
        adb=str(adb),
    )

    assert latest == [
        str(adb),
        "shell",
        f"ls -td {device_session_root}/hp_* 2>/dev/null | head -n 1",
    ]
    assert pull == [
        str(adb),
        "pull",
        f"{device_session_root}/hp_wave_20260622_010203",
        str(local_output),
    ]


def test_resolve_adb_uses_local_properties_sdk_dir(tmp_path):
    sdk = tmp_path / "Android" / "Sdk"
    adb = sdk / "platform-tools" / "adb.exe"
    adb.parent.mkdir(parents=True)
    adb.write_bytes(b"adb")
    local_properties = tmp_path / "local.properties"
    escaped_sdk = str(sdk).replace("\\", "\\\\").replace(":", "\\:")
    local_properties.write_text(f"sdk.dir={escaped_sdk}\n", encoding="utf-8")

    assert android_smoke_test.resolve_adb(project_root=tmp_path) == str(adb)


def test_smoke_test_builds_source_benchmark_replay_commands(tmp_path):
    source_root = tmp_path / "twinkle"
    session_dir = tmp_path / "android-smoke-sessions" / "hp_wave_20260622_010203"

    commands = android_smoke_test.build_replay_commands(
        source_root=source_root,
        session_dir=session_dir,
        sources=["features", "audio", "events"],
        truth="manual",
    )

    assert commands == [
        [
            sys.executable,
            str(source_root / "benchmark_hp_blink.py"),
            "--session",
            str(session_dir),
            "--source",
            "features",
            "--truth",
            "manual",
        ],
        [
            sys.executable,
            str(source_root / "benchmark_hp_blink.py"),
            "--session",
            str(session_dir),
            "--source",
            "audio",
            "--truth",
            "manual",
        ],
        [
            sys.executable,
            str(source_root / "benchmark_hp_blink.py"),
            "--session",
            str(session_dir),
            "--source",
            "events",
            "--truth",
            "manual",
        ],
    ]


def test_smoke_test_prepares_pull_output_directory(tmp_path):
    pull_output = tmp_path / "android-smoke-sessions"
    device_session = "/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_20260622_010203"

    local_session = android_smoke_test.prepare_pull_output(pull_output, device_session)

    assert pull_output.is_dir()
    assert local_session == pull_output / "hp_wave_20260622_010203"


def test_smoke_test_rejects_stale_latest_session_after_run():
    try:
        android_smoke_test.validate_new_latest_session(
            before="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
            after="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "did not create a new session" in message


def test_smoke_test_accepts_new_latest_session_after_run():
    android_smoke_test.validate_new_latest_session(
        before="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
        after="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_new",
    )


def test_validate_list_cameras_run_accepts_camera_probe_without_new_session():
    android_smoke_test.validate_list_cameras_run(
        logcat="I TwinkleAndroid: camera probe [0] ok\nI TwinkleAndroid: [1] ok\n",
        before="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
        after="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
    )


def test_validate_list_cameras_run_rejects_missing_camera_probe():
    try:
        android_smoke_test.validate_list_cameras_run(
            logcat="I TwinkleAndroid: initializePython ready\n",
            before="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
            after="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "camera probe" in message


def test_validate_list_cameras_run_rejects_started_detection_or_new_session():
    try:
        android_smoke_test.validate_list_cameras_run(
            logcat="I TwinkleAndroid: camera probe [0] ok\nI TwinkleAndroid: startDetection\n",
            before="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_old",
            after="/sdcard/Android/data/com.twinkle.android/files/sessions/hp_wave_new",
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "startDetection" in message
    assert "created a session" in message


def test_validate_pulled_session_rejects_missing_or_empty_runtime_outputs(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    (session / "audio.wav").write_bytes(b"")
    (session / "features.csv").write_text("time_s\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text("time_s\n", encoding="utf-8")

    try:
        android_smoke_test.validate_pulled_session(session)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "metadata.json" in message
    assert "audio.wav is empty" in message


def test_validate_pulled_session_rejects_zero_audio_frames_and_header_only_features(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
    (session / "features.csv").write_text("time_s,sample_index\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text("time_s\n", encoding="utf-8")
    (session / "metadata.json").write_text('{"shutdown_reason": "duration_elapsed"}', encoding="utf-8")

    try:
        android_smoke_test.validate_pulled_session(session)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "audio.wav has no frames" in message
    assert "features.csv has no data rows" in message


def test_validate_pulled_session_rejects_all_zero_audio_frames(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 64)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        '{"shutdown_reason": "duration_elapsed", '
        '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
        '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}}',
        encoding="utf-8",
    )

    try:
        android_smoke_test.validate_pulled_session(session)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "audio.wav contains only zero samples" in message


def test_validate_pulled_session_accepts_source_compatible_runtime_outputs(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x01\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        '{"shutdown_reason": "duration_elapsed", '
        '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
        '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}}',
        encoding="utf-8",
    )

    android_smoke_test.validate_pulled_session(session)


def test_validate_pulled_session_rejects_missing_android_audio_runtime_metadata(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x01\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text('{"shutdown_reason": "duration_elapsed"}', encoding="utf-8")

    try:
        android_smoke_test.validate_pulled_session(session)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "android_audio_runtime is missing" in message


def test_validate_pulled_session_rejects_missing_android_camera_recording_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x01\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text('{"shutdown_reason": "duration_elapsed"}', encoding="utf-8")

    try:
        android_smoke_test.validate_pulled_session(session, require_android_camera=True)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "missing camera.mp4" in message


def test_validate_pulled_session_accepts_android_camera_recording_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x01\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
            '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}, '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": false, "landmark_provider": "none", '
            '"visual_labels_source": "not_connected", '
            '"visual_labels_recorded": 0, "face_mesh_frames_analyzed": 0, '
            '"video_saved": true}, '
            '"visual_labeling_enabled": false, "visual_labeling_error": "not implemented on Android", '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", "labels_recorded": 0}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    android_smoke_test.validate_pulled_session(session, require_android_camera=True)


def test_validate_pulled_session_rejects_inconsistent_android_visual_runtime_counts_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n0\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,0,0,0,0,0,0,0,0\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
            '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}, '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 2, "face_mesh_frames_analyzed": 2}, '
            '"visual_labeling_enabled": true, "visual_labeling_error": null, '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", "labels_recorded": 2}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            require_android_visual=True,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "visual_labels.csv row count expected 2, got 1" in message


def test_validate_pulled_session_rejects_android_visual_runtime_not_enabled_when_required(tmp_path):
    session = tmp_path / "hp_blink_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n0\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,0,0,0,0,0,0,0,0\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
            '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}, '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 1, "face_mesh_frames_analyzed": 1, '
            '"video_saved": true}, '
            '"visual_labeling_enabled": true, "visual_labeling_error": null, '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", '
            '"runtime_enabled": false, "labels_recorded": 1}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            require_android_visual=True,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "android_visual_runtime.runtime_enabled is not true" in message


def test_validate_pulled_session_rejects_visual_labeling_disabled_when_visual_required(tmp_path):
    session = tmp_path / "hp_blink_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n0\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,0,0,0,0,0,0,0,0\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 1, "face_mesh_frames_analyzed": 1, '
            '"video_saved": true}, '
            '"visual_labeling_enabled": false, "visual_labeling_error": null, '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", '
            '"runtime_enabled": true, "labels_recorded": 1}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            require_android_visual=True,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "visual_labeling_enabled is not true" in message


def test_validate_pulled_session_rejects_visual_blink_count_mismatch_when_visual_required(tmp_path):
    session = tmp_path / "hp_blink_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n0\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,1,0.3,0.3,0.3,0,0,1,1\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 1, "face_mesh_frames_analyzed": 1}, '
            '"visual_labeling_enabled": true, "visual_labeling_error": null, '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", '
            '"runtime_enabled": true, "labels_recorded": 1}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            require_android_visual=True,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "visual_blink_count expected 1, got 0" in message


def test_validate_pulled_session_rejects_missing_visual_blink_event_when_visual_required(tmp_path):
    session = tmp_path / "hp_blink_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text(
        "event_id,time_s,label,method,score,motion_energy,threshold\n",
        encoding="utf-8",
    )
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,1,0.3,0.3,0.3,0,0,1,1\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 1, "face_mesh_frames_analyzed": 1, '
            '"video_saved": true}, '
            '"visual_labeling_enabled": true, "visual_labeling_error": null, '
            '"visual_blink_count": 1, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", '
            '"runtime_enabled": true, "labels_recorded": 1}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            require_android_visual=True,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "events.csv visual_blink row count expected 1, got 0" in message


def test_validate_pulled_session_accepts_android_visual_runtime_when_required(tmp_path):
    session = tmp_path / "hp_blink_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x01\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    (session / "events.csv").write_text("event_id\n0\n", encoding="utf-8")
    (session / "manual_markers.csv").write_text("time_s\n", encoding="utf-8")
    (session / "visual_labels.csv").write_text(
        "time_s,face_present,left_ear,right_ear,mean_ear,is_closed,closed_frames,is_blink_event,blink_count\n"
        "0.000000,0,0,0,0,0,0,0,0\n",
        encoding="utf-8",
    )
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"android_audio_runtime": {"input_backend": "AudioRecord", "output_backend": "AudioTrack", '
            '"input_source": "UNPROCESSED", "sample_rate": 48000, "chunk_size": 1024}, '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"frame_analysis_enabled": true, "landmark_provider": "MLKitFaceMesh", '
            '"visual_labels_source": "record_android_visual_landmarks", '
            '"visual_labels_recorded": 1, "face_mesh_frames_analyzed": 1, '
            '"video_saved": true}, '
            '"visual_labeling_enabled": true, "visual_labeling_error": null, '
            '"visual_blink_count": 0, '
            '"android_visual_runtime": {"backend": "android_ear_bridge", '
            '"runtime_enabled": true, "labels_recorded": 1}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    android_smoke_test.validate_pulled_session(
        session,
        require_android_camera=True,
        require_android_visual=True,
    )


def test_validate_pulled_session_rejects_missing_android_camera_metadata_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text('{"shutdown_reason": "duration_elapsed"}', encoding="utf-8")
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(session, require_android_camera=True)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "camera_enabled is not true" in message
    assert "video_saved is not true" in message
    assert "android_camera_runtime is missing" in message


def test_validate_pulled_session_rejects_android_camera_video_saved_mismatch(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"video_saved": false}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(session, require_android_camera=True)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "android_camera_runtime.video_saved expected True, got False" in message


def test_validate_pulled_session_rejects_wrong_android_camera_index_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0"}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            expected_android_camera_index=1,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "android_camera_runtime.requested_index expected 1, got 0" in message


def test_validate_pulled_session_rejects_wrong_android_camera_fps_when_required(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        (
            '{"shutdown_reason": "duration_elapsed", '
            '"camera_enabled": true, "video_saved": true, '
            '"android_camera_runtime": {"enabled": true, "backend": "CameraX", '
            '"requested_index": 0, "selected_camera_id": "0", '
            '"requested_fps": 30, "target_frame_rate": "[30, 30]"}}'
        ),
        encoding="utf-8",
    )
    (session / "camera.mp4").write_bytes(b"video")

    try:
        android_smoke_test.validate_pulled_session(
            session,
            require_android_camera=True,
            expected_android_camera_fps=24.0,
        )
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "android_camera_runtime.requested_fps expected 24.0, got 30" in message


def test_permission_dialog_parser_selects_miui_while_in_use_allow():
    xml = """
    <hierarchy>
      <node text="拒绝" bounds="[98,2241][321,2379]" clickable="true" />
      <node text="本次使用允许" bounds="[341,2241][681,2379]" clickable="true" />
      <node text="仅在使用中允许" bounds="[701,2241][981,2379]" clickable="true" />
    </hierarchy>
    """

    assert android_smoke_test.permission_allow_tap_target(xml) == (841, 2310)


def test_permission_dialog_parser_selects_english_allow():
    xml = """
    <hierarchy>
      <node text="Deny" bounds="[80,1800][260,1900]" clickable="true" />
      <node text="While using the app" bounds="[300,1800][900,1900]" clickable="true" />
    </hierarchy>
    """

    assert android_smoke_test.permission_allow_tap_target(xml) == (600, 1850)


def test_permission_dialog_parser_decodes_utf8_bytes():
    xml = (
        '<hierarchy>'
        '<node text="仅在使用中允许" bounds="[701,2241][981,2379]" clickable="true" />'
        '</hierarchy>'
    ).encode("utf-8")

    assert android_smoke_test.permission_allow_tap_target(xml) == (841, 2310)


def test_grant_runtime_permission_dialog_clicks_allow_button(monkeypatch):
    calls = []
    kwargs_by_call = []
    xml = (
        '<hierarchy>'
        '<node text="仅在使用中允许" bounds="[701,2241][981,2379]" clickable="true" />'
        '</hierarchy>'
    ).encode("utf-8")

    def fake_run(command, check, capture_output=False, text=False):
        calls.append(command)
        kwargs_by_call.append({"capture_output": capture_output, "text": text})
        if command[-2:] == ["cat", "/sdcard/window.xml"]:
            class Completed:
                stdout = xml

            return Completed()
        class Completed:
            stdout = ""

        return Completed()

    monkeypatch.setattr(android_smoke_test.subprocess, "run", fake_run)
    monkeypatch.setattr(android_smoke_test.time, "sleep", lambda seconds: None)

    assert android_smoke_test.grant_runtime_permission_dialog(adb="adb", timeout_s=0.1) is True
    assert ["adb", "shell", "uiautomator", "dump", "/sdcard/window.xml"] in calls
    assert ["adb", "shell", "input", "tap", "841", "2310"] in calls
    cat_index = calls.index(["adb", "shell", "cat", "/sdcard/window.xml"])
    assert kwargs_by_call[cat_index]["capture_output"] is True
    assert kwargs_by_call[cat_index]["text"] is False


def test_validate_pulled_session_rejects_audio_loop_errors(tmp_path):
    session = tmp_path / "hp_wave_20260622_010203"
    session.mkdir()
    with wave.open(str(session / "audio.wav"), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"\x00\x00" * 16)
    (session / "features.csv").write_text("time_s,sample_index\n0.0,0\n", encoding="utf-8")
    for name in ("events.csv", "manual_markers.csv", "visual_labels.csv"):
        (session / name).write_bytes(b"non-empty\n")
    (session / "metadata.json").write_text(
        '{"shutdown_reason": "audio_loop_error: bad bridge read"}',
        encoding="utf-8",
    )

    try:
        android_smoke_test.validate_pulled_session(session)
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "shutdown_reason is audio_loop_error" in message


def test_replay_commands_run_with_source_package_alias(tmp_path, monkeypatch):
    source_root = tmp_path / "twinkle"
    source_root.mkdir()
    session_dir = tmp_path / "android-smoke-sessions" / "hp_wave_20260622_010203"
    calls = []

    def fake_run(command, check, env):
        calls.append((command, check, env))

    monkeypatch.setattr(android_smoke_test.subprocess, "run", fake_run)

    android_smoke_test.run_replay_commands(source_root, session_dir, sources=["features"], truth="manual")

    assert len(calls) == 1
    command, check, env = calls[0]
    assert check is True
    assert command == [
        sys.executable,
        str(source_root / "benchmark_hp_blink.py"),
        "--session",
        str(session_dir),
        "--source",
        "features",
        "--truth",
        "manual",
    ]
    package_parent = Path(env["PYTHONPATH"].split(android_smoke_test.os.pathsep)[0])
    package_init = package_parent / "hp_acoustic_wave" / "__init__.py"
    assert package_init.exists()
    assert repr(str(source_root.resolve())) in package_init.read_text(encoding="utf-8")


def test_replay_commands_use_current_python_interpreter(tmp_path):
    source_root = tmp_path / "twinkle"
    session_dir = tmp_path / "android-smoke-sessions" / "hp_wave_20260622_010203"

    commands = android_smoke_test.build_replay_commands(
        source_root=source_root,
        session_dir=session_dir,
        sources=["features"],
        truth="manual",
    )

    assert commands[0][0] == sys.executable


def _contains_extra(command, flag, key, value):
    for index in range(len(command) - 2):
        if command[index:index + 3] == [flag, key, value]:
            return True
    return False
