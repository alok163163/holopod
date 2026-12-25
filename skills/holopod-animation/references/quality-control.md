# 质量检查、设备规格与复盘迭代规范（`quality-control.md`）

> **模块职责**：规范原片预审、上机对照实拍、三类时长独立核算、设备档案确认门禁（`urn:holopod:device-profile:v1`）与质检报告落盘（`urn:holopod:quality-report:v1`），保证所有问题可追溯、成本全计入、规则经实测后升级。

---

## 一、质检三大铁律

1. **生成成功 ≠ 验收合格**：供应商返回 `SUCCEEDED` 仅表示视频文件已产出，经验与成片在通过真机实拍复审前一律标记为未验证。
2. **原片与实拍分流、肉眼与录像分记**：严禁跳过原片预审直接归因设备，也严禁在无实拍归档引用时填写设备级问题或设备通过结论；实拍时须分别记录现场肉眼观感与手机锁定曝光录像表现。
3. **同条件单变量复测**：任何问题修复复测必须固定同一台 HoloPod、同一固件版本、同一亮度档位、同一环境光、固定机位与手动锁定曝光，每次仅变更 **1 个受控变量**（已显式标注的整套方案对照如 `EXP-012` 除外）。

---

## 二、两阶段视觉审查清单

### 阶段 A：原片与转码预审（`source: "original"`，上机前拦废片）
逐条核查起势帧、动作峰值帧、收势帧及完整播放：
1. **身份与服饰**：角色面容、头身比、发饰、衣褶、鞋履与 `character.json` 一致，无串角、无凭空道具、无三视图分屏。
2. **表演与微表情**：视线有落点，动作遵循眼→头→肩→手→衣饰滞后，无全程锁死僵硬张嘴笑（`FAIL-006`），无公仔转台式刚体旋转（`FAIL-008`）。
3. **黑底与反光**：角色外、腋下、脚下纯黑无灰幕与棚灯光柱（`FAIL-001`），鞋底无可见地板与镜面倒影（`FAIL-003`）。
4. **亮部与特效**：浅色/白色衣料褶皱与刺绣可辨、未大片裁顶死白（`FAIL-002`）；特效均为后置有形细物件、脸与袖口暗隙清晰、无宽光带黏连与越界裁切（`FAIL-005`）。
5. **媒体元数据实测**：实测容器、编码、分辨率、帧率、像素格式/色彩范围、解码总帧数、视频轨时长、容器时长与音轨有无，严禁从模型请求参数补写实际值。

### 阶段 B：真机上机实拍复盘（`source: "device"`）
1. **导入与绑定**：7/7 状态文件完整导入且冷启动正常播放，验证七条触发消息各自命中准确文件，记录导入报错码（如有）。
2. **可视区与全息悬浮感**：检查全画幅无裁切（按实机标定的 `safeArea` 复核）；对照已认可样片检查头后灰幕、脚下亮台（区分原片倒影与硬件底座蓝光）、白衣细节及立体遮挡可读性。
3. **循环、跨切与鼓点**：完整跑完单条三连播、同态互换、相邻渐变、跨级突变及 `BEAT` 单次打断/连击/回落，记录 `devicePlaybackMs`、`triggerLatencyMs`、`impactLatencyMs`。

---

## 三、设备档案规范与确认门禁（对齐 `urn:holopod:device-profile:v1`）

### 1. 两组历史实测编码基线（仅作对照基线，非最终硬规）

| 历史样本组 | 容器与编码 | 分辨率与帧率 | 像素格式与色彩 | 音轨 | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `historicalEncodings.thirdEdition`（历史对照批次 `HIST-V3-720P-BATCH`，7 段） | `mp4` / `hevc` | `720×720` / `24 fps` | `yuv420p / tv / BT.709` | `aac`（2 kb/s） | 帧数 121/169/121/145/121/145/97 |
| `historicalEncodings.yixiV4`（历史对照批次 `HIST-V4-960P-BATCH`，6 段） | `mp4` / `h264` | `960×960` / `24 fps` | `yuv420p(progressive)` | `none` | 均 121 帧 / 容器 5.04s |

