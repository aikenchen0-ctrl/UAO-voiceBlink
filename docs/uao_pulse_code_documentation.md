# UAO Pulse 互相关代码说明

## 文档目的

本文档说明 `uao_pulse` 模式相关代码的设计依据、主代码范围、数据格式和维护注意事项。该模式参考 `UAO: Unlocking Pedestrian Tracking with Acoustic Devices` 的互相关声学图方法，把 AndroidVoiceBlink3 从低维声学特征记录，扩展为可保存原始互相关声学图的采集系统。

核心目标是为后续 AI 模型提供更完整的声学原始表示，让模型从时间、距离和互相关强度中自行学习眨眼特征，而不是只依赖人工选择的峰值距离或峰值强度。

## 论文方法迁移点

UAO 论文中的关键链路可以抽象为：

1. 发送离散超声 chirp pulse。
2. 每个 pulse 使用固定长度的 chirp 模板。
3. 接收端保留目标频段的声学信号。
4. 接收信号与发射模板做互相关。
5. 取互相关 envelope，得到每个 pulse 对应的距离向量。
6. 连续 pulse 的距离向量按时间堆叠，形成 `[time, range]` 声学图。

本项目没有迁移 UAO 的步态识别模型和 MOLO 逻辑，只迁移互相关原始表征。眨眼任务更需要保留眼部附近微小扰动的时间结构，因此代码重点是生成可训练的原始声学矩阵。

## 主代码位置

### DSP 核心

文件：`app/src/main/python/hp_acoustic_wave/dsp.py`

主要对象：

- `UaoCorrelationFrame`
- `generate_uao_pulse`
- `extract_uao_pulse_chunk_feature`
- `_fft_bandpass_real`

职责：

- 生成 UAO 风格的离散 chirp pulse。
- 对接收信号进行 17-23 kHz 频段保留。
- 对接收帧和发射模板做互相关。
- 输出逐帧摘要特征和完整互相关 envelope。

### 配置参数

文件：`app/src/main/python/hp_acoustic_wave/config.py`

新增参数：

- `uao_pulse_freq_low = 17000.0`
- `uao_pulse_freq_high = 23000.0`
- `uao_pulse_chirp_samples = 480`
- `uao_pulse_interval_samples = 2000`
- `uao_pulse_analysis_samples = 1040`

参数含义：

- `uao_pulse_freq_low` 与 `uao_pulse_freq_high`：chirp 的起止频率。
- `uao_pulse_chirp_samples`：有效 chirp 模板长度，48 kHz 采样率下 480 点对应 10 ms。
- `uao_pulse_interval_samples`：一个 pulse 帧的总长度，2000 点对应约 41.7 ms。
- `uao_pulse_analysis_samples`：互相关分析窗口长度，1040 点得到 561 个 range bin。

### 会话数据写入

文件：`app/src/main/python/hp_acoustic_wave/session_io.py`

主要对象：

- `write_correlation_frame`
- `correlation_sidecar_metadata`
- `_write_correlation_sidecar`

职责：

- 缓存每个 pulse 的互相关 envelope。
- 在会话关闭时写入 `correlation_frames.npz`。
- 在 `metadata.json` 中记录 sidecar 的路径、帧数、range bin 数和用途。

### Android 与 Python 桥接

文件：

- `app/src/main/python/android_bridge.py`
- `app/src/main/java/com/twinkle/android/MainActivity.java`

职责：

- 允许 `signal_mode = uao_pulse`。
- Android 读取并传递 UAO 参数。
- `uao_pulse` 模式下把 chunk size 固定为 `uao_pulse_interval_samples`。
- Python 引擎生成 UAO pulse，并在处理接收 chunk 时写入互相关 sidecar。

## 核心流程

### 1. 生成发射 pulse

`generate_uao_pulse` 生成一帧长度为 `uao_pulse_interval_samples` 的发射信号：

1. 前 `uao_pulse_chirp_samples` 点生成 17-23 kHz 线性 chirp。
2. 对 chirp 使用 Hanning 窗，降低起止点突变。
3. 后半段保持静音，给回波留出延迟观察空间。
4. 输出 `float32` 波形。

代码中已有核心注释：

```python
# UAO 的 pulse 每帧重置相位，后半段保持静音，便于互相关定位回波延迟。
```

这条注释说明了该模式和连续 FMCW 的关键区别：`uao_pulse` 不追求连续相位跟踪，而是每帧通过模板互相关定位回波延迟。

### 2. 提取互相关 envelope

`extract_uao_pulse_chunk_feature` 的处理流程：

1. 将接收音频和发射模板转换为单通道 `float32`。
2. 截取或补零到 `uao_pulse_analysis_samples`。
3. 使用 `_fft_bandpass_real` 保留 17-23 kHz 频段。
4. 对接收窗口和 chirp 模板做 `np.correlate(..., mode="valid")`。
5. 取绝对值作为 envelope。
6. 使用模板能量归一化 envelope。
7. 将 lag 转换为距离：`distance = lag * sound_speed / (2 * sample_rate)`。
8. 输出：
   - `ChunkFeature`：轻量摘要，用于 CSV 和实时逻辑。
   - `UaoCorrelationFrame`：完整 envelope，用于 AI 训练数据。

