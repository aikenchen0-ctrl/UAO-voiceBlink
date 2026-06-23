from __future__ import annotations

import argparse
import csv
import html
import json
import math
import wave
from pathlib import Path
from typing import Iterable


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_metadata(path: Path) -> dict:
    if not path.exists() or path.stat().st_size == 0:
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def audio_info(path: Path) -> dict:
    if not path.exists() or path.stat().st_size == 0:
        return {"frames": 0, "duration_s": 0.0, "sample_rate": 0, "channels": 0}
    with wave.open(str(path), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
        return {
            "frames": frames,
            "duration_s": frames / rate if rate else 0.0,
            "sample_rate": rate,
            "channels": wav.getnchannels(),
            "sampwidth": wav.getsampwidth(),
        }


def as_float(value: str | None, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    try:
        result = float(value)
    except ValueError:
        return default
    if math.isnan(result) or math.isinf(result):
        return default
    return result


def downsample(rows: list[dict[str, str]], limit: int = 900) -> list[dict[str, str]]:
    if len(rows) <= limit:
        return rows
    step = max(1, math.ceil(len(rows) / limit))
    return rows[::step]


def metric_series(rows: list[dict[str, str]], fields: Iterable[str]) -> dict[str, list[float]]:
    sampled = downsample(rows)
    data = {"time": [as_float(row.get("time_s")) for row in sampled]}
    for field in fields:
        data[field] = [as_float(row.get(field)) for row in sampled]
    return data


def visual_series(rows: list[dict[str, str]]) -> dict[str, list[float]]:
    sampled = downsample(rows)
    return {
        "time": [as_float(row.get("time_s")) for row in sampled],
        "face_present": [as_float(row.get("face_present")) for row in sampled],
        "mean_ear": [as_float(row.get("mean_ear")) for row in sampled],
        "blink_event": [as_float(row.get("is_blink_event")) for row in sampled],
    }


def marker_series(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "time_s": row.get("time_s", ""),
            "label": row.get("label", ""),
            "key": row.get("key", ""),
            "event_id": row.get("event_id", ""),
        }
        for row in rows
    ]


def escape_json(value) -> str:
    return html.escape(json.dumps(value, ensure_ascii=False), quote=False)


def runtime_card(title: str, payload: dict | None) -> str:
    if not isinstance(payload, dict):
        payload = {}
    rows = "\n".join(
        f"<tr><th>{html.escape(str(key))}</th><td>{html.escape(str(value))}</td></tr>"
        for key, value in payload.items()
    )
    if not rows:
        rows = '<tr><td colspan="2" class="muted">missing</td></tr>'
    return f"""
      <section class="panel">
        <h2>{html.escape(title)}</h2>
        <table>{rows}</table>
      </section>
    """


def generate_report(session_dir: Path, output: Path) -> None:
    metadata = read_metadata(session_dir / "metadata.json")
    features = read_csv_rows(session_dir / "features.csv")
    visual = read_csv_rows(session_dir / "visual_labels.csv")
    events = read_csv_rows(session_dir / "events.csv")
    markers = read_csv_rows(session_dir / "manual_markers.csv")
    audio = audio_info(session_dir / "audio.wav")
    camera_path = session_dir / "camera.mp4"

    feature_data = metric_series(features, ("motion_energy", "blink_score", "blink_threshold", "threshold"))
    visual_data = visual_series(visual)
    marker_data = marker_series(markers)
    event_data = marker_series(events)
    config = metadata.get("config", {})
    camera_runtime = metadata.get("android_camera_runtime")
    audio_runtime = metadata.get("android_audio_runtime")
    visual_runtime = metadata.get("android_visual_runtime")

    duration_s = max(
        audio.get("duration_s", 0.0),
        as_float(features[-1].get("time_s")) if features else 0.0,
        as_float(visual[-1].get("time_s")) if visual else 0.0,
    )
    visual_face_rows = sum(1 for row in visual if row.get("face_present") == "1")
    blink_events = sum(1 for row in visual if row.get("is_blink_event") == "1")

    title = f"Twinkle Android Session - {session_dir.name}"
    video_block = ""
    if camera_path.exists():
        video_block = f"""
          <video controls preload="metadata" src="{html.escape(camera_path.name)}"></video>
        """
    else:
        video_block = '<div class="video-missing">camera.mp4 missing</div>'

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="icon" href="data:,">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      --ink: #171717;
      --muted: #6b665f;
      --paper: #f6f3ed;
      --panel: #fffdf8;
      --line: #d8d1c4;
      --accent: #087f8c;
      --hot: #c2410c;
      --good: #1f7a4d;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--paper);
      color: var(--ink);
      font-family: "Aptos", "Segoe UI", sans-serif;
      letter-spacing: 0;
    }}
    header {{
      padding: 28px 32px 18px;
      border-bottom: 1px solid var(--line);
      background: linear-gradient(180deg, #fffaf0 0%, #f6f3ed 100%);
    }}
    h1 {{
      margin: 0 0 8px;
      font-family: Georgia, "Times New Roman", serif;
      font-size: 34px;
      font-weight: 700;
    }}
    h2 {{
      margin: 0 0 12px;
      font-size: 15px;
      text-transform: uppercase;
      color: var(--muted);
    }}
    .subline {{ color: var(--muted); font-size: 14px; }}
    main {{ padding: 24px 32px 36px; }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 10px;
      margin-bottom: 18px;
    }}
    .metric {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 14px 14px 12px;
    }}
    .metric b {{ display: block; font-size: 26px; margin-bottom: 4px; }}
    .metric span {{ color: var(--muted); font-size: 12px; text-transform: uppercase; }}
    .grid {{
      display: grid;
      grid-template-columns: minmax(0, 1.3fr) minmax(330px, .7fr);
      gap: 18px;
      align-items: start;
    }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 16px;
      margin-bottom: 18px;
    }}
    canvas {{
      width: 100%;
      height: 260px;
      display: block;
      border: 1px solid var(--line);
      background: #fffdfa;
    }}
    .timeline canvas {{ height: 180px; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}
    th, td {{
      border-bottom: 1px solid #eee5d8;
      padding: 6px 0;
      text-align: left;
      vertical-align: top;
    }}
    th {{ color: var(--muted); width: 44%; font-weight: 600; }}
    video {{
      width: 100%;
      max-height: 420px;
      background: #111;
      border-radius: 4px;
    }}
    .badge {{
      display: inline-block;
      padding: 3px 7px;
      border: 1px solid var(--line);
      border-radius: 999px;
      color: var(--muted);
      font-size: 12px;
      margin-right: 6px;
    }}
    .warn {{ color: var(--hot); }}
    .ok {{ color: var(--good); }}
    .muted, .video-missing {{ color: var(--muted); }}
    .note {{
      border-left: 3px solid var(--hot);
      padding: 10px 12px;
      background: #fff7ed;
      color: #6b2d12;
      font-size: 13px;
    }}
    @media (max-width: 900px) {{
      main, header {{ padding-left: 16px; padding-right: 16px; }}
      .grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>{html.escape(session_dir.name)}</h1>
    <div class="subline">
      <span class="badge">mode: {html.escape(str(metadata.get("detector_mode", config.get("mode", ""))))}</span>
      <span class="badge">shutdown: {html.escape(str(metadata.get("shutdown_reason", "")))}</span>
      <span class="badge">duration: {duration_s:.2f}s</span>
      <span class="badge">source: Android device session</span>
    </div>
  </header>
  <main>
    <section class="metrics">
      <div class="metric"><b>{audio.get("frames", 0):,}</b><span>Audio frames</span></div>
      <div class="metric"><b>{len(features):,}</b><span>Feature rows</span></div>
      <div class="metric"><b>{len(visual):,}</b><span>Visual rows</span></div>
      <div class="metric"><b>{visual_face_rows:,}</b><span>Face-present rows</span></div>
      <div class="metric"><b>{blink_events:,}</b><span>Visual blink events</span></div>
      <div class="metric"><b>{camera_path.stat().st_size if camera_path.exists() else 0:,}</b><span>camera.mp4 bytes</span></div>
    </section>

    <div class="grid">
      <div>
        <section class="panel">
          <h2>Acoustic Feature Timeline</h2>
          <canvas id="featureChart" width="1200" height="360"></canvas>
        </section>
        <section class="panel timeline">
          <h2>Visual Label Timeline</h2>
          <canvas id="visualChart" width="1200" height="240"></canvas>
          <p class="note">This session has {visual_face_rows} face-present rows. If this is zero, the visual pipeline is running but it is not valid blink data.</p>
        </section>
        <section class="panel">
          <h2>Camera Recording</h2>
          {video_block}
        </section>
      </div>
      <aside>
        {runtime_card("Android Audio Runtime", audio_runtime)}
        {runtime_card("Android Camera Runtime", camera_runtime)}
        {runtime_card("Android Visual Runtime", visual_runtime)}
        <section class="panel">
          <h2>Markers</h2>
          <div id="markerList" class="muted"></div>
        </section>
      </aside>
    </div>
  </main>
  <script type="application/json" id="feature-data">{escape_json(feature_data)}</script>
  <script type="application/json" id="visual-data">{escape_json(visual_data)}</script>
  <script type="application/json" id="marker-data">{escape_json(marker_data)}</script>
  <script type="application/json" id="event-data">{escape_json(event_data)}</script>
  <script>
    const featureData = JSON.parse(document.getElementById('feature-data').textContent);
    const visualData = JSON.parse(document.getElementById('visual-data').textContent);
    const markerData = JSON.parse(document.getElementById('marker-data').textContent);
    const eventData = JSON.parse(document.getElementById('event-data').textContent);

    function extent(values) {{
      const clean = values.filter(v => Number.isFinite(v));
      if (!clean.length) return [0, 1];
      let min = Math.min(...clean), max = Math.max(...clean);
      if (min === max) {{ min -= 1; max += 1; }}
      return [min, max];
    }}
    function drawAxes(ctx, w, h, pad) {{
      ctx.strokeStyle = '#d8d1c4';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad, pad);
      ctx.lineTo(pad, h - pad);
      ctx.lineTo(w - pad, h - pad);
      ctx.stroke();
    }}
    function drawLineChart(id, data, series) {{
      const canvas = document.getElementById(id);
      const ctx = canvas.getContext('2d');
      const w = canvas.width, h = canvas.height, pad = 42;
      ctx.clearRect(0, 0, w, h);
      drawAxes(ctx, w, h, pad);
      const [minT, maxT] = extent(data.time || []);
      const allY = series.flatMap(s => data[s.key] || []);
      const [minY, maxY] = extent(allY);
      const x = t => pad + (t - minT) / Math.max(0.0001, maxT - minT) * (w - pad * 2);
      const y = v => h - pad - (v - minY) / Math.max(0.0001, maxY - minY) * (h - pad * 2);
      ctx.font = '22px Georgia';
      ctx.fillStyle = '#171717';
      ctx.fillText(maxT.toFixed(2) + 's', w - 110, h - 12);
      series.forEach((s, idx) => {{
        const values = data[s.key] || [];
        ctx.strokeStyle = s.color;
        ctx.lineWidth = s.width || 2;
        ctx.beginPath();
        let started = false;
        (data.time || []).forEach((t, i) => {{
          const px = x(t), py = y(values[i] || 0);
          if (!started) {{ ctx.moveTo(px, py); started = true; }}
          else ctx.lineTo(px, py);
        }});
        ctx.stroke();
        ctx.fillStyle = s.color;
        ctx.fillText(s.label, pad + idx * 210, 28);
      }});
    }}
    drawLineChart('featureChart', featureData, [
      {{key:'motion_energy', label:'motion energy', color:'#087f8c', width:2}},
      {{key:'blink_score', label:'blink score', color:'#c2410c', width:2}},
      {{key:'blink_threshold', label:'blink threshold', color:'#1f7a4d', width:2}},
      {{key:'threshold', label:'primary threshold', color:'#7c6f64', width:1}}
    ]);
    drawLineChart('visualChart', visualData, [
      {{key:'face_present', label:'face present', color:'#1f7a4d', width:2}},
      {{key:'mean_ear', label:'mean EAR', color:'#087f8c', width:2}},
      {{key:'blink_event', label:'blink event', color:'#c2410c', width:3}}
    ]);
    const markerList = document.getElementById('markerList');
    const items = markerData.map(m => `${{m.time_s}}s · ${{m.label || 'marker'}} · key=${{m.key || ''}}`);
    const eventItems = eventData.map(e => `${{e.time_s}}s · event · ${{e.label || ''}}`);
    markerList.innerHTML = [...items, ...eventItems].length
      ? [...items, ...eventItems].map(x => `<div>${{x}}</div>`).join('')
      : 'No events or markers recorded.';
  </script>
</body>
</html>
""",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a static visualization report for a Twinkle Android session.")
    parser.add_argument("session_dir", type=Path)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    output = args.output or args.session_dir / "report.html"
    generate_report(args.session_dir, output)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
