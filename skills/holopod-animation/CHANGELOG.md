# HoloPod Skill 版本迭代记录（CHANGELOG）

> 遵循规则迭代闭环：**发现问题 → 提出假设 → 单变量对照 → 上机复测 → 更新规则 → 回归验证 → 发布新版本**。  
> 凡未经单变量对照与真机复测验证的经验，均不得在本文件中记为“已证实生产规则”。

---

## [V1.0.0] - 2026-12-17

### 版本定位
- 建成 **HoloPod Skill V1.0 知识层初版**（共 14 份核心规范、专业模块、脱敏案例库与实验文档），供 `动画导演 Bot` 直接加载并输出严格对齐 6.9 JSON Schema 的 `character.json` 与七态 `motion-plan.json`。
- 本版本严格区分「可观察事实」「已确认设定」「创作选择」「待实测假设」，并将全部未经单变量真机验证的经验降级标注为草案或待实测项。

### 新增知识层文件清单（14 份）
1. `SKILL.md`：总体制作规范、四类证据红线、模块按需路由、六步导演作业流与 Schema 字段速查。
2. `references/character.md`：角色理解、信息四分法、审权与图源边界、`character.json` 规范。
3. `references/performance.md`：服装物理约束、同拍替代动作、去模板化微表情、视线与滞后顺序。
4. `references/holographic.md`：悬浮感、纯黑底规范、浅色过曝四层归因、鞋底防倒影。
5. `references/spatial.md`：3D 立体感、显露与遮挡顺序、3/4 侧转与防刚体转台旋转。
6. `references/music-states.md`：七态枚举（`IDLE`–`BEAT`）能量梯度、历史实测与配置边界、分态动作与特效建议。
7. `references/effects.md`：有形音乐图形、主体后置拆层、脸袖暗隙保护与精准负向词设计。
8. `references/prompt-rules.md`：提示词模块拼接规范、图源投喂角色边界、`promptSnapshot` / `requestSeal` 封存与 `SUBMITTING_UNKNOWN` 防重冻结对齐。
9. `references/transitions.md`：循环接缝 `loopSeam`、四类跨切测试序列、同图首尾锁帧草案与 BEAT `impactDelayMs` 窗口。
10. `references/quality-control.md`：四层排查法、三类时长拆分、`device-profile.json` 确认门禁与 `quality-report.json` 实拍证据强制要求。
11. `examples/成功案例/README.md`：脱敏汇总 `SUCC-001`–`SUCC-006` 及其证据级别。
12. `examples/失败案例/README.md`：脱敏汇总 `FAIL-001`–`FAIL-010` 全部 15 字段（覆盖 V3.0 全部 7 类优先缺陷及 3 类工程/生成问题）。
13. `examples/对照实验/README.md`：汇总 `EXP-001`–`EXP-012`（明确区分严格单变量实验 `EXP-001`–`EXP-011` 与整套方案对照 `EXP-012`）。
14. `CHANGELOG.md`：本版本迭代记录。

### 关联审查基线（阶段 6.4 – 6.9）
- **路线与治理基线**：《HoloPod 动画生产与商业化实施路线 V3.0》
- **Bot 权限基线**：阶段 6.4 动画导演 Bot 最小权限方案（隔离读写、禁自动付费调用）
- **历史盘点基线**：阶段 6.5 历史资料盘点 V0.2（247 文件全景、元数据实测、不透明别名脱敏体系）
- **复盘分析基线**：阶段 6.6 历史复盘分析 V0.2（四级证据边界与五维度复盘）
- **案例与实验基线**：阶段 6.7 成功/失败案例库与对照实验清单 V0.2（`SUCC-001..006`、`FAIL-001..010`、`EXP-001..012`）
- **设备与工作流审计基线**：阶段 6.8 设备档案与工作流审计规范（18 节点拆解、两组历史编码实测、防重冻结与三独立 Ed25519 验签口径）
- **数据结构终验基线**：阶段 6.9 五份 Draft 2020-12 Schema（`urn:holopod:*:v1`，终验基线覆盖 **12 个正例 / 51 个拒绝用例**），包内自包含落盘于 `schemas/*.json` 并由 `scripts/validate-artifacts.mjs` 执行离线校验

### 已知待实测缺口（进入 V1.1 升级前须补齐）
1. **硬件设备规格尚未签认**（`device-profile.status = "pending_device_test"`）：容器、编码（HEVC vs H.264）、分辨率（720×720 vs 960×960）、帧率、色彩范围（`tv` vs `pc`）、是否需静音 AAC 轨、归一化可视矩形 `safeArea`、亮度菜单档位及七态播放/抢占/回落规则，均须在指定机型与固件上实机签认。
2. **历史原片与实拍原件缺失**：虫娘 V1、V2、V5（8 条）、V5R（11/23）成片 MP4、V1 上机实拍 `ASSET-REC-01` 原 MP4、11/24 上机实拍 MP4、9/21 小 E V2 调优报告与视频、P20 目标片（`ASSET-REF-P20`）及外部原始设备/音乐匹配规范均不在历史归档目录内，导致对应条目保留为“文档记述/仅静态拼图可核”。
3. **12 项对照实验尚未执行**：
   - 零费用前置实验（`EXP-001`–`EXP-004`、`EXP-011` 已有样片段）：剥离灰幕、鞋底反光、设备亮度、局部高光压制与既有样片鼓点触发表现。
   - 须审批的付费单变量对照（`EXP-005`–`EXP-010`、`EXP-011` 新样片）：验证调暗三视图、11/24 设备共用段、3/4 侧转、后置细物件、`AGENTS.md` 表演改写与商业化单图直出边界（其中 `EXP-010` 须待 `EXP-009` 完成后推进）。
   - 整套方案对照（`EXP-012`，非严格单变量）：验证独立起收势 vs `AMBIENT_R3` 单人同图首尾锁帧在四类测试序列中的循环与跨切表现。
