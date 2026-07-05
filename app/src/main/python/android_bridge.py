from __future__ import annotations

from dataclasses import asdict
import logging
import platform
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from hp_acoustic_wave.blink_detector import BlinkDetectionResult, build_blink_detector
from hp_acoustic_wave.config import AudioConfig, BlinkConfig, CameraConfig, DetectorConfig, VisualBlinkConfig
from hp_acoustic_wave.detector import AdaptiveWaveDetector, DetectionResult
from hp_acoustic_wave.dsp import (
    FmcwBackgroundSubtractor,
    extract_chunk_feature,
    extract_fmcw_chunk_feature,
    extract_uao_pulse_chunk_feature,
    generate_fmcw_chirp,
    generate_tone,
    generate_uao_pulse,
)
from hp_acoustic_wave.session_io import FEATURE_FIELDS, SessionWriter, create_session_dir
from hp_acoustic_wave.visual_blink import (
    EAR_LEFT_EYE_IDXS,
    EAR_RIGHT_EYE_IDXS,
    VisualBlinkLabeler,
    calculate_ear,
)


_LOGGER = logging.getLogger("TwinkleAndroid")


def _android_log(message: str) -> None:
    _LOGGER.info(message)


def _write_stage(session_dir: Optional[Path], message: str) -> None:
    if session_dir is None:
        return
    with (Path(session_dir) / "android_bridge_stage.txt").open("a", encoding="utf-8") as handle:
        handle.write(f"{message}\n")
        handle.flush()


