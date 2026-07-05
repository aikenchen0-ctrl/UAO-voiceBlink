from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest


PYTHON_ROOT = Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"
sys.path.insert(0, str(PYTHON_ROOT))

from android_bridge import create_engine
from hp_acoustic_wave.dsp import extract_uao_pulse_chunk_feature, generate_uao_pulse


def test_uao_pulse_uses_windowed_chirp_and_silent_interval():
    pulse = generate_uao_pulse(
        frame_samples=2000,
        sample_rate=48000,
        freq_low=17000.0,
        freq_high=23000.0,
        chirp_samples=480,
        start_sample=0,
        amplitude=0.8,
    )

    assert pulse.shape == (2000,)
    assert pulse.dtype == np.float32
    assert abs(float(pulse[0])) < 1e-6
    assert np.max(np.abs(pulse[:480])) > 0.25
    assert np.max(np.abs(pulse[480:])) == pytest.approx(0.0)


def test_uao_correlation_envelope_peaks_at_echo_delay():
    tx = generate_uao_pulse(
        frame_samples=2000,
        sample_rate=48000,
        freq_low=17000.0,
        freq_high=23000.0,
        chirp_samples=480,
        start_sample=0,
        amplitude=0.8,
    )
    delay_samples = 96
    rx = 0.2 * tx.copy()
    rx[delay_samples : delay_samples + 480] += 0.7 * tx[:480]

    feature, frame = extract_uao_pulse_chunk_feature(
        samples=rx,
        tx_samples=tx,
        sample_rate=48000,
        freq_low=17000.0,
        freq_high=23000.0,
        chirp_samples=480,
        analysis_samples=1040,
        start_sample=0,
        previous=None,
    )

    expected_distance = 343.0 * delay_samples / (2.0 * 48000.0)
    assert frame.envelope.shape == (561,)
    assert frame.range_m.shape == (561,)
    assert feature.signal_mode == "uao_pulse"
    assert feature.corr_peak_lag == pytest.approx(delay_samples, abs=1)
    assert feature.corr_peak_distance_m == pytest.approx(expected_distance, abs=0.01)
    assert frame.envelope[int(feature.corr_peak_lag)] == pytest.approx(feature.corr_peak_value)


def test_uao_pulse_session_writes_model_ready_correlation_sidecar(tmp_path):
    engine = create_engine(
        mode="blink",
        signal_mode="uao_pulse",
        session_root=str(tmp_path),
        auto_start_session=True,
    )
    tx = np.asarray(engine.next_tx_chunk(), dtype=np.float32)
    result = engine.process_rx_chunk(tx, tx)
    session_dir = Path(engine.session_dir)
    engine.close("uao_format_test")

    sidecar = session_dir / "correlation_frames.npz"
    assert sidecar.exists()
    with np.load(sidecar) as data:
        assert data["envelopes"].shape == (1, 561)
        assert data["times_s"].shape == (1,)
        assert data["sample_indices"].tolist() == [0]
        assert data["range_m"].shape == (561,)
        assert data["template"].shape == (480,)
        sidecar_metadata = json.loads(str(data["metadata_json"]))
    assert sidecar_metadata["format_version"] == 1
    assert sidecar_metadata["source_paper"] == "UAO"
    assert sidecar_metadata["purpose"] == "blink_ai_raw_correlation_map"

    with (session_dir / "features.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["signal_mode"] == "uao_pulse"
    assert rows[0]["corr_frame_id"] == "0"
    assert rows[0]["corr_peak_lag"] != ""
    assert rows[0]["corr_peak_distance_m"] != ""
    assert rows[0]["corr_peak_value"] != ""
    assert result["feature"]["corr_frame_id"] == 0

    with (session_dir / "metadata.json").open(encoding="utf-8") as handle:
        metadata = json.load(handle)
    audio = metadata["config"]["audio"]
    assert audio["signal_mode"] == "uao_pulse"
    assert audio["uao_pulse_chirp_samples"] == 480
    assert audio["uao_pulse_interval_samples"] == 2000
    assert metadata["correlation_sidecar"]["path"] == "correlation_frames.npz"
