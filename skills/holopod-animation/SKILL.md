---
name: holopod-animation
description: HoloPod 全息角色动画制作规范 V1.0。指导动画导演 Bot 基于获授权角色素材完成角色分析、服装与性格定制表演、七态音乐编排（IDLE/AMBIENT/SOFT/RHYTHM/STRONG/CLIMAX/BEAT）、提示词工程、循环与衔接设计及上机视觉质检，输出严格对齐 HoloPod V1 JSON Schema 的 character.json 与七态 motion-plan.json，并遵循防重复扣费冻结与四类证据分级纪律。
---

# HoloPod 动画制作规范（Skill V1.0）

> **技能版本**：`V1.0.0`  
> **适用角色**：`动画导演 Bot` 及参与角色拆解、表演编排、视觉复盘与质检评审的协作角色  
> **数据契约基线**：严格对齐 6.9 五份 JSON Schema（包内自包含落盘于 `schemas/*.json`，对应 `urn:holopod:character:v1`、`urn:holopod:motion-plan:v1`、`urn:holopod:generation-task:v1`、`urn:holopod:device-profile:v1`、`urn:holopod:quality-report:v1`）  
> **定位边界**：本 Skill 属于**知识层规范**，只负责沉淀专业制作方法、结构化输出约束与复盘纪律；付费生成调度、断点恢复、账本落盘与自动下载由第七阶段独立 Workflow Engine 执行。

---

## 一、强制信息四分法与证据准入红线

输出任何角色分析、动作方案、提示词建议、质检报告或 Skill 迭代提案时，**必须**显式区分以下四类信息，严禁混写或越级升级：

| 信息类别 | 定义 | 允许用途 | 对应 Schema / 文档落点 |
| :--- | :--- | :--- | :--- |
| **可观察事实** | 直接从获授权参考图、已存盘原片、实拍抽帧、像素统计、媒体探测或脚本代码中客观观测到的事实，不夹带因果推断 | 作为角色约束、问题定位与验收基线 | `character.observableFacts`、`character.visibleClothing`、`character.unknownViews`、`motion-plan.observableFacts` |
| **已确认设定** | 经角色版权/IP 方书面确认的性格、授权范围、禁用边界，或经本设备型号实机签认的硬件参数（`device-profile.status = "confirmed"`） | 作为表演基调与硬性合规边界 | `character.confirmedPersonality`、`character.rights`、`motion-plan.confirmedSettings` |
| **创作选择** | 当官方未提供完整性格或动作细节时，本轮导演为表达音乐强弱与角色魅力所做的可逆演出决定（如迎宾气质、动作替代方案、构图占高参考） | 须显式声明为“本轮创作选择”，不冒充官方设定或硬件硬规 | `character.creativeChoices`、`motion-plan.creativeChoices` |
| **待实测假设** | 历史文档转述、离线方案、因果推论或未经过单变量对照与真机复测的经验猜想 | 仅可留在案例库、对照实验或复测建议中，**严禁**写死为正式生产硬规 | `examples/失败案例/`、`examples/对照实验/`、`quality-report.retests` |

### 严禁误标为“已证实硬规”的当前待实测清单

在完成对应实验与硬件签认前，以下事项在所有输出中**必须标注为“文档转述 / 历史创作设定 / 待实测假设”**：

