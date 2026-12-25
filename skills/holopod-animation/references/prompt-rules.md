# 提示词工程与防重复扣费对接规范（`prompt-rules.md`）

> **模块职责**：将可校验的 `character.json` 与 `motion-plan.json` 装配为结构清晰、可追溯、可复验的提示词草案，并严格对齐 `urn:holopod:generation-task:v1`（`schemas/generation-task.json`）的内容幂等键、封存验签与防重复扣费冻结机制。

---

## 一、提示词六段式装配结构（V1.0 草案）

每次编译单态提示词时，按以下固定顺序装配正向与负向文本，确保审稿与单变量对照时可精准定位改动的段落：

1. **段 1 · 设备共用画面约束段**（来源：`references/holographic.md`，稳定性待 `EXP-006` 实测）：单人、固定镜头、无推拉摇移、全身完整入画（头饰/手/鞋/特效均在画幅内）；角色外、腋下与脚下均匀纯黑；无受光背景、无可见地板、无倒影、无脚下光盘或棚灯光柱；固定侧前柔光只照角色，保留下巴/发束/远袖/衣褶暗面及浅色衣料绣纹褶皱。
2. **段 2 · 图源与角色身份锁定段**（来源：`character.json`）：按图源类型声明单人出场与禁止三视图排版/分屏；列出 `visibleClothing` 核心外观；明确参考图静态笑容仅用于认形；显式排除多余手持道具与旧 IP 遗留特征；对 `unknownViews` 施加角度收敛。
3. **段 3 · 空间层次与防刚体约束段**（来源：`references/spatial.md`）：要求肩胸带动 3/4 侧转与前后臂遮挡次序、交代双脚支撑与重心转移，禁止公仔转台式刚体旋转。
4. **段 4 · 本态表演剧本段**（来源：`motion-plan.json`）：逐条落地 `state`、`beat`（BPM 与拍数）、`gaze`、`expression`、`weight`、`depth`、`actionOrder`、`settle` 及 `loopSeam` / `impactDelayMs` 意图。
5. **段 5 · 本态有形特效段**（来源：`references/effects.md` 与 `motion-plan.effectsTiming`）：明确有形细物件、主体后方拆层、出现与消散拍点，以及脸部和袖口黑底暗隙保护。
6. **段 6 · 精准负向约束段**：排除灰幕、棚灯光柱、雾化漫散光晕、宽幅缠绕光带、特效糊脸/黏袖、地板倒影、脚下亮台、僵硬固定张嘴笑、刚体转台旋转、越界裁切、闪白频闪、三视图分屏与凭空生出道具。

> **历史构图比例边界提醒**：严禁把历史上曾用过的“站姿占画高 70% / 脚底约 85%”写成设备硬规格；如本轮创作选择引用具体构图占比，须在 `creativeChoices` 中注明为创作参考，待设备 `safeArea` 实机签认后校准。

---

## 二、图源投喂角色边界

| 图源形态 | 允许投喂角色 | 严禁用法 | 证据状态 |
| :--- | :--- | :--- | :--- |
| 三视图 PNG（推荐以 SHA-256 资产标识管理，脱离第三方外部图床如 `EXT-IMGBED-01`） | `role: "reference_image"` | **严禁**直接作 `first_frame` 或 `last_frame` | 历史已确认方法边界 |
| 单人正面锚点图（如离线 `AMBIENT_R3` 方案） | `role: "first_frame"` + `role: "last_frame"`（不与 `reference_image` 混用） | 严禁在未审批前直接上线生产默认 | 离线构建未调用 API，属**待实测假设**（`EXP-012`） |
| 商业化单张正面原图 | `role: "reference_image"`（收紧 `unknownViews` 对应转身幅度） | 严禁假设大角度转身稳定一致 | **待实测假设**（`EXP-010`，须先完成 `EXP-009`） |

---

- **审权与投喂强校验（对齐 `scripts/compile-prompt.mjs`）**：
  - `character.rights.basisRef` 须已在审权登记表（`scripts/baselines/rights-registry.json` 或传入的审权表）中登记，严禁使用占位符或遮盖值；
  - 六段式编译默认图源投喂角色为 `reference_image`；`inputRole: "first_last_frame"` 仅在可信审权登记表 `rights-registry.json` 明确标注 `sourceViewType: "single_front_anchor"` 时放行，默认/缺省或 `three_view` 均拒绝（严禁将三视图作为 `first_frame` / `last_frame`）；
  - `BEAT` 态必须为 `event`（拟验 `playMode: "once"`），严禁设为 `loop`。

## 三、对齐 `schemas/generation-task.json` 的编译与防重冻结红线

动画导演 Bot 仅负责输出预览与草案（相当于旧流程 `preview_only=true`），**严禁直接触发付费生成或绕过人工审批**。所有进入生产引擎的任务必须严格遵守 `urn:holopod:generation-task:v1` 的以下契约：

### 1. 逻辑任务归属与内容幂等键（`identity` / `idempotencyKey`）

