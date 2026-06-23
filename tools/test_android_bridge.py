from __future__ import annotations

import csv
import importlib.util
import json
import sys
import wave
from pathlib import Path

import numpy as np
import pytest


PYTHON_ROOT = Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"
SOURCE_ROOT = Path(r"C:\CodeDevelopment\twinkle")
sys.path.insert(0, str(PYTHON_ROOT))

from android_bridge import create_engine
from hp_acoustic_wave.blink_detector import BlinkDetectionConfig

_BENCHMARK_SPEC = importlib.util.spec_from_file_location("twinkle_source_benchmark", SOURCE_ROOT / "benchmark.py")
assert _BENCHMARK_SPEC is not None and _BENCHMARK_SPEC.loader is not None
_BENCHMARK_MODULE = importlib.util.module_from_spec(_BENCHMARK_SPEC)
_BENCHMARK_SPEC.loader.exec_module(_BENCHMARK_MODULE)
benchmark_session = _BENCHMARK_MODULE.benchmark_session

_VERIFY_SPEC = importlib.util.spec_from_file_location(
    "twinkle_android_verify_core_sync", Path(__file__).resolve().parent / "verify_core_sync.py"
)
assert _VERIFY_SPEC is not None and _VERIFY_SPEC.loader is not None
_VERIFY_MODULE = importlib.util.module_from_spec(_VERIFY_SPEC)
_VERIFY_SPEC.loader.exec_module(_VERIFY_MODULE)


def test_engine_processes_one_fmcw_chunk():
    engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)

    result = engine.process_rx_chunk(tx, tx)

    assert result["feature"]["signal_mode"] == "fmcw"
    assert result["feature"]["sample_index"] == 0
    assert result["feature"]["range_bin"] == 15
    assert "is_event" in result["blink"]
    assert "is_event" in result["wave"]


def test_engine_processes_one_tone_chunk():
    engine = create_engine(signal_mode="tone", chunk_size=1024)
    tx = np.asarray(engine.next_tx_chunk(1024), dtype=np.float32)

    result = engine.process_rx_chunk(tx, tx)

    assert result["feature"]["signal_mode"] == "tone"
    assert result["feature"]["sample_index"] == 0
    assert result["feature"]["range_bin"] is None
    assert "score" in result["blink"]


def test_engine_defaults_match_source_cli_defaults():
    engine = create_engine()

    assert engine.mode == "wave"
    assert engine.audio.signal_mode == "tone"
    assert engine.audio.chunk_size == 1024
    assert engine.audio.output_amplitude == 0.12