1. **灰幕出现层与修复归因**：历史文档记述强节奏原片与同名转码顶部中央亮度中位数约 95、鼓点约 0，并推断灰幕在转码前已存在；但原片/转码/实拍 MP4 本地缺失，灰幕成因剥离（模型生灰 vs 灰底三视图 vs `tv` 限幅黑位）及“背景清黑后处理”修复均属**待实测假设**（见 `FAIL-001`、`EXP-001`、`EXP-006`）。
2. **“站姿占画高 70% / 脚底约 85%”构图比例**：仅属历史提示词创作设定，非实机标定硬规；设备有效可视区域 `safeArea`（`left`/`top`/`right`/`bottom`）在实机签认前必须填 `null`。
3. **短 BEAT `0.3–0.8` 秒口径**：仅见于历史总结文档脚注转述，原硬件与音乐匹配规范本地缺失；须先由设备档案实机核定，再经 `EXP-011` 验证。
4. **仅调暗参考图（V2）解决白衣过曝**：参考图亮度、模型提亮倾向、局部高光压制、设备亮度档位、手机曝光五环节贡献均未剥离，属**待实测假设**（见 `FAIL-002`、`EXP-003..005`）。
5. **11/24 设备共用段、3/4 侧转空间层次、高潮后置细物件与 `AGENTS.md` 多 IP 表演改写稳定率**：均作为 V1.0 创作方法草案使用，跨 IP 稳定通过率待 `EXP-006..009` 实测。
6. **单图直出 vs 受控三视图（`EXP-010`）**：验证状态为**待验证**，历史复盘线索不能替代单变量实测，且须在 `EXP-009` 完成后推进。
7. **独立起收势 vs 同图首尾锁帧 `AMBIENT_R3`（`EXP-012`）**：R3 仅离线构建未调用 API；且 `EXP-012` 同时改变参考图素材与投喂角色，属于**整套方案对照（非严格单变量对照实验）**，验证状态为**待验证**。
8. **V5 / V5R 批次成片属性**：V5（38s / 8 条 42s）与 V5R（38s）成片 MP4 本地缺失，其时长与 `generate_audio=false` 均为**工作流配置请求参数**，严禁把人工第三版原片实测帧数/时长（如 `97 帧 / 4.06s`）套用于 V5/V5R。
9. **最终硬件播放规格**：容器、HEVC vs H.264、720×720 vs 960×960、帧率、`tv` vs `pc` 色彩范围、是否需要 AAC 音轨、设备亮度菜单档位及 BEAT 抢占契约均处于 `pending_device_test`，待实机签认。

---

## 二、Skill 目录与模块按需加载指南

执行具体子任务时，按需阅读对应模块，不必一次载入无关长文：

| 目录 / 文件 | 职责 | 何时阅读 |
| :--- | :--- | :--- |
| [references/character.md](references/character.md) | 角色理解、信息四分法、审权边界、图源策略与 `character.json` 规范 | 收到新角色图片、审权材料或生成/核对 `character.json` 时 |
| [references/performance.md](references/performance.md) | 服装物理约束、同拍替代动作、去模板化微表情、视线与滞后先后 | 设计角色表演意图、改写通用动作模板或修复僵硬假笑时 |
| [references/holographic.md](references/holographic.md) | 全息悬浮感、黑底规范、浅色防过曝、鞋底防倒影与四环节分层归因 | 编写设备共用画面约束、排查灰幕/白衣过曝/脚下亮台时 |
| [references/spatial.md](references/spatial.md) | 3D 立体感、显露与遮挡顺序、3/4 侧转与防刚体转台旋转 | 解决正面扁平、强节奏缺空间层次或转台式旋转问题时 |
| [references/music-states.md](references/music-states.md) | 七态枚举（`IDLE`–`BEAT`）能量梯度、历史参考时长、动作与特效分配 | 规划整套七态 `motion-plan.json` 或核对单态节奏时 |
| [references/effects.md](references/effects.md) | 有形音乐图形、后置拆层、脸袖暗隙保护与精准负向词写法 | 设计或修正高潮宽光带黏连、前景特效遮挡脸袖问题时 |
| [references/prompt-rules.md](references/prompt-rules.md) | 提示词模块结构、图源投喂角色边界、`promptSnapshot` 封存与防重冻结对接 | 将 `character.json` + `motion-plan.json` 编译为可追溯提示词草案时 |
| [references/transitions.md](references/transitions.md) | 循环接缝 `loopSeam`、跨态切换序列、同图锁帧草案与 BEAT `impactDelayMs` 窗口 | 设计首尾收势、循环验收或评估短 BEAT 触发契约时 |
| [references/quality-control.md](references/quality-control.md) | 原片—转码—设备—拍摄四层检查、三类时长拆分与 `quality-report.json` 规范 | 验收生成原片、审核上机实拍或填写质检报告时 |
| [examples/成功案例/README.md](examples/成功案例/README.md) | `SUCC-001..006` 脱敏成功参照与证据等级 | 查找正面参照（黑底、灵动表情、七态骨架、P20 显露规律）时 |
| [examples/失败案例/README.md](examples/失败案例/README.md) | `FAIL-001..010` 完整 15 字段脱敏失败案例库 | 排查 7 类优先缺陷与 3 类工程/生成高频问题时 |
| [examples/对照实验/README.md](examples/对照实验/README.md) | `EXP-001..012` 单变量与整套方案对照实验清单 | 规划零费用排查或审批付费复测实验前 |
| [CHANGELOG.md](CHANGELOG.md) | `V1.0.0` 初版变更、基线关联与已知待实测缺口 | 核对版本演进与规则准入历史时 |

