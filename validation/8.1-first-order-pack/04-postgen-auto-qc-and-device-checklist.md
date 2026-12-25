# HoloPod 8.1 生成后自动质检与实机验收清单（`CHONGNIANG-V1 · STRONG · 5s`）

> **交接标识**：`HP81-DIR-18`（整改同步版 `HP81-DIR-18-SYNC`｜关联主控事项 `#10`）  
> **文档状态**：8.1 试产验收执行清单定稿草案（**当前批准预算 0 USD；所有设备规格均保持 `pending_device_test`，严禁虚构实机签认结果**）  
> **对齐规范**：`holopod-animation` Skill `V1.0.0`（`scripts/check-video-quality.mjs`、`scripts/contracts.mjs`、`references/quality-control.md`）、引擎 `engine/src/quality/quality-cost.mjs`、`schemas/quality-report.schema.json`、`specs/6.8-device-profile-and-workflow-audit.md`、`docs/8.x-trial-budget-and-device-signoff-checklist.md`（`V1.0`）  
> **隐私路径防转录提醒**：汇总最终《8.1 首单生成审批单》及本清单归档记录时，**严禁转录上游 `8.0-trial-preflight.md` 第 6 行等处出现的本机私有绝对路径**，统一使用不透明资产引用（`originalClipRef` / `deviceRecordingRef`）与 SHA-256。

---

## A. 生成后自动质检清单（上机前拦截废片 · `source: "original"`）

> **执行前提**：仅在 ALOK 正式签批《8.1 首单生成审批单》、独立生产引擎完成提交→续查→自动下载→原子落盘后执行。**严禁**把供应商返回 `SUCCEEDED` 等同于通过，**严禁**从模型请求参数（`720p / 5s / generate_audio=false`）补写任何实际媒体字段。

### A.1 `ffprobe` 媒体元数据核对与双侧接口契约拆分（严格区分 Skill 探针 vs 引擎探针）

> **重要执行边界（严防接口字段冲突与误报）**：
> 1. **Skill 探针 `scripts/check-video-quality.mjs:5–40` 严格白名单**：仅接受 19 个必填根字段（`state`、`reportId`、`logicalTaskId`、`attemptId`、`originalClipRef`、`deviceRecordingRef`、`container`、`codec`、`width`、`height`、`fps`、`audio`、`pixelFormat`、`exportFrames`、`exportDurationMs`、`containerDurationMs`、`triggerLatencyMs`、`impactLatencyMs`、`devicePlaybackMs`）及可选 `captureArchive`。**传入 `fileSha256` 或 `providerReportedDurationMs` 会被直接拒绝；省略未测的 `impactLatencyMs`（应显式填 `null`）亦会被直接拒绝。**
> 2. **引擎探针 `engine/src/quality/quality-cost.mjs:10–71` 职责边界**：`probe(path)` 产出 13 项 `probeFields`（含 `codecProfile`、`codecLevel`、`containerBitrateKbps` 及基础编码/帧数/时长字段）；`fileSha256` 由引擎存储层 `verifyFile(path, archive, storage)` 对照归档记录校验；`providerReportedDurationMs` 由引擎从轮询账本 `s.polls` 自动读取；`measurement` 传入 `{ deviceRecordingRef, devicePlaybackMs, triggerLatencyMs, impactLatencyMs, onSiteObservation, lockedExposureObservation, captureArchive }`。
> 3. **新片时长与帧数比对红线（禁止直接套用历史 `thirdEdition` 做硬比对）**：Skill `check-video-quality.mjs:50` 对 `exportFrames`、`exportDurationMs`、`containerDurationMs` 执行全等校验（`probe[k] === device.states[probe.state][k]`）。若将合法的 8.1 新原片（例如 24fps 下 `120` 帧 / `5,000 ms`）直接拿去比对历史 `thirdEdition`（`121` 帧 / `5,042 ms` / 容器 `5,060 ms`），会必然误报三项不匹配；同时，若直接在历史 `thirdEdition` 档案上单改 `STRONG` 一项，亦会触发 `contracts.mjs:263–283` 历史样片基线一致性校验拒绝。因此新原片首先应做自身一致校验（`abs(round(exportFrames * 1000 / fps) - exportDurationMs) <= 1 ms` 且 `containerDurationMs + 10 >= exportDurationMs`），并在调用 `check-video-quality.mjs` 或 `inspectQuality` 时构造**独立的新建 8.1 `device-profile` JSON**（使用新 `profileId`，按冻结 `schemas/device-profile.schema.json` 完整填写其余六态占位条目与本次 8.1 `STRONG` 实际导出帧数、时长及哈希，绝不直接改写历史 `thirdEdition` 的单项）。