### 2. 三类时长独立核对（`states.<STATE>`）
每态必须分别保存并核对：
- **模型请求与回报**：`modelRequestSeconds`（整数秒）、`providerReportedDurationMs`（缺失填 `null`）
- **实际导出文件**：`fileName`（正则 `^[^/\\]+[.]mp4$`，七态不可重名）、`fileSha256`、`exportFrames`（`1..1800`）、`exportDurationMs`（`8..15000`，恒帧率下与 `round(exportFrames * 1000 / fps)` 允许 `<= 1 ms` 舍入差）、`containerDurationMs`（须满足 `containerDurationMs + 10 >= exportDurationMs`）
- **实机播放与延迟**：`devicePlaybackMs`、`triggerLatencyMs`、`impactLatencyMs`（未测填 `null`；若 `impactLatencyMs !== null`，须满足 `triggerLatencyMs !== null`、`impactLatencyMs >= triggerLatencyMs`、`devicePlaybackMs !== null` 且 `impactLatencyMs - triggerLatencyMs <= min(devicePlaybackMs, exportDurationMs)`）

### 3. `status = "confirmed"` 实机签认门禁
在完成真机签认前，`device-profile.json` 必须保持 `status: "pending_device_test"`。仅当以下条件**全部满足**时方可升为 `"confirmed"`：
1. `deviceModel`、`firmwareVersion`、`measurementRef` 均为非空字符串；
2. `safeArea` 四值（`left`/`top`/`right`/`bottom`）全部为 `0..1` 有效数值且 `left < right`、`top < bottom`；
3. 全部 7 个状态均已实测 `devicePlaybackMs > 0` 且 `triggerLatencyMs !== null`；
4. `states.BEAT.impactLatencyMs !== null`。

---

## 四、`quality-report.json` 字段与强校验约束（对齐 `urn:holopod:quality-report:v1`）

`schemas/quality-report.json` 启用 `additionalProperties: false`，全部 11 个根字段必填：

| 字段名 | 类型与枚举 | 强校验与填写要求 |
| :--- | :--- | :--- |
| `reportId` | `string`（ID 正则） | 质检报告唯一编号，如 `QC-2026-001` |
| `logicalTaskId` | `string`（ID 正则） | 必须存在于关联任务账本中 |
| `attemptId` | `string`（ID 正则） | 必须对应该逻辑任务下 `status === "SUCCEEDED"` 的成片尝试 |
| `originalClipRef` | `string`（ID 正则） | 离线原片归档不透明引用 |
| `deviceRecordingRef` | `string \| null` | 离线实拍归档不透明引用；**只要 `issues` 含 `source: "device"` 或 `checks` 含 `source: "device"` 且 `result !== "pending"`，本字段严禁为 `null`**，且在 `scripts/check-video-quality.mjs` 中须同步通过实拍归档登记表绑定（`logicalTaskId` + `attemptId` + `originalClipRef` + `deviceRecordingRef`）及 `PROBE.captureArchive`（`assetAlias`、`sha256`、`capturedAt`、`deviceModel`、`firmwareVersion`）校验 |
| `issues` | `object[]`（可为空数组） | 每项含 `source`（`"original" \| "device"`）、`timeMs`（相对该素材开头整数毫秒 `>= 0`）、`detail` |
| `checks` | `object[]`（`minItems: 1`） | 每项含 `item`、`result`（`"pass" \| "fail" \| "pending"`）、`source`（`"device" \| "original"`） |
| `reworkReasons` | `string[]`（可为空数组） | 返工原因列表，须指向可执行单变量调整 |
| `costs` | `object[]`（可为空数组） | 每项含 `attemptId`（须归属同一 `logicalTaskId`）、`category`（`"generation" \| "rework" \| "labor" \| "storage"`）、`currency`（`"CNY" \| "USD"`）、`amountMinor`（最小货币单位整数 `>= 0`）、`basis`；**必须如实包含失败与返工成本** |
| `retests` | `object[]`（可为空数组） | 每项含 `recordingRef`、`conditions`（单变量对照条件）、`result`（`"pass" \| "fail" \| "pending"`）、`observation` |
| `failureCaseIds` | `string[]`（可为空数组） | 关联失败案例编号（如 `FAIL-001`、`FAIL-002`） |

---

## 五、交付门槛与规则迭代闭环

- **单角色完整交付门槛**：7/7 状态文件可导入、7/7 触发映射准确、每态完成原片与实拍逐项评审并落盘 `quality-report.json`。
- **经验升格闭环**：发现问题 → 录入 `examples/失败案例/` 并提出候选假设 → 设计并审批 `examples/对照实验/` 单变量对照 → 同机同条件上机复测 → 结论证实后更新对应 `references/*.md` → 用历史成功与失败样本做回归验证 → 写入 `CHANGELOG.md` 发布新版本。
