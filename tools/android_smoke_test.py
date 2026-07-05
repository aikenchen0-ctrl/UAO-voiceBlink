from __future__ import annotations

import argparse
import array
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple


PACKAGE = "com.twinkle.android"
ACTIVITY = f"{PACKAGE}/.MainActivity"
DEFAULT_DEVICE_SESSION_ROOT = f"/sdcard/Android/data/{PACKAGE}/files/sessions"


ROOT = Path(__file__).resolve().parents[1]


def parse_extra(value: str) -> Tuple[str, str]:
    if "=" not in value:
        raise ValueError("extra must use KEY=VALUE")
    key, raw = value.split("=", 1)
    key = key.strip()
    if not key:
        raise ValueError("extra must use KEY=VALUE")
    return key, raw


def string_extra(value: str) -> Tuple[str, str, str]:
    key, raw = parse_extra(value)
    return "--es", key, raw


def integer_extra(value: str) -> Tuple[str, str, str]:
    key, raw = parse_extra(value)
    int(raw)
    return "--ei", key, raw


def floating_extra(value: str) -> Tuple[str, str, str]:
    key, raw = parse_extra(value)
    float(raw)
    return "--ef", key, raw


def boolean_extra(value: str) -> Tuple[str, str, str]:
    key, raw = parse_extra(value)
    normalized = raw.strip().lower()
    if normalized not in ("true", "false"):
        raise ValueError("boolean extra value must be true or false")
    return "--ez", key, normalized


def build_smoke_commands(
    apk: Path,
    mode: str = "wave",
    signal_mode: str = "uao_pulse",
    duration_s: float = 3.0,
    session_root: Path | None = None,
    extra: Iterable[str] = (),
    int_extra: Iterable[str] = (),
    float_extra: Iterable[str] = (),
    bool_extra: Iterable[str] = (),
    android_stage_diagnostics: bool = False,
    adb: str = "adb",
) -> List[List[str]]:
    extras = [
        ("--es", "mode", mode),
        ("--es", "signal-mode", signal_mode),
        ("--ef", "duration", str(float(duration_s))),
        ("--ez", "auto-start", "true"),
    ]
    if session_root is not None:
        extras.append(("--es", "session-root", str(session_root)))
    if android_stage_diagnostics:
        extras.append(("--ez", "android-stage-diagnostics", "true"))
    extras.extend(string_extra(item) for item in extra)
    extras.extend(integer_extra(item) for item in int_extra)
    extras.extend(floating_extra(item) for item in float_extra)
    extras.extend(boolean_extra(item) for item in bool_extra)

    start = [adb, "shell", "am", "start", "-S", "-f", "0x10008000", "-n", ACTIVITY]
    for flag, key, value in extras:
        start.extend([flag, key, value])

    return [
        [adb, "shell", "am", "force-stop", PACKAGE],
        [adb, "install", "-r", str(apk)],
        [adb, "shell", "pm", "clear-permission-flags", PACKAGE, "android.permission.CAMERA", "user-set", "user-fixed"],
        [adb, "shell", "pm", "grant", PACKAGE, "android.permission.RECORD_AUDIO"],
        [adb, "shell", "pm", "grant", PACKAGE, "android.permission.CAMERA"],
        [adb, "shell", "appops", "set", PACKAGE, "RECORD_AUDIO", "allow"],
        [adb, "shell", "appops", "set", PACKAGE, "CAMERA", "allow"],
        [adb, "shell", "am", "force-stop", PACKAGE],
        start,
    ]


def build_latest_session_command(
    device_session_root: str = DEFAULT_DEVICE_SESSION_ROOT,
    adb: str = "adb",
) -> List[str]:
    return [
        adb,
        "shell",
        f"ls -td {device_session_root}/hp_* 2>/dev/null | head -n 1",
    ]


def build_pull_command(device_session_dir: str, local_output: Path, adb: str = "adb") -> List[str]:
    return [adb, "pull", device_session_dir, str(local_output)]


def prepare_pull_output(local_output: Path, device_session_dir: str) -> Path:
    local_output.mkdir(parents=True, exist_ok=True)
    return local_output / Path(device_session_dir).name