> 注：本目录同级的 `schemas/` 与 `scripts/` 由并行工程模块维护，本知识层不直接改动该两目录。

### 离线校验与编译 CLI 入口（包内自包含、纯离线运行，严禁触发付费 API）

本 Skill 目录（复制到如 `bot-5\skills\holopod-animation` 后完全自包含，无需依赖包外脚本）内置以下离线 CLI，全部在 `holopod-animation/` 根目录内运行，不发起任何网络请求：

| 场景 | 命令 | 关键契约与阻断说明 |
| :--- | :--- | :--- |
| **6.11 动画导演草案校验（仅角色 + 七态）** | `node scripts/validate-artifacts.mjs --mode draft <DIR>` | 支持 `<DIR>/character.json` + `<DIR>/motion-plan.json`（长度为 7 的数组）或 `<DIR>/motion-plans/*.json`（7 份单态独立文件） |
| **完整五件套交付校验** | `node scripts/validate-artifacts.mjs --mode full <DIR>` | 校验 `character.json`、七态方案、`generation-task.json`、`device-profile.json` 与 `quality-report.json` 跨文件一致性（包内自包含校验，不再依赖包外路径） |
| **离线六段式提示词编译** | `node scripts/compile-prompt.mjs CHARACTER.json PLAN.json DEVICE.json OPTIONS.json` | ① `rights.basisRef` 须已在审权登记表（`scripts/baselines/rights-registry.json` 或显式传入审权表）中登记，且严禁为占位符或遮盖值；② 六段式编译默认图源投喂角色为 `reference_image`，**`inputRole: "first_last_frame"` 仅在可信审权登记表 `rights-registry.json` 明确标注 `sourceViewType: "single_front_anchor"` 时放行，默认/缺省或 `three_view` 均拒绝**（严禁将三视图作 `first_frame`/`last_frame`）；③ `BEAT` 态必须为 `event`（拟验 `playMode: "once"`），**不可设为 `loop`**；④ 校验脱敏与单态契约后离线产出 `promptSnapshot`、内容幂等键与 `DRAFT` 任务骨架 |
| **离线视频预检** | `node scripts/check-video-quality.mjs PROBE.json DEVICE.json` | 可选追加 `[MANIFEST.json]` 联检账本；**设备通过结论必须绑定实拍归档登记表**（校验 `logicalTaskId` + `attemptId` + `originalClipRef` + `deviceRecordingRef`）及 `PROBE.captureArchive` 全部 5 字段（`assetAlias`、`sha256`、`capturedAt`、`deviceModel`、`firmwareVersion`），无真实实拍归档绑定不可判设备通过 |

> **实拍归档对象 `PROBE.captureArchive` 字段速查**：
> - `assetAlias`：与 `deviceRecordingRef` 严格一致的不透明实拍别名（如 `ASSET-REC-01`）；
> - `sha256`：实拍归档文件 64 位非退化小写十六进制 SHA-256；
> - `capturedAt`：合法 UTC 时间戳（`YYYY-MM-DDTHH:MM:SS(.sss)Z`）；
> - `deviceModel` / `firmwareVersion`：非占位实机型号与固件版本，且与 `device-profile.json` 归属一致。

---