#### 表 A.1.1：媒体与归档实测核对分工表

| 核对项 | 归属接口与字段 | 实测获取方式与强校验规则 | 实测记录栏（待生成后填写） | 判定 |
| :--- | :--- | :--- | :--- | :---: |
| 原片归档引用 | Skill `PROBE` & 引擎 `archive.assetId` → `originalClipRef` | 本地原子落盘后的不透明原片引用（脱离 24h 临时链接） | `originalClipRef`: `________` | `[ ]` |
| 文件 SHA-256 | **仅引擎存储层 `verifyFile` & `device.states.STRONG.fileSha256`**（**禁写入 Skill `PROBE.json`**） | 落盘文件 64 位小写 SHA-256 完整性校验 | `fileSha256`: `________` | `[ ]` |
| 容器与视频编码 | Skill `PROBE` & 引擎 `probeFields`：`container`、`codec`（引擎另记 `codecProfile`、`codecLevel`、`containerBitrateKbps`） | `ffprobe` 实测封装容器、视频编码及档次码率 | `container`: `____` `codec`: `____`<br>Profile/Level/码率：`________` | `[ ]` |
| 分辨率与帧率 | Skill `PROBE` & 引擎 `probeFields`：`width`、`height`、`fps` | 实测有效正整数宽高与帧率，核查是否恒定帧率（VFR 须报警） | `____×____` @ `____` fps（VFR：`[ ] 否 [ ] 是`） | `[ ]` |
| 像素格式与色彩 | Skill `PROBE` & 引擎 `probeFields`：`pixelFormat`（另记 `color_range` / `color_space`） | 实测像素格式（如 `yuv420p`）及 `tv` vs `pc` 色彩范围 | `pixelFormat`: `____`<br>色彩范围/空间：`________` | `[ ]` |
| 音轨实测状态 | Skill `PROBE` & 引擎 `probeFields`：`audio` | 实测是否存在音轨及编码（如 `none` 或 `aac`，严禁抄写 `generate_audio=false`） | `audio`: `________` | `[ ]` |
| 解码帧数与视频轨时长 | Skill `PROBE` & 引擎 `probeFields`：`exportFrames`、`exportDurationMs` | 完整解码计帧；恒帧率强校验 `abs(round(exportFrames * 1000 / fps) - exportDurationMs) <= 1 ms`（不与历史 `thirdEdition` 121 帧硬比对） | 帧数：`____` 帧<br>`exportDurationMs`: `____` ms | `[ ]` |
| 容器时长覆盖校验 | Skill `PROBE` & 引擎 `probeFields`：`containerDurationMs` | 强校验 `containerDurationMs + 10 >= exportDurationMs` | `containerDurationMs`: `____` ms | `[ ]` |
| 供应商回报时长 | **仅引擎账本 `s.polls` → `metadata.providerReportedDurationMs`**（**禁写入 Skill `PROBE.json`**） | 如供应商明确回报则如实记毫秒，缺失一律保留 `null` | `________` ms 或 `null` | `[ ]` |
| 设备实测四字段（未上机前） | Skill `PROBE` & 引擎 `measurement`：`deviceRecordingRef`、`triggerLatencyMs`、`impactLatencyMs`、`devicePlaybackMs` | 上机前全部**显式填 `null`**（**严禁省略 `impactLatencyMs` 键**），且不填 `captureArchive` | 全为 `null`（未上机预检态） | `[ ]` |

#### 模板 A.1.2：Skill `check-video-quality.mjs` 上机前合法 `PROBE.json` 最小模板（零多余字段、零省略 `null`）