def validate_pulled_session(
    session_dir: Path,
    require_android_camera: bool = False,
    require_android_visual: bool = False,
    expected_android_camera_index: int | None = None,
    expected_android_camera_fps: float | None = None,
) -> None:
    required_files = (
        "audio.wav",
        "features.csv",
        "events.csv",
        "manual_markers.csv",
        "visual_labels.csv",
        "metadata.json",
    )
    errors = []
    for name in required_files:
        path = session_dir / name
        if not path.exists():
            errors.append(f"missing {name}")
            continue
        if name in ("audio.wav", "features.csv") and path.stat().st_size == 0:
            errors.append(f"{name} is empty")
    if require_android_camera:
        camera_path = session_dir / "camera.mp4"
        if not camera_path.exists():
            errors.append("missing camera.mp4")
        elif camera_path.stat().st_size == 0:
            errors.append("camera.mp4 is empty")
    audio_path = session_dir / "audio.wav"
    if audio_path.exists() and audio_path.stat().st_size > 0:
        try:
            with wave.open(str(audio_path), "rb") as wav:
                if wav.getnframes() <= 0:
                    errors.append("audio.wav has no frames")
                else:
                    frames = wav.readframes(wav.getnframes())
                    samples = array.array("h")
                    samples.frombytes(frames)
                    if sys.byteorder != "little":
                        samples.byteswap()
                    if samples and all(sample == 0 for sample in samples):
                        errors.append("audio.wav contains only zero samples")
        except wave.Error as exc:
            errors.append(f"audio.wav is invalid: {exc}")
    features_path = session_dir / "features.csv"
    if features_path.exists() and features_path.stat().st_size > 0:
        with features_path.open(newline="", encoding="utf-8") as handle:
            if not any(True for _ in csv.DictReader(handle)):
                errors.append("features.csv has no data rows")
    events_path = session_dir / "events.csv"
    event_rows = []
    if events_path.exists() and events_path.stat().st_size > 0:
        with events_path.open(newline="", encoding="utf-8") as handle:
            event_rows = list(csv.DictReader(handle))
    visual_labels_path = session_dir / "visual_labels.csv"
    visual_rows = []
    if visual_labels_path.exists() and visual_labels_path.stat().st_size > 0:
        with visual_labels_path.open(newline="", encoding="utf-8") as handle:
            visual_rows = list(csv.DictReader(handle))
    metadata_path = session_dir / "metadata.json"
    metadata = None
    if metadata_path.exists() and metadata_path.stat().st_size > 0:
        try:
            with metadata_path.open(encoding="utf-8") as handle:
                metadata = json.load(handle)
        except json.JSONDecodeError as exc:
            errors.append(f"metadata.json is invalid: {exc}")
        else:
            shutdown_reason = str(metadata.get("shutdown_reason", ""))
            if shutdown_reason.startswith("audio_loop_error"):
                errors.append(f"shutdown_reason is audio_loop_error: {shutdown_reason}")
            android_audio = metadata.get("android_audio_runtime")
            if not isinstance(android_audio, dict):
                errors.append("android_audio_runtime is missing")
            else:
                if android_audio.get("input_backend") != "AudioRecord":
                    errors.append(
                        "android_audio_runtime.input_backend is not AudioRecord: "
                        f"{android_audio.get('input_backend')}"
                    )
                if android_audio.get("output_backend") != "AudioTrack":
                    errors.append(
                        "android_audio_runtime.output_backend is not AudioTrack: "
                        f"{android_audio.get('output_backend')}"
                    )
                if not android_audio.get("input_source"):
                    errors.append("android_audio_runtime.input_source is missing")
                if android_audio.get("sample_rate") is None:
                    errors.append("android_audio_runtime.sample_rate is missing")
                if android_audio.get("chunk_size") is None:
                    errors.append("android_audio_runtime.chunk_size is missing")
            if require_android_camera:
                if metadata.get("camera_enabled") is not True:
                    errors.append("camera_enabled is not true")
                if metadata.get("video_saved") is not True:
                    errors.append("video_saved is not true")
                android_camera = metadata.get("android_camera_runtime")
                if not isinstance(android_camera, dict):
                    errors.append("android_camera_runtime is missing")
                else:
                    if android_camera.get("enabled") is not True:
                        errors.append("android_camera_runtime.enabled is not true")
                    if android_camera.get("backend") != "CameraX":
                        errors.append(f"android_camera_runtime.backend is not CameraX: {android_camera.get('backend')}")
                    if android_camera.get("video_saved") is not True:
                        errors.append(
                            "android_camera_runtime.video_saved "
                            f"expected True, got {android_camera.get('video_saved')}"
                        )
                    if not android_camera.get("selected_camera_id"):
                        errors.append("android_camera_runtime.selected_camera_id is missing")
                    if require_android_visual:
                        if metadata.get("visual_labeling_enabled") is not True:
                            errors.append("visual_labeling_enabled is not true")
                        if metadata.get("visual_labeling_error") not in (None, ""):
                            errors.append(f"visual_labeling_error is set: {metadata.get('visual_labeling_error')}")
                        if android_camera.get("frame_analysis_enabled") is not True:
                            errors.append("android_camera_runtime.frame_analysis_enabled is not true")
                        if android_camera.get("landmark_provider") != "MLKitFaceMesh":
                            errors.append(
                                "android_camera_runtime.landmark_provider is not MLKitFaceMesh: "
                                f"{android_camera.get('landmark_provider')}"
                            )
                        if android_camera.get("visual_labels_source") != "record_android_visual_landmarks":
                            errors.append(
                                "android_camera_runtime.visual_labels_source is not record_android_visual_landmarks: "
                                f"{android_camera.get('visual_labels_source')}"
                            )
                        camera_visual_count = android_camera.get("visual_labels_recorded")
                        if camera_visual_count is None:
                            errors.append("android_camera_runtime.visual_labels_recorded is missing")
                        elif int(camera_visual_count) != len(visual_rows):
                            errors.append(
                                f"visual_labels.csv row count expected {camera_visual_count}, got {len(visual_rows)}"
                            )
                        frames_analyzed = android_camera.get("face_mesh_frames_analyzed")
                        if frames_analyzed is None:
                            errors.append("android_camera_runtime.face_mesh_frames_analyzed is missing")
                        elif int(frames_analyzed) < len(visual_rows):
                            errors.append(
                                "android_camera_runtime.face_mesh_frames_analyzed "
                                f"{frames_analyzed} is less than visual label rows {len(visual_rows)}"
                            )
                        android_visual = metadata.get("android_visual_runtime")
                        if not isinstance(android_visual, dict):
                            errors.append("android_visual_runtime is missing")
                        else:
                            if android_visual.get("runtime_enabled") is not True:
                                errors.append("android_visual_runtime.runtime_enabled is not true")
                            if int(android_visual.get("labels_recorded", -1)) != len(visual_rows):
                                errors.append(
                                    "android_visual_runtime.labels_recorded "
                                    f"expected {len(visual_rows)}, got {android_visual.get('labels_recorded')}"
                                )
                        if not visual_rows:
                            errors.append("visual_labels.csv has no data rows")
                        else:
                            try:
                                first_visual_time = float(visual_rows[0]["time_s"])
                                last_visual_time = float(visual_rows[-1]["time_s"])
                                last_visual_blink_count = int(visual_rows[-1]["blink_count"])
                            except (KeyError, ValueError) as exc:
                                errors.append(f"visual_labels.csv required numeric field is invalid: {exc}")
                            else:
                                if first_visual_time < 0.0:
                                    errors.append(f"visual_labels.csv first time_s is negative: {first_visual_time}")
                                if last_visual_time < first_visual_time:
                                    errors.append(
                                        "visual_labels.csv time_s is not monotonic at endpoints: "
                                        f"{first_visual_time} -> {last_visual_time}"
                                    )
                                metadata_visual_blink_count = metadata.get("visual_blink_count")
                                if int(metadata_visual_blink_count) != last_visual_blink_count:
                                    errors.append(
                                        "visual_blink_count "
                                        f"expected {last_visual_blink_count}, got {metadata_visual_blink_count}"
                                    )
                                visual_blink_events = sum(
                                    1 for row in visual_rows if int(row.get("is_blink_event", "0")) == 1
                                )
                                event_visual_blinks = sum(
                                    1 for row in event_rows if row.get("label") == "visual_blink"
                                )
                                if event_visual_blinks != visual_blink_events:
                                    errors.append(
                                        "events.csv visual_blink row count "
                                        f"expected {visual_blink_events}, got {event_visual_blinks}"
                                    )
                    if expected_android_camera_index is not None:
                        actual_index = android_camera.get("requested_index")
                        if actual_index != expected_android_camera_index:
                            errors.append(
                                "android_camera_runtime.requested_index "
                                f"expected {expected_android_camera_index}, got {actual_index}"
                            )
                    if expected_android_camera_fps is not None:
                        actual_fps = android_camera.get("requested_fps")
                        if float(actual_fps) != float(expected_android_camera_fps):
                            errors.append(
                                "android_camera_runtime.requested_fps "
                                f"expected {expected_android_camera_fps}, got {actual_fps}"
                            )
    if errors:
        raise RuntimeError(f"pulled Android session is incomplete: {session_dir}\n" + "\n".join(errors))