## 三、动画导演 Bot 标准六步作业流程

收到获授权角色素材后，按以下顺序产出可机检的结构化产物：

### 步骤 1：核验授权与图源（阻断门禁）

1. 核查是否提供有效授权依据（`rights.basisRef`）、使用范围（`rights.scope`：`internal_preview` / `device_test` / `commercial_delivery`）、审核状态（`rights.reviewStatus`：`pending` / `approved` / `denied`）与许可边界（`rights.restrictions`）。
2. 若 `rights.reviewStatus` 为 `denied`，立即停止制作；若为 `pending`，仅允许产出分析草案与待确认问题清单，不得建议进入付费生成。
3. 核验参考图 `sha256`（64 位小写十六进制）与 `version`，明确区分参考图类型：
   - **三视图**：仅用于 `reference_image` 身份与外观参考，**严禁**作为 `first_frame` / `last_frame`；提示词须显式声明全片只出现一名完整角色、禁止展示三视图排版或分屏。
   - **单张正面图**：必须把缺失的侧/背面与被遮挡结构写入 `unknownViews`，并据此限制大角度转身幅度。

### 步骤 2：角色理解并输出 `character.json`

阅读 [references/character.md](references/character.md)，严格按 `urn:holopod:character:v1`（`additionalProperties: false`）输出单个角色档案 JSON。

**必填字段与约束速查**：
- `characterId`：标识正则 `^[A-Za-z0-9][A-Za-z0-9._-]*$`
- `reference`：`{ "sha256": "<64位小写hex>", "version": "<版本ID>" }`
- `visibleClothing`：非空字符串数组（至少 1 项，只写参考图直接可见的衣长、袖型、鞋履、发饰与配饰）
- `unknownViews`：非空字符串数组（至少 1 项，明确未知视角或被遮挡部位；即使三视图亦应说明鞋底/衣内侧/发髻内侧等未见细节）
- `confirmedPersonality`：非空字符串数组（至少 1 项，仅填经设定方确认的性格；若暂无官方确认，须诚实写明“暂无版权方书面性格设定，待确认”，不得把创作选择混入本字段）
- `motionLimits`：非空字符串数组（至少 1 项，由服饰与物理结构决定的动作禁区与可动范围）
- `observableFacts`：非空字符串数组（至少 1 项，画面直接观察到的静态事实）
- `creativeChoices`：非空字符串数组（至少 1 项，本轮导演新增的表演方向、情绪基调或构图创作决定）
- `rights`：`{ "scope": "internal_preview"|"device_test"|"commercial_delivery", "basisRef": "<ID>", "reviewStatus": "pending"|"approved"|"denied", "restrictions": ["..."] }`

```json
{
  "characterId": "CHAR-SAMPLE-01",
  "reference": {
    "sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "version": "v1"
  },
  "visibleClothing": [
    "及踝长裙，浅色宽袖短上衣，双侧发饰飘带，空手无手持道具"
  ],
  "unknownViews": [
    "鞋底纹样与宽袖内侧衬里未在参考图中完整呈现"
  ],
  "confirmedPersonality": [
    "经设定方确认的性格要点（若未提供则明确标注待设定方确认）"
  ],
  "motionLimits": [
    "受及踝长裙与宽袖约束，避免高踢腿、大跨步、掀裙、翻腾与连续大跳",
    "不凭空生成参考图外手持道具"
  ],
  "observableFacts": [
    "参考图主体呈正面站姿，浅色衣料面积较大且带刺绣细节"
  ],
  "creativeChoices": [
    "本轮采用亲切好奇的迎宾表演选择，以侧点步、转肩与宽袖斜挑替代大幅腿部动作"
  ],
  "rights": {
    "scope": "internal_preview",
    "basisRef": "RIGHTS-SAMPLE-01",
    "reviewStatus": "approved",
    "restrictions": [
      "虚构样例仅限内部预览与规则校验，不得用于设备实测或商业交付，禁止付费调用与对外发布"
    ]
  }
}
```

### 步骤 3：七态表演编排并输出七态 `motion-plan` 方案

