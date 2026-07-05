# 开发日志

## 2026-07-05 UAO 互相关原始数据格式迁移

### 背景

本轮目标是把 `UAO: Unlocking Pedestrian Tracking with Acoustic Devices` 的互相关声学图思路迁移到 AndroidVoiceBlink3。旧工程主要参考 `3page(2)` 中的 TwinkleTwinkle、BlinkListener 和 Face ER 资料，保存的数据以 `audio.wav` 与逐 chunk 低维特征为主。该格式便于规则检测和回放，但会过早压缩声学结构，限制后续 AI 模型自己发现眨眼特征。

### 论文依据

UAO 的关键链路是：

1. 发射离散的 17-23 kHz 超声 chirp pulse。
2. 每个 pulse 使用 480 个采样点，采样率 48 kHz，对应 10 ms。
3. pulse interval 为 2000 个采样点，对应约 41.7 ms，跟踪率约 24 Hz。
4. 对接收信号和发射模板做互相关，取互相关包络。
5. 连续 pulse 的包络按时间堆叠，形成 Time-Range Map。
6. 模型不只依赖单个 peak，而是学习时间轴、距离轴和包络强度构成的声学图形态。

### 本项目改动

新增 `uao_pulse` 声学模式：

- `AudioConfig` 增加 UAO 参数：
  - `uao_pulse_freq_low = 17000`
  - `uao_pulse_freq_high = 23000`
  - `uao_pulse_chirp_samples = 480`
  - `uao_pulse_interval_samples = 2000`
  - `uao_pulse_analysis_samples = 1040`
- `generate_uao_pulse` 生成一帧 2000 点信号，前 480 点为 Hanning 加窗 chirp，后续为静音。
- `extract_uao_pulse_chunk_feature` 对接收帧和 chirp 模板做互相关，输出 561 个 range bin 的包络。
- `SessionWriter` 新增 `correlation_frames.npz` sidecar：
  - `envelopes`: `[pulse_frame, range_bin]`
  - `times_s`: `[pulse_frame]`
  - `sample_indices`: `[pulse_frame]`
  - `range_m`: `[range_bin]`
  - `template`: `[chirp_sample]`
  - `metadata_json`: 格式版本、来源论文、用途、轴定义
- `features.csv` 只保留轻量索引和摘要：
  - `corr_frame_id`
  - `corr_peak_lag`
  - `corr_peak_distance_m`
  - `corr_peak_value`
  - `corr_peak_prominence`
  - `corr_near_energy`
- `metadata.json` 新增 `correlation_sidecar`，指向 `correlation_frames.npz`。
- Android 默认 `signal_mode` 改为 `uao_pulse`，并保留 `tone`、`fmcw` 可选。

### 格式选择

选择 `.npz` sidecar，而不是把互相关矩阵写入 `features.csv`，原因是：

1. CSV 适合低维逐帧日志，不适合保存每帧 561 个 range bin。
2. `.npz` 能保留模型需要的二维矩阵结构，读取后可直接切窗成声学图。
3. `features.csv` 仍保留行级索引，便于和手工 marker、视觉眨眼标签、事件结果对齐。
4. `audio.wav` 继续保存，保留原始音频回放能力。

### 面向 AI 的后续样本构造建议

后续训练眨眼模型时，建议优先从 `correlation_frames.npz` 构造样本：

1. 以视觉眨眼或手工 blink marker 为中心，截取前后 0.8-1.2 秒窗口。
2. 输入张量使用 `[time, range]` 的互相关包络矩阵。
3. 起步阶段保留 0-0.70 m 的近距离 range bin，后续再按设备距离和标注质量调整。
4. 负样本从无眨眼区间、头动 marker 附近和静息区间采样。
5. 不要只训练 `corr_peak_distance_m` 这类单点特征，否则会重新退化为人工特征工程。

### 当前限制

1. 本轮实现使用 NumPy FFT 做 17-23 kHz 频段保留，没有引入 SciPy Butterworth，避免增加 Android 依赖复杂度。
2. UAO 论文目标是步态，眨眼目标距离和形态不同；本项目只迁移互相关原始表征，不迁移步长估计和 MOLO。
3. 当前 sidecar 在会话结束时一次性压缩写入，长时间采集会占用一定内存；若后续采集时长超过十分钟，可改成分块落盘。
4. Android 端实时检测仍沿用现有 blink detector，`uao_pulse` 的主要价值是采集更适合模型训练的原始声学图。

### 验证记录

- 已执行 `python -m compileall app\src\main\python`，Python 模块编译通过。
- 已用直接 Python 脚本验证：
  - UAO pulse 输出形状为 `(2000,)`。
  - chirp 后静音段最大值为 `0.0`。
  - 合成 96 sample 延迟回波的互相关峰值落在 lag 96 附近。
  - `correlation_frames.npz` 生成，`envelopes` 形状为 `(1, 561)`。
  - `metadata.json` 写入 `correlation_sidecar.path = correlation_frames.npz`。
- 已执行 `python -m compileall tools`，工具脚本和新增测试脚本语法编译通过。
- 默认执行 `.\gradlew.bat testDebugUnitTest` 会先被本机 Java 25 阻断；临时切换到 Android Studio JBR 21 后，又会被缺失的外部 `F:\voice3blink\twinkle` 源目录阻断。
- 在当前仓库条件下，使用 JBR 21、设置 `ANDROID_HOME`，并临时排除外部同步任务 `verifyCoreSync` 与 `syncCoreFromTwinkle` 后，`.\gradlew.bat testDebugUnitTest -x verifyCoreSync -x syncCoreFromTwinkle` 构建成功。
- 当前环境未安装 `pytest`，所以 pytest 自动化测试无法执行；已新增测试文件，待安装 pytest 后运行。
