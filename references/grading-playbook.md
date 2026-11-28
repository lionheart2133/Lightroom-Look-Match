# ToneRelay 60 参数仿色指南与防崩坏护栏

本手册指导如何将参考样张的视觉观感与 `lab_fingerprint` 精确翻译为 ToneRelay Lightroom MCP 支持的 Develop 参数。

---

## 一、ToneRelay 支持的全局参数（共 60 个）

每次调用 `trlr_apply_settings` 时，仅提交需要修改的键，保留裁切、镜头校正、锐化降噪与无关元数据不变。

| 参数族 | 可用键名 | 仿色核心用途 |
| :--- | :--- | :--- |
| **基础影调 (6)** | `Exposure2012`, `Contrast2012`, `Highlights2012`, `Shadows2012`, `Whites2012`, `Blacks2012` | 先定曝光与高光/黑位空间，为曲线留出余量 |
| **白平衡 (4)** | `Temperature`, `Tint`, `IncrementalTemperature`, `IncrementalTint` | RAW 用 K 值 `Temperature`/`Tint`；JPG/TIFF 等渲染图用 `Incremental*`；建议先回读基准确认尺度 |
| **整体色彩 (2)** | `Vibrance`, `Saturation` | 控制全局色度基调（日系/胶片常见降 `Saturation` 保 `Vibrance`） |
| **点曲线 (4)** | `ToneCurvePV2012`, `ToneCurvePV2012Red`, `ToneCurvePV2012Green`, `ToneCurvePV2012Blue` | 格式为 `[x0, y0, x1, y1, ...]`（0–255 整数对）。主曲线定抬黑与 S 型反差；RGB 通道曲线做胶片暗部偏青/偏绿或高光偏暖 |
| **分离色调 (5)** | `SplitToningShadowHue`, `SplitToningShadowSaturation`, `SplitToningHighlightHue`, `SplitToningHighlightSaturation`, `SplitToningBalance` | 快速建立冷暖对撞（如阴影青蓝 `195–215` + 高光暖橙 `30–48`） |
| **三轮调色 (9)** | `ColorGradeShadowLum`, `ColorGradeMidtoneHue`, `ColorGradeMidtoneSat`, `ColorGradeMidtoneLum`, `ColorGradeHighlightLum`, `ColorGradeGlobalHue`, `ColorGradeGlobalSat`, `ColorGradeGlobalLum`, `ColorGradeBlending` | 控制中间调主导氛围（如森系微绿、暖阳微橙）及暗/亮/中明度重心 |
| **HSL 分区 (24)** | `HueAdjustment{Color}`, `SaturationAdjustment{Color}`, `LuminanceAdjustment{Color}`<br>`{Color}` = `Red`, `Orange`, `Yellow`, `Green`, `Aqua`, `Blue`, `Purple`, `Magenta` | 色相聚拢与分离（如绿向青/黄转、蓝向青转）、压低干扰色饱和、提亮 `LuminanceAdjustmentOrange` 保通透肤色 |
| **裁剪后暗角 (6)** | `PostCropVignetteAmount`, `PostCropVignetteMidpoint`, `PostCropVignetteFeather`, `PostCropVignetteRoundness`, `PostCropVignetteStyle`, `PostCropVignetteHighlightContrast` | 氛围收边（仅在参考图有明显四周压暗聚光时克制使用 `-8` 到 `-22`） |

> **原生 AI 蒙版（`trlr_native_mask`）16 个局部键**：  
> `mask_type` 支持 `subject`、`sky`、`background`。局部键为：`LocalExposure2012`, `LocalContrast2012`, `LocalHighlights2012`, `LocalShadows2012`, `LocalWhites2012`, `LocalBlacks2012`, `LocalClarity2012`, `LocalDehaze`, `LocalTexture`, `LocalSaturation`, `LocalSharpness`, `LocalLuminanceNoise`, `LocalMoire`, `LocalDefringe`, `LocalTemperature`, `LocalTint`。  
> **重要提示**：`trlr_native_mask` 使用 Camera Raw 原生存储单位而非 UI 滑块直觉值；写前必须先 `action="inspect"` 拿新鲜 `expected_token` 与量尺参照，写后必须看新预览确认分割边缘自然、无光晕接缝。