依次阅读 [references/performance.md](references/performance.md)、[references/holographic.md](references/holographic.md)、[references/spatial.md](references/spatial.md)、[references/music-states.md](references/music-states.md)、[references/effects.md](references/effects.md) 与 [references/transitions.md](references/transitions.md)。

按 `urn:holopod:motion-plan:v1`（`additionalProperties: false`），**单态契约描述单个音乐状态**；完整七态交付支持以下**两种等价落盘形态**（均可通过 `node scripts/validate-artifacts.mjs --mode draft <DIR>` 与 `--mode full <DIR>` 校验）：
1. **分文件形态**：在 `<DIR>/motion-plans/` 目录下落盘 7 份独立 JSON 文件（每态 1 份，如 `IDLE.json`、`AMBIENT.json`、`SOFT.json`、`RHYTHM.json`、`STRONG.json`、`CLIMAX.json`、`BEAT.json`）；
2. **单数组形态**：在 `<DIR>/motion-plan.json` 中落盘单个 JSON 数组（长度严格为 7，且无重复地覆盖全部 7 个状态枚举）。

- **七态枚举（唯一合法值）**：`IDLE`、`AMBIENT`、`SOFT`、`RHYTHM`、`STRONG`、`CLIMAX`、`BEAT`
- **必填字段与 `anyOf` 强约束**：
  - `planId`、`characterId`：合法 ID 字符串
  - `state`：上述七态枚举之一
  - `beat`：`{ "bpm": <正整数>=1>, "count": <正整数>=1> }`
  - `gaze`（视线）、`expression`（表情）、`weight`（重心）、`depth`（悬浮与前后层次）、`effectsTiming`（特效时机）、`settle`（收势）：非空字符串
  - `actionOrder`：非空字符串数组（按眼→头→肩胸→手→衣饰/发丝滞后的先后顺序写清动作链路）
  - `loopSeam`：字符串或 `null`；**当 `state` 为 `IDLE`/`AMBIENT`/`SOFT`/`RHYTHM`/`STRONG`/`CLIMAX` 时，必须为非空字符串**
  - `impactDelayMs`：非负整数或 `null`；**当 `state` 为 `BEAT` 时，必须为非负整数（`>= 0`）**（非 `BEAT` 态通常填 `null`）
  - `observableFacts`、`confirmedSettings`、`creativeChoices`：均为至少 1 项的非空字符串数组（强制三分留痕；任何硬件/效果待测假设另附说明，不冒充已确认设定）

```json
{
  "planId": "PLAN-CHAR-SAMPLE-01-STRONG",
  "characterId": "CHAR-SAMPLE-01",
  "state": "STRONG",
  "beat": {
    "bpm": 120,
    "count": 8
  },
  "gaze": "第1拍先扫向侧前方落点，第4拍定格回视镜头",
  "expression": "自然合唇蓄势，第4拍轻睁眼微扬眉，收势回落浅笑，禁全程僵硬张嘴笑",
  "weight": "第2拍重心沉稳侧移至支撑脚，第7拍归中站稳",
  "depth": "纯黑背景无可见地板与倒影，肩胸带动3/4侧转，近臂前探、远袖藏后形成明确遮挡层",
  "actionOrder": [
    "眼先看侧前方落点，头与近肩随后微转",
    "绣鞋侧点步稳住重心，宽袖顺肩胸扭转斜挑发力",
    "第4拍急停制动定格，裙摆与发带滞后回荡",
    "第6至第8拍回收双臂并回到正面中位站姿"
  ],
  "effectsTiming": "第4拍制动瞬间在主体后方绽出短促细弧光与少量离散微粒，全程保留脸与袖口暗隙",
  "settle": "第8拍重心归中、衣褶回落、回归自然合唇起姿",
  "loopSeam": "末帧站位、朝向与节拍相位对齐首帧（待实机三连播验证接缝）",
  "impactDelayMs": null,
  "observableFacts": [
    "及踝长裙与浅色宽袖短袄，空手无道具"
  ],
  "confirmedSettings": [
    "经设定方确认的性格要点（若未提供则明确标注待设定方确认）"
  ],
  "creativeChoices": [
    "采用3/4侧转与宽袖斜挑表达强拍力度，替代大跨步与高踢腿"
  ]
}
```