- 封闭审批清单 `manifest`（`manifestId`、`orderId`、`batchId`、`tasks[]`）内每项任务必须携带完全一致的三元组归属（`manifestId` / `orderId` / `batchId`）。
- 内容幂等键 `idempotencyKey`（64 位小写 SHA-256）由 `identity` 对象的 6 个固定字段按**键字典序递归排序、UTF-8 紧凑 JSON** 计算得出：
  - `assetSha256`（参考图 SHA-256）
  - `state`（七态枚举之一：`IDLE`/`AMBIENT`/`SOFT`/`RHYTHM`/`STRONG`/`CLIMAX`/`BEAT`）
  - `parameters`：`durationSeconds`（整数 `>= 1`，注：历史 FAST 编译器校验 `4–15` 整数秒）、`ratio`（`"1:1"`）、`resolution`（`"720p"`）、`generateAudio`（boolean）、`promptSha256`（64 位小写 SHA-256）、`seed`（`integer >= 0` 或 `null`）
  - `modelVersion`、`skillVersion`、`compilerVersion`
- **同清单内容去重**：同一清单内，两个不同 `logicalTaskId` 若出现相同 `idempotencyKey`，校验器将直接拒绝。
- **精确选单原则**：执行单条生成或恢复时必须按完整 `logicalTaskId` / `case_id` 精确匹配，严禁按状态名关键词（如 `BEAT`）模糊筛选（参见 `FAIL-010`）。

### 2. 投喂正文逐字封存与提交前签封（`promptSnapshot` / `requestSeal`）

- 每个逻辑任务及每次尝试均保存 `promptSnapshot`（`{ "text": "<完整正文>", "sha256": "<UTF-8 SHA-256>" }`）。
- `promptSnapshot.sha256` 必须与 `promptSnapshot.text` 实时重算值及 `identity.parameters.promptSha256` 三方一致，发送阶段必须逐字投喂同一正文；预览项与恢复查询项须分开留痕，不虚造实发文本。
- 尝试一旦离开 `DRAFT`/`APPROVED` 进入提交阶段，必须绑定经独立封存人（Ed25519）签署且与可信基线完全一致的 `requestSeal`（覆盖 `recordId`、`manifestId`、`orderId`、`batchId`、`logicalTaskId`、`attemptId`、`contentIdempotencyKey`、`promptSha256`、`signerId`、`signature`）。

### 3. 尝试状态机与 `SUBMITTING_UNKNOWN` 防重冻结铁律

`attempts[].status` 的 9 个合法枚举与允许迁移路径：

```text
DRAFT ──▶ APPROVED ──▶ SUBMITTING ──┬──▶ SUBMITTED ──┬──▶ SUCCEEDED
                                    │                └──▶ FAILED
                                    ├──▶ REJECTED（须具 confirmed_unaccepted 签核）
                                    └──▶ SUBMITTING_UNKNOWN（冻结 + 保留占款）
                                              │
          ┌───────────────────────────────────┼───────────────────────────────────┐
          ▼（confirmed_accepted_duplicate）   ▼（confirmed_unaccepted）           ▼（provider_dedup_guaranteed）
     SUBMITTED（绑定 providerTaskId，只GET） REJECTED（providerTaskId 须为 null）  DEDUP_CONFIRMED
```

**必须无条件遵守的 6 条防重红线**：

1. **POST 超时/无回执一律冻结**：提交 POST（历史 V5 超时 180s，`retryOnFail=false`）若遇超时、缺状态码、408/5xx、响应丢失、进程中断或返回缺失合法远端号，**必须**落盘冻结为 `SUBMITTING_UNKNOWN`，且保持 `reservedMinor >= 1`（继续占用预算）。**严禁**定性为“漏生/需补生”，**严禁**自动重发或直接补单（见 `FAIL-010`）。
2. **模糊对账结论不可解冻**：核对人签署 `reconciliation`（`channel` 为 `provider_case` 或 `provider_ledger`）时，若 `verdict` 为 `unverified_timeout` 或 `not_found_unverified`，**必须继续维持 `SUBMITTING_UNKNOWN` 与占款**，直接转 `REJECTED` 或发起重绘均属非法。
3. **持有远端号只能续查**：一旦通过提交回执或对账（`confirmed_accepted_duplicate`）取得 `providerTaskId`，必须转入 `SUBMITTED` 仅执行只读 GET 续查，**严禁**对已有 `providerTaskId` 的父尝试发起重绘。
4. **严禁借重绘绕过冻结**：当逻辑任务中存在任何冻结或未结尝试时，禁止新增重绘尝试；仅当父尝试已终结为 `REJECTED`（`reconciliation.verdict === "confirmed_unaccepted"` 且 `providerTaskId === null`）或 `DEDUP_CONFIRMED`（`verdict === "provider_dedup_guaranteed"`，前提是供应商对该内容键提供可核实去重保证）时，才具备重绘前提。
5. **独立人工单次重绘授权（`redrawApproval`）**：合法重绘必须附带独立审批人（`approverId !== reconciliation.reviewerId` 且 `approvedAt >= reconciliation.checkedAt`）签署的 Ed25519 授权单，限定 `scope: "one_redraw"`，绑定 `logicalTaskId`、`contentKey`、`parentAttemptId`、`childAttemptId`、`reconciliationId`、`currency`、`maxCostMinor` 及三元组归属；满足 `redrawCount === attempts.length - 1 <= maxRedraws`、单次费用 `<= maxCostMinor` 且累计 `reservedMinor + spentMinor <= budgetLimitMinor`。
6. **禁止跨单重放与结果丢弃**：任何封存单、对账单、重绘审批单严禁跨 `manifestId`/`orderId`/`batchId` 重放；生成成功后须由引擎自动下载校验并原子落盘，避免仅存临时 24 小时 `video_url` 造成资产失传。