---

## 二、`lab_fingerprint` → Lightroom 翻译映射

| Lab 指纹指标 | 视觉含义 | Lightroom 调色映射方向 |
| :--- | :--- | :--- |
| `tone.black_lift` (`p02`) | `>= 8` 通常有胶片抬黑/雾感；`<= 2` 为扎实深黑位 | 抬黑：`ToneCurvePV2012` 左端点 `[0, 8..20]` 配合微收 `Blacks2012`；深黑：`[0, 0]` 压 `[48, 36]` 或适当降 `Blacks2012` |
| `tone.highlight_rolloff` (`100 - p98`) | `>= 8` 为高光柔和滚落（胶片感）；`<= 2` 为通透亮部 | 滚落：`ToneCurvePV2012` 右端点 `[255, 240..248]` + `Highlights2012` `-20..-45`；通透：`Whites2012` 适度上提并守住不过曝 |
| `tone.dynamic_spread` (`p90 - p10`) | `< 42` 低反差；`42..62` 中反差；`> 62` 高反差 | 决定 `Contrast2012` 与 S 曲线斜率；**若原片本身光比已大，切忌在“高反差”参考下再猛加 Contrast** |
| `zones.shadows` (`cast_zh`, `hue_deg`, `chroma`) | 暗部染色方向与浓度 | 对应 `SplitToningShadowHue` / `SplitToningShadowSaturation`（注：Lab 色相角为视觉参考，LR `Hue` 0=红, 60=黄, 120=绿, 180=青, 220=蓝, 300=洋红） |
| `zones.midtones` (`cast_zh`, `chroma`) | 中间调主导倾向 | 对应 `ColorGradeMidtoneHue` / `ColorGradeMidtoneSat` 与白平衡微偏 |
| `zones.highlights` (`cast_zh`, `chroma`) | 高光色调倾向 | 对应 `SplitToningHighlightHue` / `SplitToningHighlightSaturation`；人像有高光暖色时注意肤色不可过黄 |
| `hues_8` 占比与饱和度 | 哪些颜色被强化或抑制 | 对应 HSL 三轴：例如样张 `green` 偏低饱和且 `aqua` 上升，通常需将 `HueAdjustmentGreen` 正推向青并降 `SaturationAdjustmentGreen` |

---

## 三、软性防崩坏护栏（审美与画质底线）

虽然 ToneRelay 允许完整参数范围，但调色时应遵守以下职业调色师护栏，**超出时必须说明充分视觉依据**：

1. **防过曝与暗部噪点炸裂**：
   - `Exposure2012` 单次尽量在 `±1.25 EV` 内，高光避免大片 `255` 死白；
   - 阴影提亮（`Shadows2012 > +55`）在高 ISO 夜景原片上慎用，避免暗部彩噪与灰雾。
2. **人像肤色保护第一原则**：
   - 除非参考样张明确为实验偏色/黑白/漂白跳过，否则做冷青调或重绿调时，必须用 `HueAdjustmentOrange` / `SaturationAdjustmentOrange` / `LuminanceAdjustmentOrange` 或 `subject` 蒙版守住面部自然血色与立体过渡，防止蜡黄、发灰或泛绿。
3. **防色块断层与荧光溢出**：
   - 蓝天、青水、绿叶避免 `SaturationAdjustmentBlue/Aqua/Green` 过度拉高导致色彩溢出（Clip）；
   - `SplitToning*Saturation` 一般控制在 `5–30`、`ColorGradeGlobalSat` 控制在 `0–20`，高饱和染色会令中性灰彻底失真。
4. **严格区分参考证据强度**：
   - **尼康云创 `FLEXIBLE COLOR`**：官方参数中的 `contrast="gamma"` 等是机内自定义曲线占位，**不可照搬数值**；第三方社区转换的 `.xmp` 预设往往绑定了特定相机 DCP 配置文件，在不同机型的通用 RAW/JPG 上直接套用容易导致严重偏色。
   - **松下 `official_example_video_thumbnail`**：仅为 `480×360` 视频缩略图且原 LUT 面向 `V-Log`，仅作色彩氛围与冷暖方向参考，**权重低于高清静帧样张**。
