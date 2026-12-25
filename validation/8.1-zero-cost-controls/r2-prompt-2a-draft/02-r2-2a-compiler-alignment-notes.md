# HoloPod 二轮 2A 结构化编译器精简模式评估建议（仅导演侧建议 · 严禁改代码）

> **交接标识**：`HP81-DIR-R2DRAFT-21`（关联主控事项 `#10`）  
> **定位边界**：本文档仅提供导演侧问题诊断、方案权衡与实验升级阶梯建议，供主控 Bot 评估并按需转交代码 Bot 实施；**动画导演 Bot 不修改任何引擎代码、Skill 代码或冻结 Schema**。

---

## 一、现有 `prompt-compiler.mjs` 产出 `3,841` 字符的结构成因（基于只读代码核实）

查阅 `engine/src/compiler/prompt-compiler.mjs:34–51`（与 Skill `scripts/compile-prompt.mjs:43–60` 模板同构），首单规范编译正文达到 `3,841` 字符且必然夹带高危否定词根，源于三个结构性因素：

1. **全字段平铺拼接导致跨段语义高度重复**：
   - 段 2（`line 36–39`）同时全量拼接 `character.visibleClothing`、`character.unknownViews`、`character.observableFacts`、`plan.observableFacts`、`character.confirmedPersonality`、`plan.confirmedSettings`；
   - 段 3（`line 40–41`）全量拼接 `character.motionLimits` + `plan.depth`；
   - 段 4（`line 42–45`）同时输出 `gaze`、`expression`、`weight`、全部 `actionOrder`（10 条逐拍句）、`settle`、`loopSeam`、`impactDelayMs`，并再次追加 `character.creativeChoices` + `plan.creativeChoices`；
   - 结果：同一件服饰、同一套 `3/4` 侧转与黑底要求在单条提示词中被重复表述 3–4 遍，总长度迅速膨胀至 `3,841` 字符（远超轻量视频模型有效注意力窗口）。
2. **编译器硬编码注入“白熊效应”高危反面词根（仅靠删改 JSON 无法消除）**：
   - `prompt-compiler.mjs:47`（及 `compile-prompt.mjs:56`）在段 6 硬编码拼接固定负向句：
     `排除灰幕、棚灯光柱、雾化漫散光晕、宽幅缠绕光带、糊脸黏袖、地板倒影、脚下亮台、固定张嘴笑、刚体转台、越界裁切、闪白频闪、三视图分屏和多余道具。`
   - 同时 `prompt-compiler.mjs:35` 直接拼接 `device.background`（如 `schemas/samples/device-profile.json` 中的 `检查连片灰幕、脚下光盘和越界特效`），把内部质检检查项原封不动送进了外部视频模型的正向文本！
3. **无独立 `negative_prompt` 参数槽**：
   - 当前 BytePlus ModelArk 文本载荷将 6 段合为单一纯文本发送，导致段 6 硬编码的“棚灯光柱 / 地板倒影 / 宽幅缠绕光带”缺乏负向权重隔离，存在反向激活模型棚拍先验的风险（待 2A 单变量验证）。

---

## 二、不破坏 6.9 / 7.x 冻结契约的三种工程路径权衡（供主控与代码 Bot 评估）

> **共同前提**：保持 6.9 五份冻结 JSON Schema（`urn:holopod:*:v1`）**零改动**，保持 `rights.mjs` 独立 Ed25519 验签、`prompt-privacy.mjs` 脱敏守卫、`register → submit` 原子占款与 `requestSeal` 封存闭环完全不变。

