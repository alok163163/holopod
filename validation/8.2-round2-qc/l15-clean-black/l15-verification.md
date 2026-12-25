# HoloPod 8.2 L1.5 确定性清黑去斜光去地板（98.0% 居中安全圆微缩）与未改动 L2 通用交付终验报告（`HP82-L15-CLEAN-25`）

> **任务标识**：`HP82-L15-CLEAN-25`（关联主控 Item `#10`｜`8.2` 零付费双轨并行：独立 L1.5 清黑去斜光去地板 + `98.0%` 居中安全圆微缩 + 未改动 L2 C2 通用交付闭环验收）  
> **只读源资产（脱敏引用）**：`CHONGNIANG-V1-STRONG-HP82-2AV2.mp4`（`3,006,496` 字节｜SHA-256 `d8965d16c2931c6037611b60d2104a98bbba8511fbc31d01930c1549b65d1136`）  
> **L1.5 交付资产**：`validation/8.2-round2-qc/l15-clean-black/HP82-L15-clean-black.mp4`（`6,712,652` 字节｜SHA-256 `fe00da7bde4428a54ea34770e6899e1ad93ff8e28a37e2b625b7445160a4af74`）  
> **未改动 L2 交付资产**：`validation/8.2-round2-qc/l2-v3-delivery/HP82-R2-2AV2-C2.mp4`（`6,175,591` 字节｜SHA-256 `6af72483b6685574cae88c1b3a3e21baede4616a26f623cd2b7976eb530f9b8c`）  
> **作业边界**：100% 离线确定性执行（`0 USD`、零联网、零子派单、零复制/修改源 MP4、`holopod-v3/engine/` 100% 零改动、所有设备实测项仍待 `.bin` 上机实拍）。

---

## 一、核心结论摘要（全链路一次性 PASS）

1. **L1.5 确定性清黑去斜光去地板 + `98.0%` 居中安全圆微缩（`build_l15_clean.py`）：全项通过**
   - 完整清除 121/121 帧的右上角冷蓝灰斜射棚拍光束、全宽光滑反光舞台地板、双白袜间封闭灰隙与 `y >= 936` 双红鞋镜面倒影，并在纯黑画布上以 `(480, 480)` 为中心做 **`98.0%` 居中安全圆微缩**，同时对主体外纯黑背景与 `y < 48`、`y >= 928`（H.264 宏块 `#58/#59`）再次硬归零为精确 `Y=16, U=128, V=128`，彻底杜绝重采样振铃灰晕。
   - **空间包络与宏块 `#58` 完全隔离**：解码后 121 帧有效主体（`Y > 20`）纵跨 **`y = 60..927`**、横跨 `x = 226..779`——头顶触角 `y >= 60`（距 `y[:45]` 留足 `15 px` 且完全退出宏块 `#0..#2`），白鞋底主体止于 `y <= 926`（仅含 `y = 927` 处 1 px 抗锯齿底缘，与 8.1 Clip C `y = 57..927` 一致地完全退出 H.264 宏块 `#58` `y = 928..943`）。
   - **解码后 121/121 帧外围与底部全零纯黑**：`top45 / left24 / right24 / floor_bot20_mid / y>=928` 最大 Limited Y 全部为 **`16`**，非黑 RGB 像素计数全部为 **`0`**（`RGB max = 0`）。
   - **主体保真与编码契约**：缩放前清黑合成对 `31,202,197` 个核心主体像素做到 `preScaleCoreYMaxAbsDiff = 0`（零调色零漂移）；缩放并经 `libx264 -crf 6 -x264-params no-deblock=1` 编码后核心主体均亮仅微漂 `-0.3915`（`120.8857 → 120.4942`），编码格式严格匹配 `bare-pov-fan-c2.v1.json` 的 `matches_media`（`H.264 High` / `960×960` / `yuv420p` / `24/1 CFR` / `121 帧` / 无音轨 / `moovBeforeMdat = true`）。
2. **未改动 L2 通用 C2 交付（`deliver-holopod-clip.mjs`）：退出码 `0`、`7/7` 全部 `checks` 为 `true`**
   - 原子写入全新目录 `validation/8.2-round2-qc/l2-v3-delivery/`，产出 **`HP82-R2-2AV2-C2.mp4`**（18 字符 `<= 30`、`6,175,591` 字节、SHA-256 `6af72483b6685574cae88c1b3a3e21baede4616a26f623cd2b7976eb530f9b8c`）、`delivery-metrics.json` 与 4 张 L2 `3×` 复核图。
   - **7/7 硬门禁全绿**：
     - `black`: **`true`**（121/121 帧 `perimeter_max_rgb = 0`、`perimeter_nonblack = 0`、`floor_max_rgb = 0`、`floor_nonblack = 0`；L2 入口检查 `source_peak_limited_y = {perimeter: 16, floor: 16}`）
     - `temporal`: **`true`**（`peak_change_in_frame_delta = 0.4892 <= 1.5`；`peak_interframe_mean_delta = 0.7713`）
     - `keyframeCoverage`: **`true`**（`cloth=6, face=6, chroma=6, eye=6`，全 `6/6`）
     - `cloth`: **`true`**（白衣 `mean = 99.62` ∈ `[98, 108]`、`p95 = 103 <= 120`、`warm = +16.90 >= 0`、`deltaPct = -42.76%`）
     - `face`: **`true`**（脸部高亮 `mean = 157.96`、`deltaPct = -14.48%`，`|delta| <= 17%`）
     - `chroma`: **`true`**（红裙等高彩度区 `mean = 81.51`、`deltaPct = -0.39%`，`|delta| <= 3%`）
     - `eye`: **`true`**（眼部高光 `mean = 229.12`、`deltaPct = -0.26%`，`|delta| <= 3%`）
   - 编码耗时 `9.549 s`，含全片 121 帧解码质检与 4 张 3× 复核图总耗时 `16.565 s`。