```json
{
  "state": "STRONG",
  "reportId": "QC-81-STRONG-01",
  "logicalTaskId": "<TASK_ID>",
  "attemptId": "ATT-01",
  "originalClipRef": "<ASSET_CLIP_ID>",
  "deviceRecordingRef": null,
  "container": "mp4",
  "codec": "<ffprobe_codec>",
  "width": 720,
  "height": 720,
  "fps": 24,
  "audio": "<none_or_aac>",
  "pixelFormat": "yuv420p",
  "exportFrames": 120,
  "exportDurationMs": 5000,
  "containerDurationMs": 5000,
  "triggerLatencyMs": null,
  "impactLatencyMs": null,
  "devicePlaybackMs": null
}
```

### A.2 自动抽帧图像量化核查（上机前拦截视觉废片）

建议自动抽取 11 个固定关键时刻帧进行像素量化与目视初检：`0.00s`（首帧）、`0.25s`（起姿）、`1.00s`（Beat 1–2 蓄势）、`1.75s`（Beat 3 侧转推进，检 `t < 2.00s` 零特效）、`2.25s`（Beat 4 重拍制动峰值）、`2.75s`（Beat 5 柔性滞后）、`3.25s`（Beat 6 特效衰减末段）、`3.50s`（**`t >= 3.50s` 零特效硬边界校验帧**）、`4.25s`（Beat 8 归中）、`4.75s`（收势）、`末帧`（衔接核对）。

| 自动检测项 | 采样区域 / 对象 | 量化指标与拦截警示线 | 关联案例 | 实测值（待填） | 判定 |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **背景纯黑（防灰幕）** | 头后区域、顶部中央、画面四角 ROI（避开角色与后置弧光） | 计算各抽帧亮度中位数与 P95；对照 `EXP-001` 原片参考目标 **中位数 ≤ 5**；若出现灰渐变、棚灯光柱或顶中偏亮即标风险 | `FAIL-001` | 起姿：`__` 峰值：`__` 收势：`__` | `[ ]` |
| **鞋底防倒影** | 红色平底绣花鞋底正下方及周边 ROI | 统计亮度中位数与非纯黑像素占比；出现镜面倒影、接触阴影、亮盘或透视网格即拦截 | `FAIL-003` | 非黑占比：`____%` / 最大亮度：`__` | `[ ]` |
| **浅粉白短袄高光** | 胸口短袄与前探白毛滚边宽袖 ROI | 统计 RGB 均值、`>= 245` 三通道高亮占比及 `= 255` 裁顶率；检查牡丹绣纹与盘扣是否可辨（对照历史 `ASSET-REC-01` 22.66s 过曝警示 `93.5% / 44.3%`，原片自身大片死白即拦截） | `FAIL-002` | RGB 均值：`__/__/__`<br>`>=245`: `__%` / `=255`: `__%` | `[ ]` |
| **特效时间窗与脸袖暗隙** | `t < 2.00s`、`[2.00s, 3.50s)`、`t >= 3.50s` | 核查 `t < 2.00s` 与 `t >= 3.50s`（含 `3.50s` 边界帧）任意帧零特效纯黑；`[2.00s, 2.50s)` 峰值帧特效严格位于主体后方、面部与白毛袖口边缘存在黑色暗隙、无粗宽光带黏连、无四边硬裁切 | `FAIL-005` | `t<2.00s` 零特效：`[ ]`<br>`t>=3.50s` 零特效：`[ ]`<br>脸袖暗隙清晰：`[ ]` | `[ ]` |
| **角色身份与零偏拍表演预审** | 全 11 帧 + 完整原片播放 | 无三视图分屏、无多余手持道具、无串角变形；严格符合 `0.50s + 4.00s 严格八拍 + 0.50s` 零拍格偏移、合唇起收势、Beat 4 `35°` `3/4` 侧转与前后臂遮挡清晰、有眨眼与柔性滞后、无刚体转台自转、无高踢腿掀裙 | `FAIL-004`<br>`FAIL-006`<br>`FAIL-008` | 身份服饰一致：`[ ]`<br>零偏拍与微表情达标：`[ ]` | `[ ]` |
| **首末帧衔接比对** | `0.00s` 首帧 vs 末帧 | 比对人物中心位置、肩线朝向、双臂高度、合唇表情与黑底一致性，确认无首尾多余黑帧 | `FAIL-009` | 偏差记录：`________` | `[ ]` |

### A.3 不通过时的停查止损规则（自动重绘 = `0` 次硬红线）