4. **独立生产引擎离线回归待执行**（第七阶段）：覆盖 `FAIL-010` 暴露的 `SUBMITTING_UNKNOWN` 冻结查账、完整 `case_id` 选择、原子占款、回执自动下载校验与原子落盘。

### V1.0.0 独立审查收口修订（第 2 轮｜2026-12-17）
依据独立审查意见完成以下知识层跨层对齐、证据分级与脱敏收口（未改动 `schemas/`、`scripts/`、`baselines/` 及只读原件，未新增或虚构真机/付费测试记录）：
1. **`SKILL.md`**：补齐四条离线 CLI 入口（`validate-artifacts.mjs --mode draft|full`、`compile-prompt.mjs`、`check-video-quality.mjs`）；明确单态契约 `urn:holopod:motion-plan:v1` 的两种等价七态落盘形态（`motion-plans/*.json` 7 份独立文件或单个长度为 7 的 `motion-plan.json` 数组）；保留内置 `character.json` 与 `motion-plan.json` 样例（含 `3/4侧转` 合法摄影术语），并校准样例 `rights` 许可边界与 `internal_preview` 用途自洽。
2. **`references/music-states.md` 与 `references/transitions.md`**：同步两种等价七态落盘约定；严格对齐 6.8/6.9 口径（前六态历史预览归类 `loop_or_transition` / 拟验 `playMode: "loop"`，鼓点归类 `event` / 拟验 `playMode: "once"`），修正 `RHYTHM` 节关于同态多变体支持的表述，明确所有未实机签认的固件播放、多变体绑定、抢占与回落行为均为**待实机签认**。
3. **`references/performance.md`**：剥离第 3 节 `【可观察事实】` 中混入的因果推断与主观评价，严格拆分为「仅限 4 帧静态对照图可核的可观察事实」「候选归因（待实测假设）」与「V1.0 创作选择草案（非已证实硬规）」，并同步明确第 2、4 节为创作方法草案。
4. **`examples/成功案例/README.md`、`references/spatial.md` 与 `CHANGELOG.md`**：清除 `SUCC-005` 残留的可关联外部参考片名及文档内部解包路径，统一替换为与 6.5 口径一致的不透明别名 `ASSET-REF-P20`。

### V1.0.0 独立审查收口修订（第 3 轮｜2026-12-17）
依据 ALOK 批准的第 3 轮精准修补意见完成以下知识层自包含收口与全量脱敏清理（未触碰 `schemas/`、`scripts/`、`baselines/` 及原始素材，未虚构未跑测试）：
1. **`SKILL.md`、`references/prompt-rules.md`、`references/quality-control.md`**：
   - 在 `check-video-quality.mjs` 说明中补全 `PROBE.captureArchive` 全部 5 字段（`assetAlias`、`sha256`、`capturedAt`、`deviceModel`、`firmwareVersion`）及实拍归档登记表绑定校验（`logicalTaskId` + `attemptId` + `originalClipRef` + `deviceRecordingRef`），明确无真实实拍归档绑定不可判设备通过；
   - 在 `compile-prompt.mjs` 说明中补明 `rights.basisRef` 须已在审权登记表（`scripts/baselines/rights-registry.json` 或传入审权表）登记且非占位/遮盖值，并明确六段式编译默认投喂角色为 `reference_image`（严禁三视图作 `first_frame`/`last_frame`）以及 `BEAT` 态必须为 `event` 不可设为 `loop`；
   - 清理全部指向包外校验脚本与上游 Schema 文件名的引用，统一指向包内自包含路径 `schemas/<name>.json` 与 `scripts/validate-artifacts.mjs`；并在 `SKILL.md`、`references/prompt-rules.md` 中补明 `inputRole: "first_last_frame"` 仅在可信审权登记表 `rights-registry.json` 明确标注 `sourceViewType: "single_front_anchor"` 时放行（默认/缺省或 `three_view` 均拒绝）。
2. **全量 14 份知识层文件脱敏与计数收口**：
   - 将 `examples/失败案例/README.md` 与 `CHANGELOG.md` 中的过期负向拦截计数更新为 6.9 终验基线（**12 个正例 / 51 个拒绝用例**）；
   - 将残留的历史原始目录路径与具体原始文件名定位统一替换为脱敏不透明批次/样本别名（如 `HIST-V3-720P-BATCH`、`HIST-V4-960P-BATCH`、`HIST-CN-V5-8CASE-BATCH`、`HIST-CN-V5R-BATCH`、`ASSET-REF-*`、`ASSET-REC-01`）。

### 升格至 V1.1+ 的准入条件
- 任何从 `待实测假设` 升格为正式规则的条目，必须附带对应的 `EXP-xxx` 实验记录、脱敏实拍归档引用（`deviceRecordingRef`）、实测数据及 `quality-report.json` 通过记录；并同步保留历史版本以支持同输入前后回归比对。