| 方案选项 | 核心做法 | 优点 | 局限 / 风险 | 导演侧评估建议 |
| :--- | :--- | :--- | :--- | :--- |
| **方案 A**<br>仅压缩输入 `motion-plan` 文本（0 代码改动） | 保持现有 `prompt-compiler.mjs` 不动，仅删短 `motion-plan` 各字段文字 | 零代码变更，立即可跑 | **无法解决两大核心痛点**：① 无法去掉段 6 硬编码的「棚灯光柱 / 地板倒影 / 宽光带」与段 1 的 `device.background` 质检句；② 仅 `character.json` 固定 6.11 内容加 6 段固定模板就已超 `1,600` 字，**无法达到 `600–900` 字 2A 目标** | **不推荐作为 2A 最终路径**（违背 2A 去反面词根与 600–900 字单变量条件） |
| **方案 B（推荐评估）**<br>受控编译器新增版本化 `compact` 精简模板 | 在 `prompt-compiler.mjs` 中保留默认 6 段模板向后兼容，新增显式可选编译档位（如 `compact_affirmative_v1`，同步反映到 `identity.compilerVersion` 如 `8.2.0-compact`）：<br>1. 不拼 `device.background` 内部质检语、不拼 `observableFacts`/`confirmedSettings`/`creativeChoices` 冗余复述、不注入段 6 反面词根；<br>2. 仅抽取纯净画面约束 + `visibleClothing` 核心锚点 + 三段式表演主线，稳定输出 `600–900` 字全肯定正文；<br>3. 复用同一 `prompt-privacy.mjs` 脱敏守卫与任务账本 | ① 零改动冻结 6.9 Schema；<br>② 经 `compilerVersion` 天然隔离内容幂等键；<br>③ 可复用于后续所有 IP 的七态与多轮对照；<br>④ 彻底剥离内部治理语与硬编码“白熊词根” | 需代码 Bot 实施并经独立只读审查回归验证 | **长期推荐方案**：若 ALOK 批准推进二轮 2A 实测及后续多 IP 迭代，建议主控交代码 Bot 评估落地 |
| **方案 C（最小过渡）**<br>复用受控 `draftTask` 显式锁定 2A 审稿正文 | 若仅针对二轮 2A 做 1 条 5 秒快速单变量验证，由代码 Bot 确认 `draftTask` 已内置 `containsPrivateText` 脱敏复验后，以 ALOK 审批签字的 `01-r2-2a-minimal-prompt-draft.md` 正文（`807` 字，`b77bd5c8…`）经 `draftTask` 生成 `DRAFT` 任务并走完整 `register → submit → requestSeal` | 代码改动极小、可 100% 逐字锁定 2A 极简正文快速验证假设 | 属于单次受控人工稿绑定，不具备自动从结构化 JSON 批量生成精简词的能力 | **短期单条验证可选**：适合先以极小工程成本验证“精简全肯定词是否真能消掉顶光柱与地板”，验证有效后再升格为方案 B |

---

## 三、二轮单变量实验升级阶梯（全项须 ALOK 另行签批预算）

严格遵循“**零付费先行 → 每次只改 1 个受控变量 → 上机实测证伪后再升级**”纪律：

1. **前置阶段 0（0 视频 API 支出，当前并行推进）**：
   - 用首单原片 A + 离线清黑 B（`EXP-001`）+ 离线去倒影 C（`EXP-002`）完成同机盲测与 `EXP-003` 亮度标定；
   - **决策分叉点**：若真机实测证明「`EXP-001/002` 离线抠像清黑 + 去倒影」边缘极干净且全息悬浮感过关，则可向 ALOK 同步汇报“离线后处理兜底”的经济性，并与二轮直出优化共同权衡。
2. **阶梯 1 · 二轮 `2A`（优先单变量 · 改提示词，1 条 × 5 秒，须 ALOK 另批预算）**：
   - **固定变量**：`CHONGNIANG-V1` + V1 原始浅灰底三视图（`8031ad76…`）+ `dreamina-seedance-2-0-mini-260615` + `720p / 1:1 / 5s / 无声 / USD`；
   - **唯一变更变量**：将提示词由首单 3,841 字规范稿替换为 **`01-r2-2a-minimal-prompt-draft.md` 807 字极简全肯定纯黑无特效稿**；
   - **验收判据**：原片顶中纯背景亮度中位数是否降至 `<= 5`、脚下地板倒影是否消失、闭眼时长是否回归 `<= 250 ms` 且保持首单同等服饰还原与首末帧闭环。
3. **阶梯 2 · 二轮 `2B`（按需触发 · 仅当 `2A` 仍残留顶光柱或灰底时，1 条 × 5 秒，须 ALOK 另批预算）**：
   - **固定变量**：复用 `2A` 同一 807 字极简提示词 + 同模型 + 同参数；
   - **唯一变更变量**：仅替换参考图底色（V1 浅灰底三视图 vs 离线纯黑底抠图三视图或 V2 调暗底三视图），独立剥离参考图浅灰底对顶中光柱的诱导贡献。
4. **阶梯 3 · 二轮 `2C`（按需触发 · 仅当 `2A`/`2B` 仍无法摆脱 `mini` 模型棚拍地板先验时，1 条 × 5 秒，须 ALOK 另批预算）**：
   - **固定变量**：复用已验证最优的极简提示词与参考图；
   - **唯一变更变量**：单变量对照同系高阶视频模型档位，综合评估黑底悬浮首次通过率与单位生成成本。