1. **零自动重绘红线**：本首单严格锁定 `maxRedraws = 0`（自动重绘 `0` 次）。任何自动校验或人工原片预审不通过，**禁止自动重发、禁止自动补生、禁止自动扩成全七态**。
2. **故障与异常状态冻结**：若提交阶段发生超时或响应丢失（`SUBMITTING_UNKNOWN`），必须保持冻结与占款，严禁通过重绘绕过冻结；仅在独立核对人完成供应商对账签核并经 ALOK 单独审批后按规范处置。
3. **强制留痕与归因**：即使原片被拦截未上机，也必须按 `schemas/quality-report.schema.json` 落盘 `quality-report.json`（`deviceRecordingRef: null`、`source: "original"`、`issues`、`checks`、`reworkReasons`、包含本条真实实耗 `currency: "USD"` 的 `costs` 与关联 `failureCaseIds`），并按本清单 **C 节**归因矩阵判定零付费排查或向 ALOK 申请单项单变量实验。

---

## B. 实机验收清单（全项 `pending_device_test` · 严禁虚构签认）

> **状态声明**：当前全部硬件、编码、可视区、亮度与循环参数均处于 **`pending_device_test`（待实机签认）**。以下历史数据仅作首单导入候选基线，**不得**提前标为 `confirmed`，亦**不得**把历史 `thirdEdition` 的 `121` 帧 / `5,042 ms` 当作新片的强制帧数基线。

### B.1 历史候选参数与实机待签认项对照（全部 `pending_device_test`）

| 硬件 / 播放参数项 | 历史对照候选 A（`thirdEdition`） | 历史对照候选 B（`yixiV4`） | 本首单模型请求草案 | 实机状态 | ALOK 实机签认记录（待填写） |
| :--- | :--- | :--- | :--- | :---: | :--- |
| 设备型号 / 固件 / 记录编号 | 未记录 | 未记录 | 未签认 | `pending_device_test` | `deviceModel`: `________`<br>`firmwareVersion`: `________`<br>`measurementRef`: `________` |
| 容器与编码 | `mp4` / `hevc` (Main, 8.3–10.3 Mbps) | `mp4` / `h264` (High, 2.8–4.7 Mbps) | 待 `ffprobe` 实测 | `pending_device_test` | 原片直导成功：`[ ] 是 [ ] 否（转码规格：______）` |
| 分辨率与帧率 | `720×720` / `24 fps` | `960×960` / `24 fps` | `720p` (`1:1`) | `pending_device_test` | 缩放/裁切/掉帧情况：`________` |
| 像素格式与色彩范围 | `yuv420p (tv, bt709)` | `yuv420p (progressive)` | 待 `ffprobe` 实测 | `pending_device_test` | 是否发生黑位抬灰/色带：`[ ] 否 [ ] 是` |
| 音轨要求 | 含 `2 kb/s AAC LC` (44.1 kHz) | 无音轨 | `generateAudio: false` | `pending_device_test` | 实机导入结论：`[ ] 无音轨可播 [ ] 须补静音 AAC` |
| 可视区 `safeArea` | 未标定（“占高 70%”仅为创作设定） | 未标定 | 待实机边界片标定 | `pending_device_test` | `left`: `___` `top`: `___` `right`: `___` `bottom`: `___` |
| 设备亮度菜单与基线 | 9/21 报告缺数值（待确认） | 未记录 | 待 `EXP-003` 标定 | `pending_device_test` | 菜单项名：`________` 档位值：`________` |
| 文件绑定与触发映射 | 中文片名 | 英文状态编号 | 仅测单条 `STRONG` | `pending_device_test` | 绑定方式：`[ ] 文件名 [ ] 槽位 [ ] 清单`；报错码：`____` |
| `STRONG` 播放与循环契约 | 历史预览 `loop_or_transition` | `STRONG-01` | 拟验 `loop`（软衔接） | `pending_device_test` | `devicePlaybackMs`: `____` ms；`triggerLatencyMs`: `____` ms；是否强制硬循环：`[ ] 是 [ ] 否` |

### B.2 实拍归档强绑定表与可信登记表注入入口（对齐 `contracts.mjs` & `quality-cost.mjs`）