class AcousticEngine:
    def __init__(
        self,
        mode: str = "wave",
        blink_method: str = "twinkle",
        signal_mode: str = "tone",
        sample_rate: int = 48_000,
        chunk_size: int = 1_024,
        tone_hz: float = 18_500.0,
        amplitude: float = 0.12,
        fmcw_freq_low: float = 17_000.0,
        fmcw_freq_high: float = 23_000.0,
        fmcw_chirp_duration: float = 0.05,
        fmcw_lowpass_cutoff: float = 5_000.0,
        fmcw_range_bin: int = 15,
        fmcw_motion_amplitude_floor: float = 0.02,
        fmcw_emission: str = "linear",
        uao_pulse_freq_low: float = 17_000.0,
        uao_pulse_freq_high: float = 23_000.0,
        uao_pulse_chirp_samples: int = 480,
        uao_pulse_interval_samples: int = 2_000,
        uao_pulse_analysis_samples: int = 1_040,
        wave_history_size: int = 120,
        wave_min_history: int = 20,
        wave_threshold_k: float = 8.0,
        wave_min_energy: float = 0.015,
        wave_refractory_s: float = 0.9,
        wave_baseline_freeze_s: float = 1.0,
        wave_detection_hold_s: float = 2.0,
        blink_history_size: int = 120,
        blink_min_history: int = 20,
        blink_threshold_k: float = 2.5,
        blink_min_score: float = 0.006,
        blink_refractory_s: float = 1.05,
        blink_baseline_freeze_s: float = 0.60,
        blink_short_window: int = 9,
        twinkle_candidate_windows=(),
        twinkle_min_candidate_votes: int = 1,
        blink_phase_pair_lag: int = 3,
        blink_absolute_score_floor: float = 0.0,
        blink_phase_step_floor: float = 0.015,
        blink_startup_ignore_s: float = 0.0,
        blink_release_ratio: float = 0.4,
        twinkle_peak_gate_enabled: bool = True,
        twinkle_peak_min_ratio: float = 1.0,
        twinkle_max_peak_score: float = 1.2,
        twinkle_max_motion_energy: float = 0.22,
        twinkle_max_sign_changes: int = 2,
        twinkle_large_motion_score: float = 1.5,
        twinkle_large_motion_energy: float = 0.18,
        twinkle_large_motion_suppress_s: float = 0.75,
        twinkle_fmcw_min_amplitude: float = 0.005,
        twinkle_fmcw_min_score: float = 0.09,
        twinkle_fmcw_phase_pair_weight: float = 0.5,
        twinkle_fmcw_max_amplitude_delta_ratio: float = 0.45,
        twinkle_fmcw_min_range_spread_ratio: float = 0.0,
        twinkle_fmcw_refractory_s: float = 1.3,
        twinkle_fmcw_use_intra_chirp_phase_pair: bool = False,
        twinkle_fmcw_use_orthogonality: bool = False,
        shape_smoothing_window: int = 5,
        shape_detection_window: int = 30,
        shape_min_edge_len_s: float = 0.05,
        shape_max_edge_len_s: float = 0.5,
        shape_edge_sigma_k: float = 3.0,
        shape_refractory_s: float = 0.5,
        neural_model_path: str = "",
        no_camera: bool = False,
        no_visual_labels: bool = False,
        input_device: Optional[int] = None,
        output_device: Optional[int] = None,
        camera_index: int = 0,
        camera_backend: str = "auto",
        camera_width: int = 1280,
        camera_height: int = 720,
        camera_fps: float = 30.0,
        list_cameras: bool = False,
        camera_probe_count: int = 5,
        visual_ear_threshold: float = 0.22,
        visual_consecutive_frames: int = 3,
        visual_min_detection_confidence: float = 0.5,
        visual_min_tracking_confidence: float = 0.5,
        session_root: Optional[str] = None,
        max_duration_s: Optional[float] = None,
        auto_start_session: bool = True,
        android_stage_diagnostics: bool = False,
    ):
        self.mode = _choice("mode", mode, ("wave", "blink"))
        resolved_signal_mode = _choice("signal_mode", signal_mode, ("tone", "fmcw", "uao_pulse"))
        resolved_sample_rate = int(sample_rate)
        resolved_chirp_duration = float(fmcw_chirp_duration)
        resolved_chunk_size = int(chunk_size)
        resolved_uao_pulse_interval_samples = int(uao_pulse_interval_samples)
        resolved_input_device = _optional_device_index(input_device)
        resolved_output_device = _optional_device_index(output_device)
        if resolved_signal_mode == "fmcw":
            resolved_chunk_size = int(round(resolved_sample_rate * resolved_chirp_duration))
        elif resolved_signal_mode == "uao_pulse":
            resolved_chunk_size = resolved_uao_pulse_interval_samples
        self.audio = AudioConfig(
            sample_rate=resolved_sample_rate,
            tone_hz=float(tone_hz),
            chunk_size=resolved_chunk_size,
            output_amplitude=float(amplitude),
            input_device=resolved_input_device,
            output_device=resolved_output_device,
            signal_mode=resolved_signal_mode,
            fmcw_freq_low=float(fmcw_freq_low),
            fmcw_freq_high=float(fmcw_freq_high),
            fmcw_chirp_duration=resolved_chirp_duration,
            fmcw_lowpass_cutoff=float(fmcw_lowpass_cutoff),
            fmcw_range_bin=int(fmcw_range_bin),
            fmcw_motion_amplitude_floor=float(fmcw_motion_amplitude_floor),
            fmcw_emission=_choice(
                "fmcw_emission",
                fmcw_emission,
                ("linear", "linear_tukey", "cw_fmcw_hybrid", "triangle"),
            ),
            uao_pulse_freq_low=float(uao_pulse_freq_low),
            uao_pulse_freq_high=float(uao_pulse_freq_high),
            uao_pulse_chirp_samples=int(uao_pulse_chirp_samples),
            uao_pulse_interval_samples=resolved_uao_pulse_interval_samples,
            uao_pulse_analysis_samples=int(uao_pulse_analysis_samples),
        )
        self.detector_config = DetectorConfig(
            history_size=int(wave_history_size),
            min_history=int(wave_min_history),
            threshold_k=float(wave_threshold_k),
            min_energy=float(wave_min_energy),
            refractory_s=float(wave_refractory_s),
            baseline_freeze_s=float(wave_baseline_freeze_s),
            detection_hold_s=float(wave_detection_hold_s),
        )
        blink_config = BlinkConfig(
            method=_choice(
                "blink_method",
                blink_method,
                (
                    "old_twinkle",
                    "blinklistener",
                    "bump",
                    "twinkle",
                    "shape",
                    "motion",
                    "pulse",
                    "hybridpulse",
                    "hybridcluster",
                    "highrecall",
                    "neural",
                    "nerual",
                    "both",
                ),
            ),
            history_size=int(blink_history_size),
            min_history=int(blink_min_history),
            threshold_k=float(blink_threshold_k),
            min_score=float(blink_min_score),
            refractory_s=float(blink_refractory_s),
            baseline_freeze_s=float(blink_baseline_freeze_s),
            short_window=int(blink_short_window),
            twinkle_candidate_windows=_int_tuple(twinkle_candidate_windows),
            twinkle_min_candidate_votes=int(twinkle_min_candidate_votes),
            phase_pair_lag=int(blink_phase_pair_lag),
            absolute_score_floor=float(blink_absolute_score_floor),
            phase_step_floor=float(blink_phase_step_floor),
            startup_ignore_s=float(blink_startup_ignore_s),
            release_ratio=float(blink_release_ratio),
            twinkle_peak_gate_enabled=bool(twinkle_peak_gate_enabled),
            twinkle_peak_min_ratio=float(twinkle_peak_min_ratio),
            twinkle_max_peak_score=float(twinkle_max_peak_score),
            twinkle_max_motion_energy=float(twinkle_max_motion_energy),
            twinkle_max_sign_changes=int(twinkle_max_sign_changes),
            twinkle_large_motion_score=float(twinkle_large_motion_score),
            twinkle_large_motion_energy=float(twinkle_large_motion_energy),
            twinkle_large_motion_suppress_s=float(twinkle_large_motion_suppress_s),
            twinkle_fmcw_min_amplitude=float(twinkle_fmcw_min_amplitude),
            twinkle_fmcw_min_score=float(twinkle_fmcw_min_score),
            twinkle_fmcw_phase_pair_weight=float(twinkle_fmcw_phase_pair_weight),
            twinkle_fmcw_max_amplitude_delta_ratio=float(twinkle_fmcw_max_amplitude_delta_ratio),
            twinkle_fmcw_min_range_spread_ratio=float(twinkle_fmcw_min_range_spread_ratio),
            twinkle_fmcw_refractory_s=float(twinkle_fmcw_refractory_s),
            twinkle_fmcw_use_intra_chirp_phase_pair=bool(twinkle_fmcw_use_intra_chirp_phase_pair),
            twinkle_fmcw_use_orthogonality=bool(twinkle_fmcw_use_orthogonality),
            shape_smoothing_window=int(shape_smoothing_window),
            shape_detection_window=int(shape_detection_window),
            shape_min_edge_len_s=float(shape_min_edge_len_s),
            shape_max_edge_len_s=float(shape_max_edge_len_s),
            shape_edge_sigma_k=float(shape_edge_sigma_k),
            shape_refractory_s=float(shape_refractory_s),
            neural_model_path=str(neural_model_path),
        )
        if self.audio.signal_mode == "fmcw":
            blink_config.refractory_s = blink_config.twinkle_fmcw_refractory_s
        self.blink_config = blink_config
        self.no_camera = bool(no_camera)
        self.no_visual_labels = bool(no_visual_labels)
        self.input_device = resolved_input_device
        self.output_device = resolved_output_device
        self.camera_config = CameraConfig(
            enabled=not self.no_camera,
            index=int(camera_index),
            backend=_choice("camera_backend", camera_backend, ("auto", "any", "avfoundation")),
            width=int(camera_width),
            height=int(camera_height),
            fps=float(camera_fps),
        )
        self.list_cameras = bool(list_cameras)
        self.camera_probe_count = int(camera_probe_count)
        self.visual_blink_config = VisualBlinkConfig(
            enabled=not self.no_visual_labels,
            ear_threshold=float(visual_ear_threshold),
            consecutive_frames=int(visual_consecutive_frames),
            min_detection_confidence=float(visual_min_detection_confidence),
            min_tracking_confidence=float(visual_min_tracking_confidence),
        )
        self.session_root = str(session_root) if session_root else ""
        self.max_duration_s = None if max_duration_s is None else float(max_duration_s)
        self.android_stage_diagnostics = bool(android_stage_diagnostics)
        self.session_dir: Optional[Path] = None
        self.writer: Optional[SessionWriter] = None
        self._closed = False
        self.visual_labeler = VisualBlinkLabeler(
            ear_threshold=float(self.visual_blink_config.ear_threshold),
            consecutive_frames=int(self.visual_blink_config.consecutive_frames),
        )
        self.visual_labeling_enabled = False
        self.visual_labeling_error = "not implemented on Android"
        self.latest_visual_blink_count = 0
        self.android_visual_labels_recorded = 0
        self.android_visual_backend = "android_ear_bridge"
        self.android_visual_runtime_enabled = False
        self._reset_runtime_state()
        if self.session_root and bool(auto_start_session):
            self.start_session()

    def _reset_runtime_state(self) -> None:
        self.wave_detector = AdaptiveWaveDetector(self.detector_config)
        self.blink_detector = build_blink_detector(self.blink_config)
        self.previous_feature = None
        self.latest_feature = None
        self.latest_visual_state = None
        self.latest_event_id = 0
        self.manual_marker_count = 0
        self.sample_index = 0
        self.pending_tx_samples = None
        self.background = FmcwBackgroundSubtractor() if self.audio.signal_mode == "fmcw" else None

    def record_android_visual_ear(
        self,
        time_s: float,
        face_present: bool,
        left_ear: float,
        right_ear: float,
    ) -> Dict:
        if self.writer is None:
            raise RuntimeError("session recording is not enabled")
        if not self._android_visual_labeling_requested():
            raise RuntimeError("visual labeling is not enabled for this session")
        if not self.android_visual_runtime_enabled:
            raise RuntimeError("visual labeling runtime is not enabled for this session")
        state = self.visual_labeler.update(
            time_s=float(time_s),
            face_present=bool(face_present),
            left_ear=float(left_ear),
            right_ear=float(right_ear),
        )
        self.writer.write_visual_label(
            time_s=state.time_s,
            face_present=state.face_present,
            left_ear=state.left_ear,
            right_ear=state.right_ear,
            mean_ear=state.mean_ear,
            is_closed=state.is_closed,
            closed_frames=state.closed_frames,
            is_blink_event=state.is_blink_event,
            blink_count=state.blink_count,
        )
        if state.is_blink_event:
            motion_energy = 0.0 if self.previous_feature is None else self.previous_feature.motion_energy
            self.writer.write_event(
                event_id=state.blink_count,
                time_s=state.time_s,
                motion_energy=motion_energy,
                threshold=self.visual_blink_config.ear_threshold,
                label="visual_blink",
                method="mediapipe_ear",
                score=state.mean_ear,
            )
        self.writer.flush()
        self.visual_labeling_enabled = True
        self.visual_labeling_error = None
        self.latest_visual_state = state
        self.latest_visual_blink_count = int(state.blink_count)
        self.android_visual_labels_recorded += 1
        return asdict(state)

    def record_android_visual_landmarks(
        self,
        time_s: float,
        face_present: bool,
        flat_landmark_xy,
    ) -> Dict:
        landmarks = _flat_xy_to_points(flat_landmark_xy)
        left_ear = calculate_ear(landmarks, EAR_LEFT_EYE_IDXS)
        right_ear = calculate_ear(landmarks, EAR_RIGHT_EYE_IDXS)
        result = self.record_android_visual_ear(time_s, face_present, left_ear, right_ear)
        self.android_visual_backend = "android_landmark_bridge"
        return result

    def enable_android_visual_runtime(self) -> Dict:
        if not self._android_visual_labeling_requested():
            raise RuntimeError("visual labeling is not enabled for this session")
        self.android_visual_runtime_enabled = True
        self.visual_labeling_enabled = True
        self.visual_labeling_error = None
        return {"runtime_enabled": True}

    def _android_visual_labeling_requested(self) -> bool:
        return (
            self.mode == "blink"
            and bool(self.camera_config.enabled)
            and bool(self.visual_blink_config.enabled)
        )

    def next_tx_chunk(self, frame_count: Optional[int] = None) -> List[float]:
        return self._generate_tx(int(frame_count or self.audio.chunk_size)).astype(np.float32).tolist()

    def next_tx_pcm16(self, frame_count: Optional[int] = None) -> bytes:
        tx = self._generate_tx(int(frame_count or self.audio.chunk_size)).astype(np.float32)
        self.pending_tx_samples = tx
        return _float_to_pcm16_bytes(tx)

    def process_rx_chunk_with_cached_tx(self, rx_samples, played_frame_count: Optional[int] = None) -> Dict:
        if self.pending_tx_samples is None:
            frame_count = int(played_frame_count or self.audio.chunk_size)
            tx = self._generate_tx(frame_count).astype(np.float32)
        else:
            tx = self.pending_tx_samples
        self.pending_tx_samples = None
        return self.process_rx_chunk(rx_samples, tx)

    def process_rx_pcm16_chunk_with_cached_tx(
        self,
        rx_pcm16,
        read_byte_count: Optional[int] = None,
        played_frame_count: Optional[int] = None,
    ) -> Dict:
        rx = _pcm16_bytes_to_float(rx_pcm16, read_byte_count)
        return self.process_rx_chunk_with_cached_tx(rx, played_frame_count)

    def process_rx_pcm16_summary_with_cached_tx(
        self,
        rx_pcm16,
        read_byte_count: Optional[int] = None,
        played_frame_count: Optional[int] = None,
    ) -> Dict:
        result = self.process_rx_pcm16_chunk_with_cached_tx(
            rx_pcm16,
            read_byte_count,
            played_frame_count,
        )
        detector = result["blink"] if self.mode == "blink" else result["wave"]
        feature = result["feature"]
        detector_score = float(detector.get("score", feature["motion_energy"]))
        score = detector_score
        fmcw_score = 0.0
        score_source = "detector_score"
        metrics = detector.get("metrics") or {}
        if self.mode == "blink":
            twinkle_fmcw_score = metrics.get("twinkle_fmcw_phase_score")
            if twinkle_fmcw_score is not None:
                fmcw_score = float(twinkle_fmcw_score)
        return {
            "is_event": bool(detector["is_event"]),
            "event_id": int(detector["event_id"]),
            "time_s": float(feature["time_s"]),
            "score": float(score),
            "fmcw_score": float(fmcw_score),
            "detector_score": detector_score,
            "score_source": score_source,
            "threshold": float(detector["threshold"]),
            "motion_energy": float(feature["motion_energy"]),
        }

    def _generate_tx(self, count: int) -> np.ndarray:
        if self.audio.signal_mode == "uao_pulse":
            return generate_uao_pulse(
                count,
                self.audio.sample_rate,
                self.audio.uao_pulse_freq_low,
                self.audio.uao_pulse_freq_high,
                self.audio.uao_pulse_chirp_samples,
                self.sample_index,
                self.audio.output_amplitude,
            )
        if self.audio.signal_mode == "fmcw":
            return generate_fmcw_chirp(
                count,
                self.audio.sample_rate,
                self.audio.fmcw_freq_low,
                self.audio.fmcw_freq_high,
                self.audio.fmcw_chirp_duration,
                self.sample_index,
                self.audio.output_amplitude,
                emission=self.audio.fmcw_emission,
            )
        return generate_tone(
            count,
            self.audio.sample_rate,
            self.audio.tone_hz,
            self.sample_index,
            self.audio.output_amplitude,
        )

    def process_rx_chunk(self, rx_samples, tx_samples=None) -> Dict:
        rx = np.asarray(rx_samples, dtype=np.float32)
        if rx.size == 0:
            raise ValueError("rx_samples must not be empty")
        if tx_samples is None:
            tx = np.asarray(self.next_tx_chunk(rx.size), dtype=np.float32)
        else:
            tx = np.asarray(tx_samples, dtype=np.float32)
        if tx.size == 0:
            raise ValueError("tx_samples must not be empty")
        correlation_frame = None
        if self.audio.signal_mode == "fmcw":
            feature = extract_fmcw_chunk_feature(
                rx,
                tx,
                sample_rate=self.audio.sample_rate,
                freq_low=self.audio.fmcw_freq_low,
                freq_high=self.audio.fmcw_freq_high,
                chirp_duration=self.audio.fmcw_chirp_duration,
                range_bin=self.audio.fmcw_range_bin,
                start_sample=self.sample_index,
                previous=self.previous_feature,
                lowpass_cutoff=self.audio.fmcw_lowpass_cutoff,
                motion_amplitude_floor=self.audio.fmcw_motion_amplitude_floor,
                background_subtractor=self.background,
                emission=self.audio.fmcw_emission,
            )
        elif self.audio.signal_mode == "uao_pulse":
            feature, correlation_frame = extract_uao_pulse_chunk_feature(
                rx,
                tx,
                sample_rate=self.audio.sample_rate,
                freq_low=self.audio.uao_pulse_freq_low,
                freq_high=self.audio.uao_pulse_freq_high,
                chirp_samples=self.audio.uao_pulse_chirp_samples,
                analysis_samples=self.audio.uao_pulse_analysis_samples,
                start_sample=self.sample_index,
                previous=self.previous_feature,
            )
        else:
            feature = extract_chunk_feature(
                rx,
                sample_rate=self.audio.sample_rate,
                tone_hz=self.audio.tone_hz,
                start_sample=self.sample_index,
                previous=self.previous_feature,
            )

        self.previous_feature = feature
        self.sample_index += int(tx.size)

        if self.mode == "blink":
            blink = self.blink_detector.update(feature)
            wave = _idle_wave_detection_result()
            primary = blink
        else:
            wave = self.wave_detector.update(feature.time_s, feature.motion_energy)
            blink = _idle_blink_detection_result(method=str(self.blink_config.method))
            primary = wave
        if primary.is_event:
            self.latest_event_id = int(primary.event_id)
        self.latest_feature = feature
        if self.writer is not None:
            self.writer.write_audio(rx)
            if correlation_frame is not None:
                feature.corr_frame_id = self.writer.write_correlation_frame(correlation_frame)
            if primary.is_event:
                event_time_s = primary.event_time_s if primary.event_time_s is not None else feature.time_s
                self.writer.write_event(
                    event_id=primary.event_id,
                    time_s=event_time_s,
                    motion_energy=feature.motion_energy,
                    threshold=primary.threshold,
                    label="blink_candidate" if self.mode == "blink" else "wave",
                    method=primary.method if self.mode == "blink" else _wave_method_name(feature.signal_mode),
                    score=primary.score if self.mode == "blink" else feature.motion_energy,
                )
            self.writer.write_feature(
                _feature_row(feature, primary, self.mode, self.latest_visual_state)
            )
            self.writer.flush()

        return {
            "feature": _feature_dict(feature),
            "wave": asdict(wave),
            "blink": asdict(blink),
        }

    def write_marker(self, label: str = "manual_marker", key: str = "m") -> Dict:
        if self.writer is None:
            raise RuntimeError("session recording is not enabled")
        if self.latest_feature is None:
            snapshot = {}
            time_s = 0.0
        else:
            snapshot = _feature_dict(self.latest_feature)
            time_s = float(snapshot["time_s"])
        event_id = self.latest_event_id if self.latest_event_id > 0 else None
        self.writer.write_manual_marker(
            time_s=time_s,
            label=str(label),
            key=str(key),
            feature_snapshot=snapshot,
            event_id=event_id,
        )
        self.manual_marker_count += 1
        self.writer.flush()
        return {
            "time_s": time_s,
            "label": str(label),
            "key": str(key),
            "event_id": event_id,
        }

    def start_session(self) -> Dict:
        _android_log("start_session begin")
        if not self.session_root:
            raise RuntimeError("session_root is not configured")
        if self.writer is not None and not self._closed:
            self.stop_session("restarted")
        prefix = "hp_blink" if self.mode == "blink" else "hp_wave"
        self.session_dir = create_session_dir(self.session_root, prefix=prefix)
        if self.android_stage_diagnostics:
            _write_stage(self.session_dir, "start_session begin")
        self.writer = SessionWriter(self.session_dir, self.audio.sample_rate)
        self.writer.open()
        self.writer.flush()
        if self.android_stage_diagnostics:
            _write_stage(self.session_dir, "writer opened")
        _android_log("start_session writer opened")
        self._closed = False
        self.visual_labeler = VisualBlinkLabeler(
            ear_threshold=float(self.visual_blink_config.ear_threshold),
            consecutive_frames=int(self.visual_blink_config.consecutive_frames),
        )
        self.visual_labeling_enabled = False
        self.visual_labeling_error = "not implemented on Android"
        self.latest_visual_blink_count = 0
        self.android_visual_labels_recorded = 0
        self.android_visual_backend = "android_ear_bridge"
        self.android_visual_runtime_enabled = False
        self._reset_runtime_state()
        if self.android_stage_diagnostics:
            _write_stage(self.session_dir, "runtime reset")
        _android_log("start_session runtime reset")
        if self.android_stage_diagnostics:
            _write_stage(self.session_dir, "complete")
        _android_log("start_session complete")
        return {"session_dir": str(self.session_dir)}

    def start_session_dir(self) -> str:
        return str(self.start_session()["session_dir"])

    def close(self, shutdown_reason: str = "closed") -> None:
        if self.writer is None or self._closed:
            return
        self.writer.write_metadata(self._metadata(shutdown_reason))
        self.writer.close()
        self._closed = True
        self.writer = None
        self.pending_tx_samples = None

    def stop_session(self, shutdown_reason: str = "closed") -> None:
        self.close(shutdown_reason)

    def _metadata(self, shutdown_reason: str) -> Dict:
        audio_md = asdict(self.audio)
        if audio_md.get("signal_mode") != "fmcw":
            audio_md["fmcw_emission"] = "cw_single"
        camera_md = asdict(self.camera_config)
        visual_blink_md = asdict(self.visual_blink_config)
        session_dir = "" if self.session_dir is None else str(self.session_dir)
        payload = {
            "config": {
                "audio": audio_md,
                "detector": asdict(self.detector_config),
                "blink": asdict(self.blink_config),
                "camera": camera_md,
                "visual_blink": visual_blink_md,
                "mode": self.mode,
                "session_root": self.session_root,
                "window_name": "Twinkle Android",
                "max_duration_s": self.max_duration_s,
            },
            "session_dir": session_dir,
            "android_session_export": {
                "session_dir": session_dir,
                "adb_pull_command": f'adb pull "{session_dir}" .' if session_dir else "",
            },
            "android_unsupported_source_options": {
                "no_camera": self.no_camera,
                "no_visual_labels": self.no_visual_labels,
                "input_device": self.input_device,
                "output_device": self.output_device,
                "camera_index": self.camera_config.index,
                "camera_backend": self.camera_config.backend,
                "camera_width": self.camera_config.width,
                "camera_height": self.camera_config.height,
                "camera_fps": self.camera_config.fps,
                "list_cameras": self.list_cameras,
                "camera_probe_count": self.camera_probe_count,
                "visual_ear_threshold": self.visual_blink_config.ear_threshold,
                "visual_consecutive_frames": self.visual_blink_config.consecutive_frames,
                "visual_min_detection_confidence": self.visual_blink_config.min_detection_confidence,
                "visual_min_tracking_confidence": self.visual_blink_config.min_tracking_confidence,
            },
            "platform": {
                "system": platform.system(),
                "release": platform.release(),
                "machine": platform.machine(),
                "python": platform.python_version(),
            },
            "audio_devices": {"input": "android AudioRecord", "output": "android AudioTrack"},
            "camera_enabled": False,
            "camera_open_seconds": None,
            "video_saved": False,
            "auto_event_count": self.latest_event_id,
            "manual_marker_count": self.manual_marker_count,
            "detector_mode": self.mode,
            "blink_method": self.blink_config.method if self.mode == "blink" else None,
            "visual_labeling_enabled": self.visual_labeling_enabled,
            "visual_labeling_error": self.visual_labeling_error,
            "visual_blink_count": self.latest_visual_blink_count,
            "android_visual_runtime": {
                "backend": self.android_visual_backend,
                "runtime_enabled": self.android_visual_runtime_enabled,
                "labels_recorded": self.android_visual_labels_recorded,
            },
            "shutdown_reason": shutdown_reason,
        }
        if self.writer is not None:
            sidecar = self.writer.correlation_sidecar_metadata()
            if sidecar is not None:
                payload["correlation_sidecar"] = sidecar
        return payload