def build_replay_commands(
    source_root: Path,
    session_dir: Path,
    sources: Iterable[str] = ("features", "audio", "events"),
    truth: str = "manual",
) -> List[List[str]]:
    return [
        [
            sys.executable,
            str(Path(source_root) / "benchmark_hp_blink.py"),
            "--session",
            str(session_dir),
            "--source",
            str(source),
            "--truth",
            str(truth),
        ]
        for source in sources
    ]


def run_commands(commands: Sequence[Sequence[str]]) -> None:
    for command in commands:
        subprocess.run(list(command), check=True)


def resolve_adb(project_root: Path = ROOT) -> str:
    sdk_dir = _android_sdk_dir(project_root)
    if sdk_dir is not None:
        adb = sdk_dir / "platform-tools" / _adb_executable_name()
        if adb.exists():
            return str(adb)
    found = shutil.which("adb")
    return found if found is not None else "adb"


def _android_sdk_dir(project_root: Path) -> Path | None:
    for name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(name)
        if value:
            return Path(value)
    local_properties = Path(project_root) / "local.properties"
    if not local_properties.exists():
        return None
    for line in local_properties.read_text(encoding="utf-8").splitlines():
        if line.startswith("sdk.dir="):
            return Path(_unescape_local_property(line.split("=", 1)[1].strip()))
    return None


