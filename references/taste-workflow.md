# 个人审美记忆与 Taste 规则

## 优先级顺序

出现冲突时严格按以下顺序裁决：

1. **硬安全边界与 ToneRelay 协议**：绝不修改主原片、绝不绕过 Catalog 授权、绝不生图或抹除画质、严格遵循 `tonerelay-lightroom` 交付与回读规范。
2. **用户当前明确指令**：本次对话的风格选择、点名参数、或局部要求覆盖所有静态偏好。
3. **对应题材 Taste 文件**：`~/.photo-grade/tastes/portrait.md`、`landscape.md` 等。
4. **默认 Taste 文件**：`~/.photo-grade/tastes/_default.md`。

Taste 文件是**审美倾向指导**，不是固定滑块数值；必须先看原片再决定实际参数。

---

## 仿色归因要求

每次完成调色交付，必须明确告知用户：
- 编辑目标照片（文件名、工作副本 UUID / 版本）
- 主参考样张：`库名 — 名称 (ID) — 创作者`、来源链接、证据类型（`official_still` / `official_after_image` / `official_display_image` / `official_example_video_thumbnail` / `custom_reference`）与参考紧密度（贴近仿色 / 宽松参考）
- 模仿了参考样张的哪些视觉特征 vs 为适配当前原片光线/肤色/动态范围做了哪些独立调整
- 关键全局参数与原生蒙版变动、以及回退方式（`trlr_reset` 或保留的隔离工作副本）

---

## Taste 学习闭环

当用户在看图后给出明确的审美纠偏或正向确认时（例如“暗部别压这么死”“以后人像肤色别偏黄”“喜欢这种微抬黑的胶片空气感”）：

1. 提炼用户反馈背后**可跨照片复用**的审美偏好（不含具体文件名、一次性滑块数值或临时纠错）。
2. 总结成 **1–2 条**简洁中文偏好条目，并向用户确认是否写入。
3. 用户同意后，运行 `scripts/add_taste.py` 追加到对应文件：
   ```powershell
   python scripts/add_taste.py --taste-file _default.md --entry "偏好暗部保留可用纹理，不追求纯黑压死"
   ```
4. 禁止在用户沉默或未确认时自动写入 Taste 文件。