3. **工具链与后续 V3.1 工程备忘**：
   - ChatCut 自带 `ffmpeg` 以 `--disable-gpl` 编译，不含 `libx264`；本轮 L1.5 与未改动 L2 交付均通过 `--ffmpeg` 指定本机标准 GPL `libx264` 版 `ffmpeg` 并搭配本地 `ffprobe` 完成。
   - 首轮 1:1 实证已记录：8.2 原片鞋底天然落在 `y=925..935`（跨入 H.264 宏块 `#58` `y=928..943`），建议作为 V3.1 工程项评估 `delivery_qc.py` 底边测区按 16 px 宏块边界（`y=944..959`）对齐。

---

## 二、L1.5 算法链路与定量对照（121 帧全片实测）

1. **静态机位背景场建模**：C 向量化统计 121 帧冷色背景 35 分位，行向插值并平滑得到逐像素 `RGB` 与原生 `YUV420p` 背景场 `B(y, x)`。
2. **鞋底接触阴影动态截断 + 向量化测地泛洪**：在 `x ∈ [280, 660]` 从 `y = 928` 起向下锁定白鞋底下方接触阴影谷值 `y_cut(t, x)`，以边界泛洪清除斜射光束、反光舞台地板与镜面倒影，并补清双袜间封闭灰隙；主体核心区 `alpha = 1.0` 原值透传，外缘 1–2 px 按合成逆方程 `alpha * F' = I' - (1 - alpha) * B'` 去背景溢色并做运动门控 3 帧时间平滑。
3. **`98.0%` 居中安全圆微缩与纯黑防振铃硬锁**：以 `(480, 480)` 为中心做精确 `0.98` 仿射缩放（Y 用 `BICUBIC` 保纹样清晰，U/V 与 `alpha` 用无负旁瓣 `BILINEAR` 防色边振铃），随后按重采样 `alpha` 限幅并对 `y < 48`、`y >= 928`（色度 `y_uv < 24`、`y_uv >= 464`）与主体外纯黑区硬归零 `(Y=16, U=128, V=128)`。

| 指标项 | L1 原片 | L1.5 编码前（98% 缩放后 raw `yuv420p`） | L1.5 解码后（`HP82-L15-clean-black.mp4`） | 未改动 L2 交付（`HP82-R2-2AV2-C2.mp4`） |
| :--- | :---: | :---: | :---: | :---: |
| 文件大小 / SHA-256 | `3,006,496` B / `d8965d16…` | — | `6,712,652` B / `fe00da7b…` | **`6,175,591` B / `6af72483…`** |
| 容器与编码契约 | `h264 High` / 尾置 `moov` | `yuv420p` | `h264 High` / `faststart=true` | **`h264 High` / `faststart=true`** |
| 主体纵坐标范围（`Y > 20`） | `0..959`（含背景） | `60..927` | **`60..927`** | `60..927`（`floor_rows` `930..932`） |
| 顶边 `y[:45]` 最大 Limited Y | `58` | `16` | **`16`** | **`16`**（`RGB max = 0`） |
| 左/右边带最大 Limited Y | `82` / `97` | `16` / `16` | **`16` / `16`** | **`16` / `16`**（`RGB max = 0`） |
| 底中 `y[-20:, 240:720]` 最大 Limited Y | `137` | `16` | **`16`** | **`16`**（`RGB max = 0`） |
| `y >= 928` 非黑 RGB 像素（121 帧） | `2,787,840+` | `0` | **`0`**（`RGB max = 0`） | **`0`**（`perimeter/floor_nonblack = 0`） |
| 白衣 `Ymean / p95 / warm` | `173.19 / 231.91 / +19.7` | 缩放前核心差 `0` | 核心均亮 `120.49`（`-0.39`） | **`99.62 / 103 / +16.90`**（PASS） |
| 红裙高彩度 / 眼高光 / 脸高亮变化% | 基线 | — | — | **`-0.39% / -0.26% / -14.48%`**（全 PASS） |
| 帧间时序平稳性 | `0.9524` (Y) | — | `0.9899` (Y) / `1.1471` (RGB) | **`peak_change_in_frame_delta = 0.4892`**（`<= 1.5` PASS） |