def create_engine(**kwargs) -> AcousticEngine:
    return AcousticEngine(**kwargs)


def _choice(name: str, value, allowed: tuple[str, ...]) -> str:
    resolved = str(value)
    if resolved not in allowed:
        raise ValueError(f"{name} must be one of: {', '.join(allowed)}")
    return resolved


def _idle_wave_detection_result() -> DetectionResult:
    return DetectionResult(
        is_event=False,
        event_id=0,
        threshold=0.0,
        baseline=0.0,
        mad=0.0,
    )


def _idle_blink_detection_result(method: str) -> BlinkDetectionResult:
    return BlinkDetectionResult(
        is_event=False,
        event_id=0,
        method=method,
        score=0.0,
        threshold=0.0,
        baseline=0.0,
        mad=0.0,
    )


def _wave_method_name(signal_mode: str) -> str:
    if signal_mode == "fmcw":
        return "fmcw_wave"
    if signal_mode == "uao_pulse":
        return "uao_pulse_wave"
    return "wave"


def _flat_xy_to_points(flat_landmark_xy) -> list[tuple[float, float]]:
    values = list(flat_landmark_xy)
    if len(values) % 2 != 0:
        raise ValueError("flat_landmark_xy must contain x/y pairs")
    return [
        (float(values[index]), float(values[index + 1]))
        for index in range(0, len(values), 2)
    ]