> **强校验与入口边界（避免误用默认演示 CLI 导致必败）**：
> 1. **默认 CLI 局限**：`node scripts/check-video-quality.mjs PROBE.json DEVICE.json [MANIFEST.json]` 仅加载包内固定哈希的合成演示登记表（`scripts/baselines/capture-archive-registry.json`，见 `contracts.mjs:315–327`）。**直接拿真实 8.1 的 9 字段实拍记录跑默认 CLI 必败**。
> 2. **正确校验入口（可信模块注入）**：真实 8.1 实拍验收必须将 9 字段真实实拍归档登记表（4 项归属 + 5 项 `captureArchive`）通过可信模块注入执行：
>    - 生产主链路：调用引擎 `engine/src/quality/quality-cost.mjs` 的 `inspectQuality({ ledger, id, directory, device, probe, storage, captureRegistry, measurement })`；
>    - Skill 离线复核：通过受控模块脚本调用 `checkVideoQuality(probe, device, manifest, captureRegistry)` 显式传入真实 `captureRegistry`，且 `device` 须为**独立的新建 8.1 `device-profile` JSON**（按冻结 `schemas/device-profile.schema.json` 完整填写七态占位与本次 8.1 新片 `STRONG` 实测帧数、时长与哈希，避免直接替换历史 `thirdEdition` 的 `STRONG` 单项触发基线校验拒绝）。

- [ ] **`deviceRecordingRef`**：不透明实拍归档别名（正则 `^[A-Za-z0-9][A-Za-z0-9._-]*$`，例如 `ASSET-REC-81-01`），待实拍归档后填写：`____________`
- [ ] **9 字段真实实拍归档登记条目（4 项归属 + 5 项 `captureArchive`，严禁占位符 `TBD`/`unknown`/`待补`）**：
  - 归属 4 字段：`logicalTaskId`、`attemptId`、`originalClipRef`、`state`（`"STRONG"`）与任务账本及原片逐字一致；
  - `captureArchive` 5 字段（须与登记表逐字段完全相等）：
    1. `assetAlias`（须与 `deviceRecordingRef` 严格一致）：`____________`
    2. `sha256`（实拍归档文件 64 位非退化小写十六进制 SHA-256）：`____________`
    3. `capturedAt`（合法 UTC 时间戳 `YYYY-MM-DDTHH:MM:SS(.sss)Z`）：`____________`
    4. `deviceModel`（非占位实机型号，须与 `device-profile.json` 一致）：`____________`
    5. `firmwareVersion`（非占位实机固件，须与 `device-profile.json` 一致）：`____________`
- [ ] **实机计时字段**：`triggerLatencyMs`（`t1 - t0`）`____` ms、`devicePlaybackMs`（`t3 - t1`）`____` ms、`impactLatencyMs`（`STRONG` 态显式为 `null`）
- [ ] **拍摄环境锁定记录**：环境光条件 `________`；固定机位距离与仰角 `________`；手机手动锁定曝光（ISO / 快门 / 白平衡）`________`
- [ ] **可信模块闭环校验**：通过上述可信模块注入入口完成 `inspectQuality` / `checkVideoQuality` 校验并落盘符合 `schemas/quality-report.schema.json` 的报告。

### B.3 单条三连播与九大维度实机复盘表

1. **单条三连播检查（循环接缝专项）**：
   - 将 `CHONGNIANG-V1 STRONG` 连续循环播放 **3 遍**，重点核对第 1→2 遍与第 2→3 遍交界处：
   - [ ] 末帧→首帧无明显站位跳变与正面朝向错位；
   - [ ] 节拍相位不断层、呼吸与衣饰落定衔接自然；
   - [ ] 无停帧卡顿、无黑屏闪烁、无亮度突变。
2. **九大维度现场肉眼 + 锁定曝光录像双轨打分**：
   - 严格按《03-全息视觉质检标准定稿》逐项填写：① 全息悬浮感、② 角色三维立体感、③ 空间纵深、④ 动作表现力（零拍格偏移）、⑤ 纯黑背景、⑥ 白衣过曝、⑦ 脚底倒影（与底座固有蓝光环分离）、⑧ 特效遮挡（精确 PTS `[2.00s, 3.50s)`）、⑨ 循环衔接。
   - 肉眼观感（`onSiteObservation`）与录像抽帧统计（`lockedExposureObservation`）分别落入 `checks[]` 与 `issues[]`，严禁混为一谈。

---

## C. 综合样片归因边界与转单变量对照实验（`EXP-001`–`EXP-009`）触发矩阵