### 3. 写入模型原始数据

`SessionWriter.write_correlation_frame` 不把完整 envelope 写入 CSV，而是追加到内存列表中。会话关闭时 `_write_correlation_sidecar` 统一写入：

```text
correlation_frames.npz
```

保存内容：

- `envelopes`: `[pulse_frame, range_bin]`
- `times_s`: `[pulse_frame]`
- `sample_indices`: `[pulse_frame]`
- `range_m`: `[range_bin]`
- `template`: `[chirp_sample]`
- `metadata_json`: 格式版本、来源论文、用途、轴定义

该格式是当前给 AI 训练最重要的输出。`features.csv` 只保存 `corr_frame_id` 等索引字段，用来和人工标注、视觉眨眼标签、事件结果对齐。

## 输出数据格式

### `correlation_frames.npz`

推荐的模型输入来自 `envelopes`：

```text
envelopes[pulse_frame, range_bin]
```

含义：

- `pulse_frame`：按时间排列的 UAO pulse 帧。
- `range_bin`：由互相关 lag 转换得到的距离采样点。
- 数值：归一化后的互相关 envelope 强度。

AI 训练建议：

1. 以视觉眨眼或手工 marker 为中心截取 0.8-1.2 秒窗口。
2. 输入张量使用 `[time, range]`。
3. 起步阶段优先保留 0-0.70 m 的近距离 range bin。
4. 负样本从静息、头动、无眨眼区间采样。
5. 不要只训练 `corr_peak_distance_m` 或 `corr_peak_value`，否则会退回人工特征工程。

### `features.csv`

新增字段：

- `corr_frame_id`
- `corr_peak_lag`
- `corr_peak_distance_m`
- `corr_peak_value`
- `corr_peak_prominence`
- `corr_near_energy`

这些字段只用于索引、快速查看和弱摘要，不应替代 `correlation_frames.npz` 作为模型主输入。

### `metadata.json`

新增 `correlation_sidecar`：

```json
{
  "path": "correlation_frames.npz",
  "format_version": 1,
  "frame_count": 1,
  "range_bin_count": 561,
  "purpose": "blink_ai_raw_correlation_map"
}
```

该字段用于让训练脚本自动发现互相关 sidecar。

## 注释与命名说明

当前代码采用“少量关键注释 + 明确命名”的方式：

1. `generate_uao_pulse` 已明确注释 pulse 每帧重置相位、后半段静音的原因。
2. 互相关存储元数据里标注了 `source_paper = UAO`、`purpose = blink_ai_raw_correlation_map` 和张量轴定义。
3. `uao_pulse_chirp_samples`、`uao_pulse_interval_samples`、`uao_pulse_analysis_samples` 等参数名直接表达含义。
4. 更完整的设计解释放在 `docs/development_log.md` 和本文档中，避免在主代码里堆叠长说明。

## 有效代码规模

以下统计为估算值，不包含空行和注释：

| 范围 | 主要内容 | 有效代码行数 |
| --- | --- | --- |
| DSP 核心逻辑 | pulse 生成、互相关特征提取、数据结构定义 | 约 90 行 |
| 数据存储逻辑 | sidecar 缓存、元数据导出、npz 序列化 | 约 45 行 |
| Android 桥接逻辑 | 参数传递、模式切换、Java/Python 适配 | 约 65 行 |
| 主代码合计 | UAO 模式完整主链路 | 约 200 行 |

如果只看互相关算法本身，核心实现约 90 行；如果包含 Android 参数桥接和会话落盘，完整主链路约 200 行。

## 维护注意事项

1. 不要把完整互相关 envelope 写进 `features.csv`，否则 CSV 会迅速膨胀，也会破坏矩阵结构。
2. 如果采集时间超过十分钟，可以把 `correlation_frames.npz` 改成分块写入，降低内存占用。
3. 如果后续引入 SciPy Butterworth，需要先确认 Chaquopy Android 环境的依赖兼容性。
4. `uao_pulse_analysis_samples` 改变后，`range_bin_count` 会变化，训练脚本需要同步处理输入宽度。
5. 若要做实时检测，不应只依赖 `corr_peak_lag`，应优先基于一段时间窗口的 envelope 形态建模。

## 验证记录

已经验证过：

- `python -m compileall app\src\main\python` 通过。
- 直接 Python 脚本验证 UAO pulse 输出、互相关峰值和 `correlation_frames.npz` 写入通过。
- Android 构建在跳过外部 `twinkle` 同步任务后可通过。

当前仍缺少：

- 真机眨眼样本采集验证。
- 基于 `correlation_frames.npz` 的训练集构造脚本。
- 对不同手机扬声器和麦克风布局的参数标定。