def _int_tuple(value) -> tuple:
    if value is None:
        return ()
    if isinstance(value, str):
        tokens = [token.strip() for token in value.split(",")]
        return tuple(parsed for token in tokens if token for parsed in [int(token)] if parsed > 0)
    return tuple(parsed for item in value for parsed in [int(item)] if parsed > 0)


def _optional_device_index(value) -> Optional[int]:
    if value is None:
        return None
    parsed = int(value)
    return None if parsed < 0 else parsed


def _feature_dict(feature) -> Dict:
    return {
        "time_s": float(feature.time_s),
        "sample_index": int(feature.sample_index),
        "i": float(feature.i_value),
        "q": float(feature.q_value),
        "amplitude": float(feature.amplitude),
        "amplitude_delta": float(feature.amplitude_delta),
        "phase": float(feature.phase),
        "phase_delta": float(feature.phase_delta),
        "motion_energy": float(feature.motion_energy),
        "rms": float(feature.rms),
        "peak_abs": float(feature.peak_abs),
        "signal_mode": str(feature.signal_mode),
        "range_bin": feature.range_bin,
        "range_distance_m": feature.range_distance_m,
        "phase_pair_delta": feature.phase_pair_delta,
        "phase_pair_vote_ratio": feature.phase_pair_vote_ratio,
        "phase_pair_consistency": feature.phase_pair_consistency,
        "phase_pair_candidate_count": feature.phase_pair_candidate_count,
        "range_spread_bins": feature.range_spread_bins,
        "range_spread_ratio": feature.range_spread_ratio,
        "range_dominance_ratio": feature.range_dominance_ratio,
        "corr_frame_id": feature.corr_frame_id,
        "corr_peak_lag": feature.corr_peak_lag,
        "corr_peak_distance_m": feature.corr_peak_distance_m,
        "corr_peak_value": feature.corr_peak_value,
        "corr_peak_prominence": feature.corr_peak_prominence,
        "corr_near_energy": feature.corr_near_energy,
    }