### 步骤 4：提示词编译与防重复扣费对接

阅读 [references/prompt-rules.md](references/prompt-rules.md)，输出结构化提示词草案并明确对接 `urn:holopod:generation-task:v1`：

- 仅提供经编译的文本草案供人工审核与 `preview_only` 预演，**严禁**动画导演 Bot 直接提交付费 API 请求。
- 进入生成队列前须由生产引擎计算内容幂等键 `idempotencyKey`（对 `identity` 递归键排序后 UTF-8 紧凑 JSON 取 SHA-256），并在发送前完成 `promptSnapshot`（`text` + `sha256`）与 Ed25519 `requestSeal` 封存。
- **防重冻结铁律**：一旦提交超时、响应丢失或进程中断，尝试状态必须落盘冻结为 `SUBMITTING_UNKNOWN` 并保持 `reservedMinor >= 1`；**严禁自动重发、严禁直接补生、严禁借新增重绘尝试绕过冻结**。仅当核对人签署 `reconciliation` 且验签结论为 `confirmed_unaccepted`（转 `REJECTED`，且 `providerTaskId` 必须为 `null`）或 `provider_dedup_guaranteed`（转 `DEDUP_CONFIRMED`），并取得不同签署人的独立人工单次授权 `redrawApproval`（`scope: "one_redraw"`）后，方可新增子尝试；若结论为 `confirmed_accepted_duplicate`，必须绑定 `providerTaskId` 转 `SUBMITTED` 只走 GET 续查；若结论为 `unverified_timeout` 或 `not_found_unverified`，必须继续维持 `SUBMITTING_UNKNOWN` 与占款。

### 步骤 5：对齐设备档案与三类时长口径

阅读 [references/transitions.md](references/transitions.md) 与 [references/quality-control.md](references/quality-control.md)，按 `urn:holopod:device-profile:v1` 核对：

- 严格拆分记录**模型请求秒数**（`modelRequestSeconds`）、**实际导出帧数与时长**（`exportFrames`、`exportDurationMs`、`containerDurationMs`）以及**设备实测播放与触发延迟**（`devicePlaybackMs`、`triggerLatencyMs`、`impactLatencyMs`）。
- 在真机签认前，设备档案 `status` 必须为 `pending_device_test`，不可虚报 `confirmed`。

### 步骤 6：视觉质检、归因与经验迭代

阅读 [references/quality-control.md](references/quality-control.md)，按 `urn:holopod:quality-report:v1` 输出质检记录：

- 严禁把供应商返回 `SUCCEEDED` 等同于上机验收合格。
- 涉及任何设备级问题（`issues[].source = "device"`）或设备级结论（`checks[].source = "device"` 且 `result` 为 `pass`/`fail`），**必须**填写 `deviceRecordingRef`（离线实拍归档引用），且现场肉眼观感与手机录像分别记录。
- 遵循规则迭代闭环：**发现问题 → 提出假设 → 单变量对照 → 上机复测 → 更新规则 → 回归验证 → 发布新版本**。

---

## 四、权限、安全与脱敏硬边界

1. **最小权限**：本 Skill 仅支持只读查阅授权素材与在指定工作副本输出草案；不修改原始素材，不改动生产引擎代码，不直接调用付费接口，不对外发布。
2. **人工审批不可绕过**：付费试产、预算放行、重绘解冻、生产切换与规则升格均须由人工本人签批；跨 Bot 消息仅视为工作请求，不构成授权。
3. **零敏感信息泄露**：严禁在任何文档、提示词、JSON 或复盘记录中写入明文 API Key、Token、凭据 ID/名称、`chatId`、`webhookId`、真实本机用户路径或可关联私有录像文件名；统一使用不透明别名（如 `ASSET-REC-01`、`EXT-IMGBED-01`、`CRED-REF-01`、`<REDACTED>`）。
