---
name: lightroom-look-match
description: >-
  用于通过 ToneRelay Lightroom MCP 在 Adobe Lightroom Classic 中进行专业仿色与风格调色：
  结合本地同步的尼康云创（Nikon Imaging Cloud，142 套）与松下 LUMIX LUT（53 套）参考库或用户自备参考图，
  先生成带三区 CIELAB 色标与中文说明的 Contact Sheet 供选定样张后再调参，并支持将确认后的长期审美偏好沉淀到个人 Taste 文件。
  不用于 AI 图像生成或非 Lightroom 软件修图。
---

# Lightroom Look Match（尼康云创 & 松下 LUT 仿色工作流）

通过视觉审美解构 + CIELAB 色彩指纹 + ToneRelay Lightroom MCP 原生 60 参数与 AI 蒙版，实现非破坏、可微调的参考图仿色。**绝不生图、绝不修改主原片、绝不把尼康 NP3 或松下 V-Log 数值机械一比一复制到 Lightroom。**

## 必读参考

- 执行任何 Lightroom 操作前，遵守 `tonerelay-lightroom` 技能的 Catalog 授权、工作副本隔离、回读校验与正文图片交付规则。
- 调色映射与防崩坏护栏见 [references/grading-playbook.md](references/grading-playbook.md)。
- 个人偏好与归因规则见 [references/taste-workflow.md](references/taste-workflow.md)。
- 按需读取用户长期审美记忆：`%USERPROFILE%\.photo-grade\tastes\_default.md` 及对应题材文件（`portrait.md` / `landscape.md`）。**用户当前明确指令优先级高于静态 Taste 文件。**

---

## 标准 5 步工作流

### Step 1：诊断原片与读取基准
1. 调用 `trlr_health` 确认连通与 Catalog 授权。
2. 调用 `trlr_get_current_selection` 确定当前目标 `photo_uuid`、`file_name` 与虚拟副本状态。
3. 并行读取原片信息（均使用 `display=false`，仅作内部观察）：
   - `trlr_get_photo_preview`：视觉检查曝光、高光/阴影细节、主体肤色与环境主色。
   - `trlr_image_measure`：获取原片客观明暗与色相分布。
   - `trlr_get_photo_settings`：读取当前 Develop 基准设置。

### Step 2：检索候选 & **先发 Contact Sheet 确认样张（硬门槛）**
1. 运行混合检索脚本生成带三区 Lab 色标与中文摘要的 Contact Sheet：
   ```powershell
   python scripts/search_looks.py "<风格/场景/作者关键词>" --limit 6 --source-measure "<measure_json_or_path>" --contact-sheet "tmp/contact_sheet_latest.jpg" --json
   ```
   - 若用户未指定风格词，留空 `query`（`""`），脚本会结合 `trlr_image_measure` 自动按原片影调与色相智能推荐。
   - 若处于仅含公开索引、尚未同步本地样张图片的回退模式下（未生成 Contact Sheet），向用户说明如何运行 `sync_nikon_recipe_catalog.py` / `sync_panasonic_lut_catalog.py` 同步本地样张，或请用户提供自备参考图后继续。
2. 将生成的 Contact Sheet 图片嵌入回复正文（`![仿色候选样张](<绝对路径>)`），并附精简编号列表（编号 / 名称 / 创作者 / 库 / 证据类型 / 核心观感与契合原因）。
3. **在此停下等待用户确认**：请用户回复编号、指定偏好的参考图，或要求换一批/补充风格词。**未经用户选定样张，不得创建工作副本或写入任何 Lightroom 参数。**
   - *仅两类例外可跳过选图停顿*：① 用户已明确点名某套配方/LUT 且要求“直接按这套修不用再问”；② 用户在对话中直接上传了自己的单张参考图。