---

## 三、3× 边缘与联合视觉自检结论（共 8 张复核图）

### L1.5 四张核查图（`validation/8.2-round2-qc/l15-clean-black/verify/`）
1. **`compare_L1_vs_L15_keyframes.png`**：6 关键帧（`0, 36, 48, 60, 84, 120`）在 10× 暗部增亮下外围背景、斜光束与地板全黑无灰雾；对齐 98% 比例的 4× 差分图显示主体内部无色彩/亮度漂移，差分完全集中在被清除的斜光与反光地板。
2. **`zoom_top_hair_beam_edge.png`**：`F000 / F048 / F065` 3× 放大确认浅黄绿双触角（已移入 `y >= 60` 安全区）、双丸子、发丝边缘与红结饰完整无啃边，最重斜光帧 `F065` 右上冷蓝雾彻底消失。
3. **`zoom_shoes_socks_floor_edge.png`**：`F000 / F048 / F060 / F120` 3× 放大确认双白袜、红绣花鞋与完整白鞋底 100% 保留、接触阴影下方倒影切净、双袜狭缝与双鞋间地板在 6× 暗部增亮下全黑无残斑，且鞋底彻底退出宏块 `#58`（`y >= 928`）。
4. **`zoom_sleeves_ribbons_edge.png`**：白毛绒袖口、伸展手指、双侧红飘带、细长甩动红绳与明黄流苏、金绣裙摆 3× 边缘锐利自然、无重采样灰晕与断线。

### 未改动 L2 四张 3× 复核图（`validation/8.2-round2-qc/l2-v3-delivery/`）
5. **`keyframe-3x.png`**：`F000 / F060` 全身 3× 对照确认纯黑虚空悬浮感极强，白衣整体均匀柔压、红裙与发色鲜艳立体。
6. **`chest-3x.png`**：短袄白衣与毛边压光至哑光柔白（`mean 99.62 / p95 103`），牡丹刺绣、金盘扣与绿松石扣纹样保留；领缘/袖缘与绿发交界处沿用现行 `c2_lut.py` 材质过渡特性，存在少量 1 px 细亮边，按惯例提请动画导演 Bot 联合 3× 终审确认。
7. **`face-3x.png`**：面部高光柔和收敛（`-14.48%`），琥珀瞳孔与白色眼神光几乎无损（`-0.26%`），腮红与微笑嘴角自然清晰。
8. **`skirt-sleeve-3x.png`**：橘红裙身双鲤与牡丹金绣（`-0.39%`）、玉佩流苏、白袜红鞋与白鞋底完整洁净，纯黑底无任何低灰泄露。

---

## 四、交付清单与合规自检

### `validation/8.2-round2-qc/l15-clean-black/`
- `build_l15_clean.py`
- `HP82-L15-clean-black.mp4`（`6,712,652` B｜SHA-256 `fe00da7bde4428a54ea34770e6899e1ad93ff8e28a37e2b625b7445160a4af74`）
- `l15-metrics.json`
- `l15-verification.md`
- `verify/compare_L1_vs_L15_keyframes.png`
- `verify/zoom_top_hair_beam_edge.png`
- `verify/zoom_shoes_socks_floor_edge.png`
- `verify/zoom_sleeves_ribbons_edge.png`

### `validation/8.2-round2-qc/l2-v3-delivery/`（未改动 L2 原子生成）
- `HP82-R2-2AV2-C2.mp4`（`6,175,591` B｜SHA-256 `6af72483b6685574cae88c1b3a3e21baede4616a26f623cd2b7976eb530f9b8c`）
- `delivery-metrics.json`（`13,363` B｜SHA-256 `e72ec650bea3bd302c2f2a2797967221e8efb69084131c445f94f2de4386d1e2`）
- `keyframe-3x.png`（`2,639,816` B｜SHA-256 `0d028b674c06bc1912673972cceac7a62174837feca535a03203abfc2e60fa63`）
- `chest-3x.png`（`203,563` B｜SHA-256 `e37661cc8fe6625edc314f4e0ca88b11582c9727d20f65e88e0a60c3024e590c`）
- `face-3x.png`（`206,557` B｜SHA-256 `717507e398462b333ab873dcbd08e31d9ee52488e34da84410ab50e25abc1445`）
- `skirt-sleeve-3x.png`（`1,300,824` B｜SHA-256 `2852da880b6a74645490ed6ec2edffdb9b1759a571d54d3fdb3d6d2ffdf3d7b2`）

### 合规自检
- 隐私扫描：`build_l15_clean.py`、`l15-metrics.json`、`l15-verification.md`、`delivery-metrics.json` 零本地私有绝对路径。
- 引擎洁净度：`holopod-v3/engine/` `git status` 零新增修改或缓存残留。
- 待后续流转：移交常驻「动画导演 Bot」做联合 3× 视觉终审后转 `.bin` 上机实拍（设备层维度保持 `pending_device_test`）。