def _unescape_local_property(value: str) -> str:
    return value.replace("\\:", ":").replace("\\\\", "\\")


def _adb_executable_name() -> str:
    return "adb.exe" if os.name == "nt" else "adb"


def replay_environment(source_root: Path) -> dict[str, str]:
    env = dict(os.environ)
    package_parent = Path(tempfile.mkdtemp(prefix="twinkle-replay-"))
    package_dir = package_parent / "hp_acoustic_wave"
    package_dir.mkdir()
    package_dir.joinpath("__init__.py").write_text(
        "from pathlib import Path\n"
        f"__path__ = [str(Path({str(Path(source_root).resolve())!r}))]\n",
        encoding="utf-8",
    )
    existing_pythonpath = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(package_parent)
        if not existing_pythonpath
        else str(package_parent) + os.pathsep + existing_pythonpath
    )
    return env


def latest_session(device_session_root: str = DEFAULT_DEVICE_SESSION_ROOT, adb: str = "adb") -> str:
    completed = subprocess.run(
        build_latest_session_command(device_session_root, adb=adb),
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def validate_new_latest_session(before: str, after: str) -> None:
    if not after:
        raise RuntimeError("no hp_* session found after Android smoke run")
    if before and after == before:
        raise RuntimeError(f"Android smoke run did not create a new session: {after}")


def validate_list_cameras_run(logcat: str, before: str, after: str) -> None:
    errors = []
    if "camera probe" not in logcat:
        errors.append("logcat did not contain camera probe output")
    if "startDetection" in logcat:
        errors.append("list-cameras run entered detection flow: startDetection")
    if "session started" in logcat:
        errors.append("list-cameras run entered detection flow: session started")
    if before != after:
        errors.append(f"list-cameras run created a session: before={before}, after={after}")
    if errors:
        raise RuntimeError("invalid Android list-cameras smoke run:\n" + "\n".join(errors))


def clear_logcat(adb: str = "adb") -> None:
    subprocess.run([adb, "logcat", "-c"], check=True)


def read_logcat(adb: str = "adb") -> str:
    completed = subprocess.run(
        [adb, "logcat", "-d"],
        check=True,
        capture_output=True,
        text=True,
        errors="replace",
    )
    return completed.stdout


def bool_extra_enabled(items: Iterable[str], key: str) -> bool:
    aliases = {key, key.replace("-", "_")}
    for item in items:
        extra_key, raw = parse_extra(item)
        if extra_key in aliases and raw.strip().lower() == "true":
            return True
    return False


def int_extra_value(items: Iterable[str], key: str) -> int | None:
    aliases = {key, key.replace("-", "_")}
    for item in items:
        extra_key, raw = parse_extra(item)
        if extra_key in aliases:
            return int(raw)
    return None


def float_extra_value(items: Iterable[str], key: str) -> float | None:
    aliases = {key, key.replace("-", "_")}
    for item in items:
        extra_key, raw = parse_extra(item)
        if extra_key in aliases:
            return float(raw)
    return None


def permission_allow_tap_target(xml: str | bytes | None) -> tuple[int, int] | None:
    if xml is None:
        return None
    if isinstance(xml, bytes):
        xml = xml.decode("utf-8", errors="replace")
    allow_text_priority = (
        "仅在使用中允许",
        "While using the app",
        "本次使用允许",
        "Only this time",
        "允许",
        "Allow",
    )
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    candidates: list[tuple[int, tuple[int, int]]] = []
    for node in root.iter("node"):
        text = node.attrib.get("text", "")
        if not text:
            continue
        try:
            priority = allow_text_priority.index(text)
        except ValueError:
            continue
        tap_target = _tap_center_from_bounds(node.attrib.get("bounds", ""))
        if tap_target is not None:
            candidates.append((priority, tap_target))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def _tap_center_from_bounds(bounds: str) -> tuple[int, int] | None:
    if not bounds.startswith("[") or "][" not in bounds or not bounds.endswith("]"):
        return None
    try:
        first, second = bounds[1:-1].split("][", 1)
        left, top = (int(part) for part in first.split(",", 1))
        right, bottom = (int(part) for part in second.split(",", 1))
    except ValueError:
        return None
    return (left + right) // 2, (top + bottom) // 2


def grant_runtime_permission_dialog(adb: str = "adb", timeout_s: float = 5.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        subprocess.run(
            [adb, "shell", "uiautomator", "dump", "/sdcard/window.xml"],
            check=False,
            capture_output=True,
            text=True,
        )
        completed = subprocess.run(
            [adb, "shell", "cat", "/sdcard/window.xml"],
            check=False,
            capture_output=True,
        )
        tap_target = permission_allow_tap_target(completed.stdout)
        if tap_target is not None:
            x, y = tap_target
            subprocess.run([adb, "shell", "input", "tap", str(x), str(y)], check=True)
            return True
        time.sleep(0.25)
    return False


def run_replay_commands(
    source_root: Path,
    session_dir: Path,
    sources: Iterable[str] = ("features", "audio", "events"),
    truth: str = "manual",
) -> None:
    env = replay_environment(source_root)
    for command in build_replay_commands(source_root, session_dir, sources, truth):
        subprocess.run(list(command), check=True, env=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install and auto-start the Twinkle Android smoke test.")
    parser.add_argument("--apk", type=Path, default=Path("app/build/outputs/apk/debug/app-debug.apk"))
    parser.add_argument("--mode", choices=["wave", "blink"], default="wave")
    parser.add_argument("--signal-mode", choices=["tone", "fmcw", "uao_pulse"], default="uao_pulse")
    parser.add_argument("--duration", type=float, default=3.0)
    parser.add_argument("--session-root", type=Path, default=None)
    parser.add_argument("--extra", action="append", default=[], help="Additional source-style Intent extra as KEY=VALUE")
    parser.add_argument("--int-extra", action="append", default=[], help="Additional integer Intent extra as KEY=VALUE")
    parser.add_argument("--float-extra", action="append", default=[], help="Additional float Intent extra as KEY=VALUE")
    parser.add_argument("--bool-extra", action="append", default=[], help="Additional boolean Intent extra as KEY=true|false")
    parser.add_argument("--android-stage-diagnostics", action="store_true", help="Write Android bridge stage diagnostics")
    parser.add_argument("--logcat-seconds", type=float, default=0.0)
    parser.add_argument("--wait-seconds", type=float, default=0.0)
    parser.add_argument("--pull-latest", action="store_true", help="Pull the newest hp_* session after the run")
    parser.add_argument("--device-session-root", default=DEFAULT_DEVICE_SESSION_ROOT)
    parser.add_argument("--pull-output", type=Path, default=Path("android-smoke-sessions"))
    parser.add_argument("--replay", action="store_true", help="Replay the pulled session with the source benchmark")
    parser.add_argument("--twinkle-source", type=Path, default=Path("../twinkle"))
    parser.add_argument("--replay-source", action="append", default=None, choices=["features", "audio", "events"])
    parser.add_argument("--truth", choices=["manual", "visual", "auto"], default="manual")
    parser.add_argument("--validate-list-cameras", action="store_true", help="Validate list-cameras output and ensure no session starts")
    args = parser.parse_args(argv)
    adb = resolve_adb(ROOT)
    previous_session = ""
    if args.pull_latest or args.validate_list_cameras:
        previous_session = latest_session(args.device_session_root, adb=adb)
    if args.validate_list_cameras:
        args.bool_extra.append("list-cameras=true")
        clear_logcat(adb=adb)

    run_commands(
        build_smoke_commands(
            apk=args.apk,
            mode=args.mode,
            signal_mode=args.signal_mode,
            duration_s=args.duration,
            session_root=args.session_root,
            extra=args.extra,
            int_extra=args.int_extra,
            float_extra=args.float_extra,
            bool_extra=args.bool_extra,
            android_stage_diagnostics=args.android_stage_diagnostics,
            adb=adb,
        )
    )
    grant_runtime_permission_dialog(adb=adb)
    if args.logcat_seconds > 0:
        deadline = time.time() + args.logcat_seconds
        process = subprocess.Popen([adb, "logcat", "-v", "time"])
        try:
            while time.time() < deadline:
                time.sleep(0.2)
        finally:
            process.terminate()
    if args.wait_seconds > 0:
        time.sleep(args.wait_seconds)
    if args.validate_list_cameras:
        logcat = read_logcat(adb=adb)
        session = latest_session(args.device_session_root, adb=adb)
        validate_list_cameras_run(logcat, previous_session, session)
    if args.pull_latest:
        session = latest_session(args.device_session_root, adb=adb)
        validate_new_latest_session(previous_session, session)
        local_session = prepare_pull_output(args.pull_output, session)
        subprocess.run(build_pull_command(session, args.pull_output, adb=adb), check=True)
        validate_pulled_session(
            local_session,
            require_android_camera=bool_extra_enabled(args.bool_extra, "android-camera-runtime-enabled"),
            require_android_visual=(
                args.mode == "blink"
                and bool_extra_enabled(args.bool_extra, "android-camera-runtime-enabled")
                and not bool_extra_enabled(args.bool_extra, "no-visual-labels")
            ),
            expected_android_camera_index=int_extra_value(args.int_extra, "camera-index"),
            expected_android_camera_fps=float_extra_value(args.float_extra, "camera-fps"),
        )
        if args.replay:
            run_replay_commands(
                source_root=args.twinkle_source,
                session_dir=local_session,
                sources=args.replay_source or ("features", "audio", "events"),
                truth=args.truth,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