def test_bridge_accepts_source_visual_label_disable_flag_in_metadata(tmp_path):
    engine = create_engine(session_root=str(tmp_path), no_visual_labels=True)
    session_dir = Path(engine.session_dir)
    engine.close("visual_flag_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["visual_blink"]["enabled"] is False
    assert metadata["android_unsupported_source_options"]["no_visual_labels"] is True


def test_bridge_default_visual_label_config_matches_source_cli_metadata(tmp_path):
    engine = create_engine(session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)
    engine.close("visual_flag_default_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["visual_blink"]["enabled"] is True
    assert metadata["visual_labeling_enabled"] is False


def test_bridge_accepts_source_no_camera_flag_in_metadata(tmp_path):
    engine = create_engine(session_root=str(tmp_path), no_camera=True)
    session_dir = Path(engine.session_dir)
    engine.close("camera_flag_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["camera"]["enabled"] is False
    assert metadata["camera_enabled"] is False
    assert metadata["android_unsupported_source_options"]["no_camera"] is True


def test_bridge_default_camera_config_matches_source_cli_metadata(tmp_path):
    engine = create_engine(session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)
    engine.close("camera_flag_default_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["camera"]["enabled"] is True
    assert metadata["camera_enabled"] is False


def test_bridge_accepts_source_audio_device_indices_in_metadata(tmp_path):
    engine = create_engine(session_root=str(tmp_path), input_device=1, output_device=2)
    session_dir = Path(engine.session_dir)
    engine.close("audio_device_flag_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["audio_devices"]["input"] == "android AudioRecord"
    assert metadata["audio_devices"]["output"] == "android AudioTrack"
    assert metadata["config"]["audio"]["input_device"] == 1
    assert metadata["config"]["audio"]["output_device"] == 2
    assert metadata["android_unsupported_source_options"]["input_device"] == 1
    assert metadata["android_unsupported_source_options"]["output_device"] == 2


def test_bridge_accepts_source_camera_options_in_metadata(tmp_path):
    engine = create_engine(
        session_root=str(tmp_path),
        camera_index=2,
        camera_backend="avfoundation",
        camera_width=640,
        camera_height=480,
        camera_fps=24.0,
        list_cameras=True,
        camera_probe_count=8,
    )
    session_dir = Path(engine.session_dir)
    engine.close("camera_options_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["camera"]["enabled"] is True
    assert metadata["config"]["camera"]["index"] == 2
    assert metadata["config"]["camera"]["backend"] == "avfoundation"
    assert metadata["config"]["camera"]["width"] == 640
    assert metadata["config"]["camera"]["height"] == 480
    assert metadata["config"]["camera"]["fps"] == 24.0
    unsupported = metadata["android_unsupported_source_options"]
    assert unsupported["camera_index"] == 2
    assert unsupported["camera_backend"] == "avfoundation"
    assert unsupported["camera_width"] == 640
    assert unsupported["camera_height"] == 480
    assert unsupported["camera_fps"] == 24.0
    assert unsupported["list_cameras"] is True
    assert unsupported["camera_probe_count"] == 8


def test_bridge_accepts_source_visual_blink_options_in_metadata(tmp_path):
    engine = create_engine(
        session_root=str(tmp_path),
        visual_ear_threshold=0.19,
        visual_consecutive_frames=4,
        visual_min_detection_confidence=0.7,
        visual_min_tracking_confidence=0.8,
    )
    session_dir = Path(engine.session_dir)
    engine.close("visual_options_test")

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)

    assert metadata["config"]["visual_blink"]["enabled"] is True
    assert metadata["config"]["visual_blink"]["ear_threshold"] == 0.19
    assert metadata["config"]["visual_blink"]["consecutive_frames"] == 4
    assert metadata["config"]["visual_blink"]["min_detection_confidence"] == 0.7
    assert metadata["config"]["visual_blink"]["min_tracking_confidence"] == 0.8
    unsupported = metadata["android_unsupported_source_options"]
    assert unsupported["visual_ear_threshold"] == 0.19
    assert unsupported["visual_consecutive_frames"] == 4
    assert unsupported["visual_min_detection_confidence"] == 0.7
    assert unsupported["visual_min_tracking_confidence"] == 0.8


def test_bridge_records_android_visual_ear_labels_with_source_labeler(tmp_path):
    engine = create_engine(
        mode="blink",
        session_root=str(tmp_path),
        visual_ear_threshold=0.2,
        visual_consecutive_frames=2,
    )
    session_dir = Path(engine.session_dir)
    engine.enable_android_visual_runtime()

    first = engine.record_android_visual_ear(0.10, True, 0.18, 0.18)
    second = engine.record_android_visual_ear(0.20, True, 0.17, 0.17)
    third = engine.record_android_visual_ear(0.30, True, 0.30, 0.30)
    engine.close("android_visual_ear_test")

    assert first["is_closed"] is True
    assert first["is_blink_event"] is False
    assert second["closed_frames"] == 2
    assert second["is_blink_event"] is True
    assert second["blink_count"] == 1
    assert third["is_blink_event"] is False
    assert third["blink_count"] == 1

    with (session_dir / "visual_labels.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert rows[1]["time_s"] == "0.200000"
    assert rows[1]["face_present"] == "1"
    assert rows[1]["mean_ear"] == "0.170000000"
    assert rows[1]["is_blink_event"] == "1"
    assert rows[1]["blink_count"] == "1"

    with (session_dir / "events.csv").open(newline="", encoding="utf-8") as handle:
        event_rows = list(csv.DictReader(handle))
    assert len(event_rows) == 1
    assert event_rows[0]["event_id"] == "1"
    assert event_rows[0]["time_s"] == "0.200000"
    assert event_rows[0]["label"] == "visual_blink"
    assert event_rows[0]["method"] == "mediapipe_ear"
    assert event_rows[0]["score"] == "0.170000000"
    assert event_rows[0]["threshold"] == "0.200000000"

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["config"]["visual_blink"]["enabled"] is True
    assert metadata["visual_labeling_enabled"] is True
    assert metadata["visual_labeling_error"] is None
    assert metadata["visual_blink_count"] == 1
    assert metadata["android_visual_runtime"]["backend"] == "android_ear_bridge"
    assert metadata["android_visual_runtime"]["labels_recorded"] == 3


def test_bridge_visual_blink_events_annotate_same_acoustic_session(tmp_path):
    engine = create_engine(
        mode="blink",
        session_root=str(tmp_path),
        visual_ear_threshold=0.22,
        visual_consecutive_frames=1,
    )
    session_dir = Path(engine.session_dir)
    engine.enable_android_visual_runtime()

    tx = np.asarray(engine.next_tx_chunk(1024), dtype=np.float32)
    engine.process_rx_chunk(tx, tx)
    visual_state = engine.record_android_visual_ear(0.25, True, 0.18, 0.18)
    engine.close("visual_annotation_test")

    assert visual_state["is_blink_event"] is True
    with (session_dir / "events.csv").open(newline="", encoding="utf-8") as handle:
        event_rows = list(csv.DictReader(handle))
    assert any(row["label"] == "visual_blink" for row in event_rows)
    visual_event = next(row for row in event_rows if row["label"] == "visual_blink")
    assert visual_event["time_s"] == "0.250000"
    assert visual_event["method"] == "mediapipe_ear"
    assert visual_event["score"] == f'{visual_state["mean_ear"]:.9f}'
    with (session_dir / "features.csv").open(newline="", encoding="utf-8") as handle:
        feature_rows = list(csv.DictReader(handle))
    assert len(feature_rows) == 1
    assert feature_rows[0]["time_s"] == "0.000000"


def test_bridge_feature_rows_include_latest_android_visual_state_like_source_app(tmp_path):
    engine = create_engine(
        mode="blink",
        session_root=str(tmp_path),
        visual_ear_threshold=0.2,
        visual_consecutive_frames=1,
    )
    session_dir = Path(engine.session_dir)
    engine.enable_android_visual_runtime()
    visual_state = engine.record_android_visual_ear(0.10, True, 0.18, 0.20)

    tx = np.asarray(engine.next_tx_chunk(1024), dtype=np.float32)
    engine.process_rx_chunk(tx, tx)
    engine.close("android_visual_feature_row_test")

    with (session_dir / "features.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == 1
    row = rows[0]
    assert row["visual_face_present"] == "1"
    assert row["visual_left_ear"] == f"{visual_state['left_ear']:.9f}"
    assert row["visual_right_ear"] == f"{visual_state['right_ear']:.9f}"
    assert row["visual_mean_ear"] == f"{visual_state['mean_ear']:.9f}"
    assert row["visual_is_closed"] == "1"
    assert row["visual_blink_event"] == "1"
    assert row["visual_blink_count"] == "1"


def test_bridge_rejects_android_visual_ear_without_session():
    engine = create_engine(mode="blink")

    with pytest.raises(RuntimeError, match="session recording is not enabled"):
        engine.record_android_visual_ear(0.1, True, 0.2, 0.2)


def test_bridge_rejects_android_visual_labels_until_runtime_is_enabled(tmp_path):
    engine = create_engine(mode="blink", session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)

    with pytest.raises(RuntimeError, match="visual labeling runtime is not enabled for this session"):
        engine.record_android_visual_ear(0.1, True, 0.2, 0.2)

    engine.enable_android_visual_runtime()
    state = engine.record_android_visual_ear(0.2, True, 0.3, 0.3)
    engine.close("visual_runtime_gate_test")

    assert state["face_present"] is True
    with (session_dir / "visual_labels.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["android_visual_runtime"]["runtime_enabled"] is True
    assert metadata["android_visual_runtime"]["labels_recorded"] == 1


def test_bridge_marks_visual_labeling_enabled_when_runtime_is_enabled_before_first_label(tmp_path):
    engine = create_engine(mode="blink", session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)

    engine.enable_android_visual_runtime()
    engine.close("visual_runtime_enabled_before_label")

    with (session_dir / "visual_labels.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == []

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["visual_labeling_enabled"] is True
    assert metadata["visual_labeling_error"] is None
    assert metadata["android_visual_runtime"]["runtime_enabled"] is True
    assert metadata["android_visual_runtime"]["labels_recorded"] == 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mode": "wave"},
        {"mode": "blink", "no_visual_labels": True},
        {"mode": "blink", "no_camera": True},
    ],
)
def test_bridge_rejects_android_visual_labels_when_source_would_not_open_labeler(tmp_path, kwargs):
    engine = create_engine(session_root=str(tmp_path), **kwargs)
    session_dir = Path(engine.session_dir)

    with pytest.raises(RuntimeError, match="visual labeling is not enabled for this session"):
        engine.record_android_visual_ear(0.1, True, 0.2, 0.2)
    engine.close("visual_gate_test")

    with (session_dir / "visual_labels.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == []

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["visual_labeling_enabled"] is False
    assert metadata["android_visual_runtime"]["labels_recorded"] == 0


def test_bridge_records_android_visual_landmarks_using_source_ear_calculation(tmp_path):
    engine = create_engine(
        mode="blink",
        session_root=str(tmp_path),
        visual_ear_threshold=0.25,
        visual_consecutive_frames=1,
    )
    session_dir = Path(engine.session_dir)
    engine.enable_android_visual_runtime()
    landmarks = [0.0] * (478 * 2)
    _put_landmark(landmarks, 263, 0.0, 0.0)
    _put_landmark(landmarks, 362, 2.0, 0.0)
    _put_landmark(landmarks, 387, 0.5, 0.1)
    _put_landmark(landmarks, 374, 0.5, -0.1)
    _put_landmark(landmarks, 386, 1.5, 0.1)
    _put_landmark(landmarks, 380, 1.5, -0.1)
    _put_landmark(landmarks, 33, 0.0, 0.0)
    _put_landmark(landmarks, 133, 2.0, 0.0)
    _put_landmark(landmarks, 160, 0.5, 0.1)
    _put_landmark(landmarks, 144, 0.5, -0.1)
    _put_landmark(landmarks, 158, 1.5, 0.1)
    _put_landmark(landmarks, 153, 1.5, -0.1)

    blink = engine.record_android_visual_landmarks(0.10, True, landmarks)
    open_eye = list(landmarks)
    _put_landmark(open_eye, 387, 0.5, 0.6)
    _put_landmark(open_eye, 374, 0.5, -0.6)
    _put_landmark(open_eye, 386, 1.5, 0.6)
    _put_landmark(open_eye, 380, 1.5, -0.6)
    _put_landmark(open_eye, 160, 0.5, 0.6)
    _put_landmark(open_eye, 144, 0.5, -0.6)
    _put_landmark(open_eye, 158, 1.5, 0.6)
    _put_landmark(open_eye, 153, 1.5, -0.6)
    open_state = engine.record_android_visual_landmarks(0.20, True, open_eye)
    engine.close("android_visual_landmarks_test")

    assert blink["left_ear"] == pytest.approx(0.1)
    assert blink["right_ear"] == pytest.approx(0.1)
    assert blink["is_closed"] is True
    assert blink["is_blink_event"] is True
    assert blink["blink_count"] == 1
    assert open_state["is_blink_event"] is False

    with (session_dir / "visual_labels.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["mean_ear"] == "0.100000000"
    assert rows[0]["is_blink_event"] == "1"

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["android_visual_runtime"]["backend"] == "android_landmark_bridge"
    assert metadata["android_visual_runtime"]["labels_recorded"] == 2


def test_bridge_rejects_invalid_source_cli_choice_values():
    invalid_cases = [
        ({"mode": "invalid"}, "mode"),
        ({"signal_mode": "invalid"}, "signal_mode"),
        ({"signal_mode": "fmcw", "fmcw_emission": "invalid"}, "fmcw_emission"),
        ({"blink_method": "invalid"}, "blink_method"),
    ]

    for kwargs, field_name in invalid_cases:
        with pytest.raises(ValueError, match=field_name):
            create_engine(**kwargs)


def test_core_sync_verification_covers_model_directory(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source_models = source / "models"
    target_models = target / "models"
    source_models.mkdir(parents=True)
    target_models.mkdir(parents=True)

    for relative in _VERIFY_MODULE.CORE_FILES + _VERIFY_MODULE.SUPPORT_FILES:
        (source / relative).write_text(f"{relative}\n", encoding="utf-8")
        (target / relative).write_text(f"{relative}\n", encoding="utf-8")
    (source_models / "model.json").write_text("source model\n", encoding="utf-8")
    (target_models / "model.json").write_text("changed model\n", encoding="utf-8")
    (target_models / "extra.json").write_text("extra model\n", encoding="utf-8")

    monkeypatch.setattr(_VERIFY_MODULE, "TARGET_PACKAGE", target)

    exit_code = _VERIFY_MODULE.main(["verify_core_sync.py", str(source)])

    output = capsys.readouterr().out
    assert exit_code == 1
    assert "model hash mismatch: models/model.json" in output
    assert "extra target model: models/extra.json" in output


def test_core_sync_verification_covers_visual_blink_support_module():
    assert "visual_blink.py" in _VERIFY_MODULE.SUPPORT_FILES


def test_bridge_fmcw_chunk_size_defaults_to_one_chirp_like_source_cli():
    engine = create_engine(signal_mode="fmcw")

    assert engine.audio.chunk_size == int(round(engine.audio.sample_rate * engine.audio.fmcw_chirp_duration))


def test_fmcw_processing_uses_transmitted_tx_chunk():
    engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    wrong_tx = np.zeros_like(tx)

    result = engine.process_rx_chunk(tx, wrong_tx)

    assert result["feature"]["amplitude"] == 0.0


def test_android_baseline_settings_flow_into_blink_config():
    engine = create_engine(
        signal_mode="fmcw",
        chunk_size=2400,
        blink_min_score=0.12,
        twinkle_fmcw_use_intra_chirp_phase_pair=True,
        twinkle_fmcw_min_score=0.30,
        twinkle_fmcw_refractory_s=1.7,
    )

    assert engine.blink_config.min_score == 0.12
    assert engine.blink_config.twinkle_fmcw_use_intra_chirp_phase_pair is True
    assert engine.blink_config.twinkle_fmcw_min_score == 0.30
    assert engine.blink_config.refractory_s == 1.7


def test_source_blink_config_surface_flows_into_android_bridge():
    engine = create_engine(
        signal_mode="fmcw",
        chunk_size=2400,
        blink_history_size=77,
        blink_min_history=11,
        blink_baseline_freeze_s=0.25,
        blink_short_window=5,
        twinkle_candidate_windows=(3, 5, 7),
        twinkle_min_candidate_votes=2,
        blink_phase_pair_lag=4,
        twinkle_peak_gate_enabled=False,
        twinkle_peak_min_ratio=1.4,
        twinkle_max_peak_score=0.9,
        twinkle_max_motion_energy=0.11,
        twinkle_max_sign_changes=4,
        twinkle_large_motion_score=1.9,
        twinkle_large_motion_energy=0.21,
        twinkle_large_motion_suppress_s=0.65,
        shape_smoothing_window=7,
        shape_detection_window=33,
        shape_min_edge_len_s=0.07,
        shape_max_edge_len_s=0.45,
        shape_edge_sigma_k=2.7,
        shape_refractory_s=0.35,
        neural_model_path="models/custom.npz",
    )

    assert engine.blink_config.history_size == 77
    assert engine.blink_config.min_history == 11
    assert engine.blink_config.baseline_freeze_s == 0.25
    assert engine.blink_config.short_window == 5
    assert engine.blink_config.twinkle_candidate_windows == (3, 5, 7)
    assert engine.blink_config.twinkle_min_candidate_votes == 2
    assert engine.blink_config.phase_pair_lag == 4
    assert engine.blink_config.twinkle_peak_gate_enabled is False
    assert engine.blink_config.twinkle_peak_min_ratio == 1.4
    assert engine.blink_config.twinkle_max_peak_score == 0.9
    assert engine.blink_config.twinkle_max_motion_energy == 0.11
    assert engine.blink_config.twinkle_max_sign_changes == 4
    assert engine.blink_config.twinkle_large_motion_score == 1.9
    assert engine.blink_config.twinkle_large_motion_energy == 0.21
    assert engine.blink_config.twinkle_large_motion_suppress_s == 0.65
    assert engine.blink_config.shape_smoothing_window == 7
    assert engine.blink_config.shape_detection_window == 33
    assert engine.blink_config.shape_min_edge_len_s == 0.07
    assert engine.blink_config.shape_max_edge_len_s == 0.45
    assert engine.blink_config.shape_edge_sigma_k == 2.7
    assert engine.blink_config.shape_refractory_s == 0.35
    assert engine.blink_config.neural_model_path == "models/custom.npz"


def test_bridge_candidate_windows_string_matches_source_cli_filtering():
    engine = create_engine(twinkle_candidate_windows="0, 3, -2, , 5")

    assert engine.blink_config.twinkle_candidate_windows == (3, 5)


def test_source_wave_detector_config_surface_flows_into_android_bridge():
    engine = create_engine(
        signal_mode="tone",
        wave_history_size=66,
        wave_min_history=12,
        wave_threshold_k=7.5,
        wave_min_energy=0.03,
        wave_refractory_s=1.2,
        wave_baseline_freeze_s=0.4,
        wave_detection_hold_s=1.6,
    )

    assert engine.detector_config.history_size == 66
    assert engine.detector_config.min_history == 12
    assert engine.detector_config.threshold_k == 7.5
    assert engine.detector_config.min_energy == 0.03
    assert engine.detector_config.refractory_s == 1.2
    assert engine.detector_config.baseline_freeze_s == 0.4
    assert engine.detector_config.detection_hold_s == 1.6


def test_blink_mode_does_not_advance_wave_detector_state():
    engine = create_engine(mode="blink", signal_mode="fmcw", chunk_size=2400)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)

    result = engine.process_rx_chunk(tx, tx)

    assert len(engine.wave_detector.history) == 0
    assert "is_event" in result["blink"]
    assert "is_event" in result["wave"]


def test_wave_mode_does_not_advance_blink_detector_state():
    engine = create_engine(mode="wave", signal_mode="tone", chunk_size=1024)
    tx = np.asarray(engine.next_tx_chunk(1024), dtype=np.float32)

    result = engine.process_rx_chunk(tx, tx)

    assert len(engine.blink_detector.phase_window) == 0
    assert len(engine.blink_detector.amplitude_window) == 0
    assert "is_event" in result["wave"]
    assert "is_event" in result["blink"]


def test_short_record_read_advances_by_played_tx_length():
    engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    rx = tx[:1200]

    result = engine.process_rx_chunk(rx, tx)
    next_tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    expected_next_tx = np.asarray(create_engine(signal_mode="fmcw").next_tx_chunk(4800), dtype=np.float32)[2400:]

    assert result["feature"]["sample_index"] == 0
    assert engine.sample_index == 2400
    np.testing.assert_allclose(next_tx, expected_next_tx, atol=1e-6)


def test_next_tx_pcm16_matches_float_tx_shape_and_scale():
    engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    pcm = engine.next_tx_pcm16(2400)
    decoded = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32767.0

    assert isinstance(pcm, bytes)
    assert len(pcm) == 2400 * 2
    assert decoded.shape == tx.shape
    np.testing.assert_allclose(decoded, tx, atol=1.0 / 32767.0)


def test_cached_pcm16_tx_processing_advances_by_played_length():
    engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    pcm = engine.next_tx_pcm16(2400)
    tx = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32767.0
    rx = tx[:1200]

    result = engine.process_rx_chunk_with_cached_tx(rx, 2400)
    next_tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    expected_next_tx = np.asarray(create_engine(signal_mode="fmcw").next_tx_chunk(4800), dtype=np.float32)[2400:]

    assert result["feature"]["sample_index"] == 0
    assert engine.sample_index == 2400
    np.testing.assert_allclose(next_tx, expected_next_tx, atol=1e-6)


def test_pcm16_rx_processing_matches_float_processing_sample_clock():
    float_engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    float_tx = np.asarray(float_engine.next_tx_chunk(2400), dtype=np.float32)
    float_result = float_engine.process_rx_chunk(float_tx, float_tx)

    pcm_engine = create_engine(signal_mode="fmcw", chunk_size=2400)
    tx_pcm = pcm_engine.next_tx_pcm16(2400)
    rx_pcm = tx_pcm[:1200 * 2]
    pcm_result = pcm_engine.process_rx_pcm16_chunk_with_cached_tx(rx_pcm, 1200, 2400)

    assert pcm_result["feature"]["sample_index"] == float_result["feature"]["sample_index"]
    assert pcm_engine.sample_index == 2400
    assert pcm_result["feature"]["signal_mode"] == "fmcw"
    assert pcm_result["feature"]["range_bin"] == 15


def test_pcm16_summary_bridge_returns_flat_java_friendly_fields():
    engine = create_engine(mode="wave", signal_mode="tone", chunk_size=1024)
    tx_pcm = engine.next_tx_pcm16(1024)

    summary = engine.process_rx_pcm16_summary_with_cached_tx(tx_pcm, len(tx_pcm), 1024)

    assert set(summary) >= {"is_event", "event_id", "time_s", "score", "threshold", "motion_energy"}
    assert isinstance(summary["is_event"], bool)
    assert isinstance(summary["event_id"], int)
    assert isinstance(summary["time_s"], float)
    assert isinstance(summary["score"], float)
    assert isinstance(summary["threshold"], float)
    assert isinstance(summary["motion_energy"], float)


def test_pcm16_summary_exposes_twinkle_fmcw_metric_as_separate_android_visualization_line():
    summary_engine = create_engine(mode="blink", signal_mode="fmcw", chunk_size=2400)
    summary = None
    metric_score = 0.0
    detector_score = 0.0
    for chunk_index in range(20):
        tx = np.asarray(summary_engine.next_tx_chunk(2400), dtype=np.float32)
        rx = (tx * (1.0 + 0.1 * np.sin(chunk_index))).astype(np.float32)
        rx_pcm = np.rint(np.clip(rx, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        full_engine = create_engine(mode="blink", signal_mode="fmcw", chunk_size=2400)
        summary_engine_for_chunk = create_engine(mode="blink", signal_mode="fmcw", chunk_size=2400)
        for replay_index in range(chunk_index + 1):
            replay_tx = np.asarray(full_engine.next_tx_chunk(2400), dtype=np.float32)
            replay_rx = (replay_tx * (1.0 + 0.1 * np.sin(replay_index))).astype(np.float32)
            replay_rx_pcm = np.rint(np.clip(replay_rx, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
            full_result = full_engine.process_rx_pcm16_chunk_with_cached_tx(
                replay_rx_pcm,
                len(replay_rx_pcm),
                2400,
            )
            summary_engine_for_chunk.next_tx_pcm16(2400)
            summary = summary_engine_for_chunk.process_rx_pcm16_summary_with_cached_tx(
                replay_rx_pcm,
                len(replay_rx_pcm),
                2400,
            )
        metric_score = full_result["blink"]["metrics"]["twinkle_fmcw_phase_score"]
        detector_score = full_result["blink"]["score"]
        if metric_score > 0.0 and detector_score == 0.0:
            break

    assert summary is not None
    assert metric_score > 0.0
    assert summary["score"] == pytest.approx(detector_score)
    assert summary["fmcw_score"] == pytest.approx(metric_score)
    assert summary["detector_score"] == pytest.approx(detector_score)
    assert summary["score_source"] == "detector_score"


def test_engine_records_source_compatible_session(tmp_path):
    engine = create_engine(mode="blink", signal_mode="fmcw", chunk_size=2400, session_root=str(tmp_path), max_duration_s=1.25)
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)

    result = engine.process_rx_chunk(tx, tx)
    session_dir = Path(engine.session_dir)
    engine.close("test_complete")

    assert session_dir.parent == tmp_path
    assert session_dir.name.startswith("hp_blink_")
    assert not session_dir.name.startswith("hp_blink_android_")
    for name in ("audio.wav", "features.csv", "events.csv", "manual_markers.csv", "visual_labels.csv", "metadata.json"):
        assert (session_dir / name).exists()
    assert not (session_dir / "android_bridge_stage.txt").exists()

    with wave.open(str(session_dir / "audio.wav"), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 48000
        assert wav.getnframes() == 2400

    with (session_dir / "features.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["time_s"] == f'{result["feature"]["time_s"]:.6f}'
    assert rows[0]["sample_index"] == "0"
    assert rows[0]["signal_mode"] == "fmcw"
    assert "twinkle_fmcw_phase_score" in rows[0]

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["detector_mode"] == "blink"
    assert metadata["blink_method"] == "twinkle"
    assert metadata["shutdown_reason"] == "test_complete"
    assert metadata["config"]["audio"]["signal_mode"] == "fmcw"
    assert metadata["config"]["camera"]["enabled"] is True
    assert metadata["config"]["visual_blink"]["enabled"] is True
    assert metadata["visual_labeling_enabled"] is False
    assert metadata["visual_labeling_error"] == "not implemented on Android"
    assert metadata["config"]["max_duration_s"] == 1.25
    assert metadata["android_session_export"]["session_dir"] == str(session_dir)
    assert metadata["android_session_export"]["adb_pull_command"] == (
        f'adb pull "{session_dir}" .'
    )


def test_android_session_replays_with_source_benchmark(tmp_path):
    engine = create_engine(signal_mode="fmcw", chunk_size=2400, session_root=str(tmp_path))
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)

    engine.process_rx_chunk(tx, tx)
    session_dir = Path(engine.session_dir)
    engine.close("benchmark_replay")

    config = BlinkDetectionConfig(method="twinkle")
    feature_run = benchmark_session(session_dir, config, source="features", truth="manual")
    audio_run = benchmark_session(session_dir, config, source="audio", truth="manual")
    event_run = benchmark_session(session_dir, config, source="events", truth="manual")

    assert feature_run.session == str(session_dir)
    assert feature_run.source == "features"
    assert audio_run.source == "audio"
    assert event_run.source == "events"
    assert feature_run.summary.blink_markers == 0


def test_wave_session_uses_source_compatible_directory_prefix(tmp_path):
    engine = create_engine(mode="wave", session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)
    engine.close("prefix_test")

    assert session_dir.parent == tmp_path
    assert session_dir.name.startswith("hp_wave_")
    assert not session_dir.name.startswith("hp_wave_android_")


def test_engine_writes_source_compatible_manual_marker(tmp_path):
    engine = create_engine(signal_mode="fmcw", chunk_size=2400, session_root=str(tmp_path))
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    result = engine.process_rx_chunk(tx, tx)
    session_dir = Path(engine.session_dir)

    marker = engine.write_marker(label="blink", key="b")
    engine.close("marker_test")

    assert marker["label"] == "blink"
    assert marker["key"] == "b"
    assert marker["time_s"] == result["feature"]["time_s"]

    with (session_dir / "manual_markers.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["label"] == "blink"
    assert rows[0]["key"] == "b"
    assert rows[0]["time_s"] == f'{result["feature"]["time_s"]:.6f}'
    assert rows[0]["amplitude"] == f'{result["feature"]["amplitude"]:.9f}'
    assert rows[0]["signal_mode"] == "fmcw"
    assert rows[0]["range_bin"] == "15"

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["manual_marker_count"] == 1


def test_engine_writes_source_compatible_marker_before_first_feature(tmp_path):
    engine = create_engine(signal_mode="fmcw", chunk_size=2400, session_root=str(tmp_path))
    session_dir = Path(engine.session_dir)

    marker = engine.write_marker(label="blink", key="b")
    engine.close("early_marker_test")

    assert marker["label"] == "blink"
    assert marker["key"] == "b"
    assert marker["time_s"] == 0.0

    with (session_dir / "manual_markers.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["label"] == "blink"
    assert rows[0]["key"] == "b"
    assert rows[0]["time_s"] == "0.000000"
    assert rows[0]["amplitude"] == ""
    assert rows[0]["phase"] == ""
    assert rows[0]["motion_energy"] == ""
    assert rows[0]["signal_mode"] == ""
    assert rows[0]["range_bin"] == ""

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    assert metadata["manual_marker_count"] == 1


def test_engine_can_stop_and_start_distinct_sessions(tmp_path):
    engine = create_engine(signal_mode="fmcw", chunk_size=2400, session_root=str(tmp_path))

    first_dir = Path(engine.session_dir)
    first_wave_detector = engine.wave_detector
    first_blink_detector = engine.blink_detector
    first_background = engine.background
    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    engine.process_rx_chunk(tx, tx)
    engine.stop_session("first_stop")

    second_info = engine.start_session()
    second_dir = Path(second_info["session_dir"])
    assert engine.sample_index == 0
    assert engine.previous_feature is None
    assert engine.latest_feature is None
    assert engine.pending_tx_samples is None
    assert engine.wave_detector is not first_wave_detector
    assert engine.blink_detector is not first_blink_detector
    assert engine.background is not first_background

    tx = np.asarray(engine.next_tx_chunk(2400), dtype=np.float32)
    engine.process_rx_chunk(tx, tx)
    engine.stop_session("second_stop")

    assert first_dir != second_dir
    for session_dir, reason in ((first_dir, "first_stop"), (second_dir, "second_stop")):
        with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
            metadata = json.load(handle)
        assert metadata["shutdown_reason"] == reason
        with wave.open(str(session_dir / "audio.wav"), "rb") as wav:
            assert wav.getnframes() == 2400
        with (session_dir / "features.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["sample_index"] == "0"


def test_bridge_start_session_flushes_headers_before_runtime_reset(tmp_path):
    engine = create_engine(signal_mode="tone", session_root=str(tmp_path), auto_start_session=False)

    info = engine.start_session()
    session_dir = Path(info["session_dir"])

    assert (session_dir / "features.csv").stat().st_size > 0
    assert (session_dir / "events.csv").stat().st_size > 0
    assert (session_dir / "manual_markers.csv").stat().st_size > 0
    assert (session_dir / "visual_labels.csv").stat().st_size > 0
    engine.stop_session("header_flush_test")


def test_bridge_start_session_has_android_stage_logs_for_hang_diagnosis():
    source = (PYTHON_ROOT / "android_bridge.py").read_text(encoding="utf-8")
    start_body = source[source.index("    def start_session"):source.index("    def close")]

    assert "def _android_log(" in source
    assert '_android_log("start_session begin")' in start_body
    assert '_android_log("start_session writer opened")' in start_body
    assert '_android_log("start_session runtime reset")' in start_body
    assert '_android_log("start_session complete")' in start_body


def test_bridge_start_session_does_not_write_stage_file_by_default(tmp_path):
    engine = create_engine(signal_mode="tone", session_root=str(tmp_path), auto_start_session=False)

    info = engine.start_session()
    session_dir = Path(info["session_dir"])

    assert not (session_dir / "android_bridge_stage.txt").exists()
    engine.stop_session("default_stage_file_test")


def test_bridge_start_session_writes_stage_file_when_android_stage_diagnostics_enabled(tmp_path):
    engine = create_engine(
        signal_mode="tone",
        session_root=str(tmp_path),
        auto_start_session=False,
        android_stage_diagnostics=True,
    )

    info = engine.start_session()
    session_dir = Path(info["session_dir"])
    stage_text = (session_dir / "android_bridge_stage.txt").read_text(encoding="utf-8")

    assert "start_session begin" in stage_text
    assert "writer opened" in stage_text
    assert "runtime reset" in stage_text
    assert "complete" in stage_text
    engine.stop_session("stage_file_test")


def test_bridge_exposes_string_session_start_for_chaquopy_java_bridge(tmp_path):
    engine = create_engine(signal_mode="tone", session_root=str(tmp_path), auto_start_session=False)

    session_dir = engine.start_session_dir()

    assert isinstance(session_dir, str)
    assert Path(session_dir).name.startswith("hp_wave_")
    engine.stop_session("string_start_test")


def _put_landmark(flat_xy, index, x, y):
    flat_xy[index * 2] = float(x)
    flat_xy[index * 2 + 1] = float(y)
