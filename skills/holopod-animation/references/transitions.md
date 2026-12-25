# 循环、跨态衔接与鼓点触发规范（`transitions.md`）

> **模块职责**：规范前六态循环/过渡衔接（`motion-plan.loopSeam`）、跨状态切换验证序列，以及 `BEAT` 鼓点单次事件的触发与击点时间窗（`motion-plan.impactDelayMs` 与 `device-profile.states.BEAT`），确保设计与真机播放契约对齐。

---

## 一、循环态与单次事件态的契约分野

根据 6.8 设备审计基线、包内 `schemas/motion-plan.json` 与 `schemas/device-profile.json`，七种音乐状态在历史预览分类、拟验播放模式与 Schema 必填字段上分为两类（**固件真实播放、抢占与回落行为均待实机签认**）：

| 状态分组 | 包含枚举 | 历史预览分类 / `device-profile` 拟验 `playMode`（**待实机签认**） | `motion-plan` 强制校验约束 |
| :--- | :--- | :---: | :--- |
| **循环 / 过渡态（前六态）** | `IDLE`、`AMBIENT`、`SOFT`、`RHYTHM`、`STRONG`、`CLIMAX` | `loop_or_transition` / 拟验 `"loop"` | **`loopSeam` 必须为非空字符串**（`impactDelayMs` 通常为 `null`） |
| **单次事件态（鼓点）** | `BEAT` | `event` / 拟验 `"once"` | **`impactDelayMs` 必须为非负整数 `>= 0`**（`loopSeam` 可为 `null` 或说明回落衔接） |

---

## 二、前六态首尾衔接的两条技术路径（严格区分证据状态）

### 路径 A：三视图 `reference_image` + 自然起收势 / 文字软引导 A
- **特点**：提示词中写清起势与收势站位（`settle`）及循环预期（`loopSeam`），让角色在末拍回落到中位站姿；但本质属于文字软引导（历史标签 `PROMPT_GUIDED_NOT_PIXEL_LOCKED` 或 `FULL_BODY_STAGE_MOTION_NOT_LOOP_LOCKED`）。
- **【可观察事实】**：
  - 人工第三版现存 7 条原片（`SUCC-004`）首尾姿态并不完全重合，并非像素级无缝循环；
  - 伊希 V4 `AMBIENT_R2` 抽帧对照（`FAIL-009`）显示，仅靠三视图 + 文字引导 A 姿态时，生成的首帧与末帧仍略偏侧向，与正面张臂基准存在朝向偏差。
- **适用建议**：在设备档案尚未确认是否必须硬循环前，优先保证表演自然度与清晰的末拍归中收势（`settle`），再通过真机三连播验收实际跳切容忍度。

### 路径 B：单人正面锚点图 `first_frame` + `last_frame` 硬锁帧（离线草案）
- **特点**：提取单人正面标准 A 姿态图同时作为 `first_frame` 与 `last_frame`（不与三视图 `reference_image` 混用），从接口层锁定首尾像素。
- **证据边界（严禁写死为正式规则）**：历史 `AMBIENT_R3` 仅完成了工作流离线构建，**从未调用 API 生成实片**；其是否导致中段僵硬、机械归位或倒放感完全属于**待实测假设**。
- **对照方法边界**：对比路径 A 与路径 B 的 `EXP-012` 同时改变了参考图素材与投喂角色，属于**整套方案对照（非严格单变量对照实验）**，验证状态为**待验证**；仅在设备档案实机确认固件要求硬循环时优先排期执行。

---

## 三、上机衔接四类标准验证序列

沿用历史播放验证序列基线 `HIST-V4-PLAY-SEQ` 与 6.8 设备审计规范确立的四类连播验收序列，用于校验 `device-profile.states.<S>.switchRule` 与 `preemption`：

1. **单条连续循环三次**：逐条将前六态连续播放 3 遍，检查末帧→首帧之间的站位跳变、朝向错位、节拍相位断层、卡顿停帧与黑闪。
2. **同态互换（待实机签认是否支持多变体）**：若固件在实机签认后支持同一音乐状态配置多条变体（如历史测试中的 `RHYTHM-01` ↔ `RHYTHM-02`），验证同态切换是否流畅无闪亮。
3. **相邻能量态渐变**：按 `IDLE → AMBIENT → SOFT → RHYTHM → STRONG → CLIMAX` 顺序递增与回落切换，检查能量阶梯是否连贯。
4. **跨级强度突变与鼓点打断**：验证 `SOFT ↔ CLIMAX` 突变衔接，以及播放 `STRONG` 等常规态时触发 `BEAT` 的**单次打断、连续快速重触发（记录固件究竟是排队、忽略还是重启）、以及结束后回落原状态**的实际行为。

> **验收前提**：硬件固件的抢占与回落预期策略须先由项目负责人（ALOK）在指定机型与固件上确认，再判定实测表现是否合格。

---

## 四、`BEAT` 鼓点延迟与有效窗口规范

### 1. 四个计时点与三个延迟指标（对齐 `schemas/device-profile.json`）

实机测试 `BEAT`（及其他状态触发）时，必须同步记录外部音频拍点/触发信号与设备实拍画面，拆分记录四个绝对时刻：
- `t0`：发出状态/鼓点触发消息的时刻；
- `t1`：设备上出现首个可见动画响应的时刻；
- `t2`：角色到达目标击点动作（如接光、挥袖或定格峰值）的时刻；
- `t3`：该次事件播放结束或回落至前态的时刻。

由此计算出存入 `device-profile.json` 的三个毫秒指标：
- **首次响应延迟**：`triggerLatencyMs = t1 - t0`（`>= 0`）
- **目标击点延迟**：`impactLatencyMs = t2 - t0`（`>= 0`）
- **实测可见播放时长**：`devicePlaybackMs = t3 - t1`（`>= 0`）

**Schema 硬校验不等式**（当 `impactLatencyMs !== null` 时）：
1. `triggerLatencyMs !== null` 且 `impactLatencyMs >= triggerLatencyMs`（击点不可早于首次可见响应）；
2. `devicePlaybackMs !== null`；
3. `impactLatencyMs - triggerLatencyMs <= min(devicePlaybackMs, exportDurationMs)`（击点必须落在本次可见播放与导出视频轨两者的较小有效时间窗内）。

### 2. 模型最小片长与短 BEAT 口径缺口（关联 `FAIL-007`、`EXP-011`）

- **【可观察事实】**：历史请求编译脚本（`HIST-CN-COMPILE-JS`）校验模型请求最小为 `4` 整数秒（`4–15s`），本地实测历史批次 `HIST-V3-720P-BATCH` 鼓点样本 `ASSET-V3-BEAT` 为 `97 帧 / 4.0417s / 容器 4.06s`；批量 `V5-BEAT-01` 配置请求为 `4s / generate_audio=false`（成片本地缺失）。
- **【文档转述（待 6.8 核定）】**：11/24 阶段总结脚注转述外部规范存在 **0.3–0.8 秒的短 BEAT**，建议从 4 秒鼓点原片中裁切单个蓄力—击点—回收动作导入。由于原规范文档本地缺失，该时长窗口属于**待核定/待实测项**，须先确认固件触发契约，再执行 `EXP-011` 单变量实测整段 4s 与裁切短事件的延迟、连续抢占与回落表现。
- **导演设计建议**：在编写 `BEAT` 的 `motion-plan.json` 时，将动作拆分为轮廓清晰、起止利落的短单元（例如蓄力 → 清晰单点击点 → 快速回收），并填写合理的 `impactDelayMs` 设计预期，既可整段评测，也便于后续按固件核定窗口进行无损裁切验证。