def _feature_row(feature, detection, mode: str, visual_state=None) -> Dict:
    row = {field: "" for field in FEATURE_FIELDS}
    if visual_state is None:
        visual_face_present = None
        visual_left_ear = None
        visual_right_ear = None
        visual_mean_ear = None
        visual_is_closed = None
        visual_blink_event = None
        visual_blink_count = None
    else:
        visual_face_present = getattr(visual_state, "face_present", None)
        visual_left_ear = getattr(visual_state, "left_ear", None)
        visual_right_ear = getattr(visual_state, "right_ear", None)
        visual_mean_ear = getattr(visual_state, "mean_ear", None)
        visual_is_closed = getattr(visual_state, "is_closed", None)
        visual_blink_event = getattr(visual_state, "is_blink_event", None)
        visual_blink_count = getattr(visual_state, "blink_count", None)
    row.update(
        {
            "time_s": f"{feature.time_s:.6f}",
            "sample_index": int(feature.sample_index),
            "i": f"{feature.i_value:.9f}",
            "q": f"{feature.q_value:.9f}",
            "amplitude": f"{feature.amplitude:.9f}",
            "amplitude_delta": f"{feature.amplitude_delta:.9f}",
            "phase": f"{feature.phase:.9f}",
            "phase_delta": f"{feature.phase_delta:.9f}",
            "phase_pair_delta": _format_metric(feature.phase_pair_delta),
            "phase_pair_vote_ratio": _format_metric(feature.phase_pair_vote_ratio),
            "phase_pair_consistency": _format_metric(feature.phase_pair_consistency),
            "phase_pair_candidate_count": (
                "" if feature.phase_pair_candidate_count is None else int(feature.phase_pair_candidate_count)
            ),
            "phase_pair_deltas": _format_metric_tuple(feature.phase_pair_deltas),
            "motion_energy": f"{feature.motion_energy:.9f}",
            "rms": f"{feature.rms:.9f}",
            "peak_abs": f"{feature.peak_abs:.9f}",
            "baseline": f"{detection.baseline:.9f}",
            "mad": f"{detection.mad:.9f}",
            "threshold": f"{detection.threshold:.9f}",
            "detector_method": detection.method if mode == "blink" else _wave_method_name(feature.signal_mode),
            "blink_score": f"{detection.score:.9f}" if mode == "blink" else "",
            "blink_threshold": f"{detection.threshold:.9f}" if mode == "blink" else "",
            "blink_baseline": f"{detection.baseline:.9f}" if mode == "blink" else "",
            "blink_mad": f"{detection.mad:.9f}" if mode == "blink" else "",
            "signal_mode": feature.signal_mode,
            "range_bin": "" if feature.range_bin is None else feature.range_bin,
            "range_distance_m": _format_metric(feature.range_distance_m),
            "range_spread_bins": "" if feature.range_spread_bins is None else int(feature.range_spread_bins),
            "range_spread_ratio": _format_metric(feature.range_spread_ratio),
            "range_dominance_ratio": _format_metric(feature.range_dominance_ratio),
            "corr_frame_id": "" if feature.corr_frame_id is None else int(feature.corr_frame_id),
            "corr_peak_lag": "" if feature.corr_peak_lag is None else int(feature.corr_peak_lag),
            "corr_peak_distance_m": _format_metric(feature.corr_peak_distance_m),
            "corr_peak_value": _format_metric(feature.corr_peak_value),
            "corr_peak_prominence": _format_metric(feature.corr_peak_prominence),
            "corr_near_energy": _format_metric(feature.corr_near_energy),
            "visual_face_present": _format_bool_metric(visual_face_present),
            "visual_left_ear": _format_metric(visual_left_ear),
            "visual_right_ear": _format_metric(visual_right_ear),
            "visual_mean_ear": _format_metric(visual_mean_ear),
            "visual_is_closed": _format_bool_metric(visual_is_closed),
            "visual_blink_event": _format_bool_metric(visual_blink_event),
            "visual_blink_count": "" if visual_blink_count is None else visual_blink_count,
            "is_event": int(detection.is_event),
            "event_id": detection.event_id,
        }
    )
    metrics = getattr(detection, "metrics", {}) or {}
    row.update(
        {
            "blinklistener_viewing_amplitude": _format_metric(metrics.get("viewing_amplitude")),
            "blinklistener_viewing_range": _format_metric(metrics.get("viewing_range")),
            "blinklistener_raw_viewing_score": _format_metric(metrics.get("raw_viewing_score")),
            "blinklistener_relative_viewing_score": _format_metric(metrics.get("relative_viewing_score")),
            "blinklistener_fmcw_impulse_score": _format_metric(metrics.get("fmcw_impulse_score")),
            "blinklistener_center_i": _format_metric(metrics.get("center_i")),
            "blinklistener_center_q": _format_metric(metrics.get("center_q")),
            "twinkle_phase_pair_delta": _format_metric(metrics.get("phase_pair_delta")),
            "twinkle_trajectory_span": _format_metric(metrics.get("trajectory_span")),
            "twinkle_trajectory_rms": _format_metric(metrics.get("acceleration_rms", metrics.get("trajectory_rms"))),
            "twinkle_peak_score": _format_metric(metrics.get("twinkle_peak_score")),
            "twinkle_peak_threshold": _format_metric(metrics.get("twinkle_peak_threshold")),
            "twinkle_peak_motion_energy": _format_metric(metrics.get("twinkle_peak_motion_energy")),
            "twinkle_peak_sign_changes": _format_metric(metrics.get("twinkle_peak_sign_changes")),
            "twinkle_peak_trajectory_span": _format_metric(metrics.get("twinkle_peak_trajectory_span")),
            "twinkle_candidate_local_peak": _format_metric(metrics.get("twinkle_candidate_local_peak")),
            "twinkle_candidate_rising_edge": _format_metric(metrics.get("twinkle_candidate_rising_edge")),
            "twinkle_large_motion_suppressed": _format_metric(metrics.get("twinkle_large_motion_suppressed")),
            "twinkle_fmcw_morphology_ok": _format_metric(metrics.get("twinkle_fmcw_morphology_ok")),
            "twinkle_fmcw_range_bin": _format_metric(metrics.get("twinkle_fmcw_range_bin")),
            "twinkle_fmcw_phase_score": _format_metric(metrics.get("twinkle_fmcw_phase_score")),
            "twinkle_fmcw_amplitude_ok": _format_metric(metrics.get("twinkle_fmcw_amplitude_ok")),
            "twinkle_fmcw_amplitude_stable": _format_metric(metrics.get("twinkle_fmcw_amplitude_stable")),
            "twinkle_fmcw_amplitude_delta_ratio": _format_metric(
                metrics.get("twinkle_fmcw_amplitude_delta_ratio")
            ),
            "twinkle_effective_refractory_s": _format_metric(metrics.get("twinkle_effective_refractory_s")),
            "motion_amplitude_impulse": _format_metric(metrics.get("motion_amplitude_impulse")),
            "motion_phase_pair_impulse": _format_metric(metrics.get("motion_phase_pair_impulse")),
            "shape_local_edge_mag": _format_metric(metrics.get("shape_local_edge_mag")),
            "shape_local_edge_len": _format_metric(metrics.get("shape_local_edge_len")),
            "shape_local_center_time_s": _format_metric(metrics.get("shape_local_center_time_s")),
            "shape_local_rebound": _format_metric(metrics.get("shape_local_rebound")),
            "shape_local_active": _format_metric(metrics.get("shape_local_active")),
            "pulse_score": _format_metric(metrics.get("pulse_score")),
            "pulse_amp_impulse": _format_metric(metrics.get("pulse_amp_impulse")),
            "pulse_phase_impulse": _format_metric(metrics.get("pulse_phase_impulse")),
            "pulse_phase_smoothness": _format_metric(metrics.get("pulse_phase_smoothness")),
            "pulse_consistency": _format_metric(metrics.get("pulse_consistency")),
            "pulse_range_spread": _format_metric(metrics.get("pulse_range_spread")),
            "pulse_motion": _format_metric(metrics.get("pulse_motion")),
            "pulse_quality": _format_metric(metrics.get("pulse_quality")),
            "bump_candidate_raw": _format_metric(metrics.get("bump_candidate_raw")),
            "bump_prominence": _format_metric(metrics.get("bump_prominence")),
            "bump_return_ratio": _format_metric(metrics.get("bump_return_ratio")),
            "bump_source_diversity": _format_metric(metrics.get("bump_source_diversity")),
            "bump_periodic_clock_suppressed": _format_metric(metrics.get("bump_periodic_clock_suppressed")),
            "highrecall_source": _format_metric(metrics.get("highrecall_source")),
            "highrecall_weak_raw": _format_metric(metrics.get("highrecall_weak_raw")),
            "highrecall_weak_prominence": _format_metric(metrics.get("highrecall_weak_prominence")),
            "highrecall_weak_source_count": _format_metric(metrics.get("highrecall_weak_source_count")),
            "highrecall_event_count": _format_metric(metrics.get("highrecall_event_count")),
            "hybridpulse_support": _format_metric(metrics.get("hybridpulse_support")),
            "hybridpulse_event_count": _format_metric(metrics.get("hybridpulse_event_count")),
        }
    )
    return row


def _format_metric(value) -> str:
    if value is None:
        return ""
    return f"{float(value):.9f}"


def _format_metric_tuple(values) -> str:
    if not values:
        return ""
    return ";".join(f"{float(value):.9f}" for value in values)


def _format_bool_metric(value) -> str:
    if value is None:
        return ""
    return "1" if bool(value) else "0"


def _float_to_pcm16_bytes(values: np.ndarray) -> bytes:
    clipped = np.clip(np.asarray(values, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm = np.rint(clipped * 32767.0).astype("<i2")
    return pcm.tobytes()


def _pcm16_bytes_to_float(data, byte_count: Optional[int] = None) -> np.ndarray:
    if isinstance(data, (bytes, bytearray, memoryview)):
        raw = bytes(data)
    else:
        raw = bytes((int(value) & 0xFF for value in data))
    if byte_count is not None:
        raw = raw[: int(byte_count)]
    if len(raw) % 2:
        raw = raw[:-1]
    return (np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0).reshape(-1)