> **综合样片归因声明（显式区分 8.x `EXP-006`）**：`docs/8.x` 第 155 行所列 `EXP-006` 属严格单变量实验设计；本次 8.1 按 ALOK 指示采取**综合样片优先**路线（同步验证设备共用纯黑防倒影约束、35° `3/4` 侧转立体层次、后置细弧光及 `0.5s + 4s + 0.5s` 精确八拍）。因此，**若 8.1 综合样片出现任一缺陷，严禁直接作出单变量因果归因**，必须先按原片/转码/设备/拍摄四层排查，再按本矩阵转入严格单变量对照实验（**先零付费、后付费；每次仅变 1 个受控变量；凡付费实验均须另行报 ALOK 审批**）。

| 观测到的问题现象 | 第一步分层排查（区分四环节） | 优先触发零付费实验（0 API 费） | 仍未解决时另行报批的付费单变量实验 |
| :--- | :--- | :--- | :--- |
| **背景灰幕 / 实拍紫亮光幕**（`FAIL-001`） | 核原片顶中亮度中位数与转码前后黑位对比 | 若原片已偏灰：触发 **`EXP-001`**（仅对本原片做背景清黑后处理，保留鞋底反光不变，验证光幕是否独立消失）；若原片纯黑则排查转码 `tv/pc` 与设备黑电平/环境光 | 若确认源自生成层语义/灰底诱导，另报批严格单变量版 **`EXP-006`**（固定动作与图源，仅调黑底约束或背景底色） |
| **脚底倒影 / 托盘亮台**（`FAIL-003`） | 对比原片鞋底 ROI 与设备底座固有蓝光环位置 | 若原片鞋底有反光：在纯黑基线上触发 **`EXP-002`**（仅擦除原片鞋底及下方反光），独立剥离原片倒影与硬件底座固有蓝光贡献 | 若生成层反复生出地板倒影，另报批强化无地面约束的严格单变量对照 **`EXP-006`** |
| **浅粉白短袄过曝死白**（`FAIL-002`） | 拆分原片直方图、现场肉眼观感与手机锁定曝光录像三者差异 | ① 优先触发 **`EXP-003`**（固定本片，仅逐档调节设备亮度菜单并记精确数值与肉眼观感）；<br>② 再触发 **`EXP-004`**（固定已标定亮度，仅对原片白衣区做局部亮部曲线压制） | 仅当原片自身已严重提亮裁顶且零费手段不足时，另报批 **`EXP-005`**（固定提示词与设备条件，仅替换 V1 原始图 vs V2 调暗图） |
| **强节奏扁平 / 复发刚体转台**（`FAIL-004`、`FAIL-008`） | 确认纯黑底已达标后，核查 Beat 3–5 身体侧转角与关节先后 | 无（属动作生成层问题，先留存原片与抽帧证据入案例库） | 固定黑底基线与图源，另报批 **`EXP-007`**（单变量改写强节奏 `3/4` 侧转与前后臂遮挡参数） |
| **特效越出 `[2.00s, 3.50s)` 或黏连白毛袖口/糊脸**（`FAIL-005`） | 检查 `[2.00s, 3.50s)` 边界帧与峰值帧脸/白毛袖口暗隙及实拍光学散射 | 可先零费对比高/低设备亮度下散射程度（联动 `EXP-003`） | 固定动作与黑底基线，另报批 **`EXP-008`**（单变量收窄特效体量、进一步后置拆层或测试无特效基线） |
| **明显偏拍 / 僵硬假笑 / 服饰动作冲突**（`FAIL-006`） | 逐拍核查 `0.5s + 4s + 0.5s` 对拍、口型开合、眨眼与裙袖物理穿模 | 无（先记问题时间点毫秒与抽帧证据入案例库） | 固定图源与模型，另报批 **`EXP-009`**（单变量强化表演微表情、节拍与服饰替代动作写法） |
| **三连播循环跳切超容忍**（`FAIL-009`） | 先由 ALOK 确认固件是否硬性要求像素级无缝循环 | 若固件允许淡入淡出/过渡切换则优先走固件切换策略 | 仅当实机签认必须硬循环时，另报批整套方案对照 **`EXP-012`**（单人正面锚点图 `first_frame` + `last_frame` 硬锁帧，属整套方案对照而非严格单变量） |