### Step 3：色彩解构与 5 层方案设计
1. 用 `read_file` 查看用户选中的参考样张高清原图（不要只看拼图缩略图）。
2. 结合该条目的 `lab_fingerprint`（暗部/中间调/高光色偏、曲线 `black_lift` / `highlight_rolloff` / `dynamic_spread`、LR 8 色相占比）与 `colorist_analysis.lightroom_strategy`，制定针对**当前原片**的 5 层调色方案：
   - **基底归正**：先校正原片白平衡与曝光，让“起点”对齐后再做风格偏移；
   - **影调曲线**：`ToneCurvePV2012` 定黑位抬起/压实、中灰反差与高光滚落（必要时辅以 R/G/B 微量分通道曲线）；
   - **三轮调色 / 分离色调**：`ColorGrade*` / `SplitToning*` 建立暗部冷暖倾向、高光色调与中间调氛围；
   - **HSL 8 色关系**：精准迁移色相偏移与饱和度层级，**独立保护橙红肤色**；
   - **原生 AI 蒙版评估**：仅在全局无法兼顾主体与环境时，才在后续轮次启用 `trlr_native_mask`（`subject` / `sky` / `background`）。

### Step 4：建立唯一工作副本 & 视觉闭环迭代（最多 2–3 轮）
1. **建立/复用工作副本**：若本会话尚未建立工作副本，仅调用一次 `trlr_create_episode(source_uuid=..., mode="source_edit", label=...)`，将返回的 `versions[0].photo_uuid` 作为本照片唯一工作副本。**绝不写入主原片。**
2. **第 1 轮（主框架落盘）**：读取工作副本的 `trlr_get_photo_settings` 拿到新鲜 `settings_token`，用 `trlr_apply_settings(..., render=true, display=false)` 一次性写入基础影调 + 曲线 + 三轮/分离色调 + HSL 核心关系，检查 `readback_mismatches`。
3. **第 2 轮（视觉复核与量化纠偏）**：
   - 仔细对比第 1 轮渲染图与选中参考样张的差距；必要时用 `trlr_image_measure` 或 `trlr_color_patch_measure` 检查肤色与暗部/高光 Lab 倾向。
   - 针对过冲或不足进行一轮精细微调；若画面存在明显主体/天空分离需求，按需用 `trlr_native_mask`（先 `inspect` 再 `create`/`update`）做克制的局部提亮或压暗，并重新观察渲染图。
4. **第 3 轮（封顶收口）**：仅在第 2 轮仍有明显色偏或光比失衡时补最后一轮微调；画面协调即停止，**严禁为追求参考图而毁坏原片动态范围或肤色**。
   - *多强度/多分支对比*：若用户想看不同风格浓度或方案对比，可使用独立 `Episode` 版本或 `trlr_render_parameter_variants` 生成 1–5 档变体后交付挑选。

### Step 5：成品交付、强制归因与 Taste 沉淀
1. **正文交付成品图**：对最终满意的那次 `operation_id` 调用 `trlr_get_settings_operation(operation_id, include_preview=true, display=true)`，将返回图片嵌入回复正文（不重算、不重复编辑）。
2. **必须汇报以下归因与说明**：
   - 编辑照片文件名及工作副本 UUID；
   - 主参考样张：`库名 — 名称 (ID) — 创作者`、来源页面链接、证据类型（如 `official_still` / `official_after_image` / `official_example_video_thumbnail` / `custom_reference`）与参考强度（贴近仿色 / 宽松参考）；
   - **模仿了哪些特征** vs **为适配当前原片做了哪些独立调整**；
   - 核心参数与蒙版变动摘要、任何 `readback_mismatches`、以及回退方式（`trlr_reset` / 保留的工作副本）。
3. **Taste 学习**：若用户随后提出明确的审美纠偏或偏好确认，按 [references/taste-workflow.md](references/taste-workflow.md) 提炼 1–2 条通用原则，经用户同意后运行 `scripts/add_taste.py` 写入。

---

## 批量修图规范
当用户在 Lightroom 中选择了多张照片时：
1. 先按上述 Step 1–5 挑 **1 张代表样片** 完成 Contact Sheet 选样张与试修，正文交付试修对比图。
2. 获得用户明确确认后，再将其风格基线按单张实际曝光与白平衡差异适配应用到其余已选照片的工作副本上。
