# Lightroom Look Match（中文仿色技能）

面向 **Adobe Lightroom Classic + ToneRelay Lightroom MCP** 的智能参考图仿色 Skill。通过**视觉审美解构 + CIELAB 色彩指纹 + ToneRelay 原生 60 项全局参数与 AI 蒙版**，实现非破坏、可微调的专业仿色工作流，并内置「先发 Contact Sheet 确认样张，再动滑块」的交互闸门与个人审美 Taste 记忆系统。

> [!NOTE]
> **公开仓库脱敏与版权边界**  
> 本公开仓库仅提供 Skill 流程、调色规范、195 套风格（142 套尼康云创 + 53 套松下 LUMIX LUT）的**脱敏中文工作流解读索引**以及本地建库工具。第三方官方样张图片、官方原始说明、机内参数与带签名 URL 均不随仓库分发，详见 [NOTICE.md](NOTICE.md)。

---

## 核心能力

1. **195 套脱敏公开风格索引 + 本地无缝升级**
   - 公开索引 [references/public-style-index-v2.json](references/public-style-index-v2.json) 涵盖 **142 套尼康云创（Nikon Imaging Cloud）** 与 **53 套松下 LUMIX LUT** 的非官方中文调色策略解读（含暗/中/高三区倾向、曲线风格、肤色处理、Lightroom 分层思路与双语标签）。
   - 在本机运行同步脚本抓回官方展示图后，自动升级为含 **CIELAB 三区色偏 + 7 分位影调曲线 + LR 8 色相分布** 的完整本地库与 **Contact Sheet 拼图选样**模式。
2. **先发 Contact Sheet 选样张，再动 Lightroom 滑块**
   - 每次调色前先用 `scripts/search_looks.py` 检索候选，渲染带等比缩略图、暗/中/高三区 Lab 色块与中文总结的 Contact Sheet 拼图；
   - 待用户回复确认编号或补充偏好后，再通过 ToneRelay 建立隔离工作副本开始调色。
3. **释放 ToneRelay 全 60 全局参数 + 原生 AI 蒙版**
   - 覆盖基础影调、白平衡、**RGB 点曲线**、**Color Grading 三轮调色**、**Split Toning 分离色调**、**HSL 全 24 键**与 **`trlr_native_mask`（主体/天空/背景）**；
   - 默认仅在隔离工作副本上做最多 2–3 轮视觉闭环迭代，不改主原片，支持随时 `trlr_reset` 回退。
4. **自定义参考图 + 个人审美 Taste 记忆**
   - 支持用 `scripts/add_custom_look.py` 将自备参考图纳入统一检索池；
   - 支持用 `scripts/add_taste.py` 将确认后的长期审美偏好沉淀到 `%USERPROFILE%\.photo-grade\tastes\`。

---

## 快速安装与本地建库

### 1. 安装 Skill 到 Antigravity 全局目录

将本仓库克隆或复制到全局技能目录（例如 `~/.gemini/config/skills/lightroom-look-match/`），并将 `assets/tastes/` 下的初始模板复制到 `~/.photo-grade/tastes/`（如已有个人偏好文件可跳过覆盖）。

确保 Python 环境已安装基础图像处理库：`Pillow`、`numpy`、`scikit-image`、`beautifulsoup4`（用于同步松下网页）。

### 2. 在本机同步官方参考样张并构建 CIELAB 完整索引（推荐）

公开仓库默认工作在“文本语义检索回退模式”。按顺序执行以下 4 步即可在几分钟内构建本机完整图文检索与 Contact Sheet 能力（同步产物均被 `.gitignore` 排除）：

```powershell
# 1. 礼貌限速同步尼康云创公开目录与官方展示样张（142 套）
python scripts/sync_nikon_recipe_catalog.py --skill-root .

# 2. 同步松下 LUMIX Color Lab 官方样片（可选附加 AU Creator 资源目录）
python scripts/sync_panasonic_lut_catalog.py

# 3. 提取全部本地样张的 CIELAB 三区色偏、7 分位曲线与 8 色相指纹
python scripts/build_lab_fingerprints.py

# 4. 合并本地 Lab 指纹与公开仓库自带的 195 条中文调色师解读
python scripts/merge_unified_index.py
```

---

## 常用脚本命令

```powershell
# 1. 按风格检索候选并生成 Contact Sheet 拼图
python scripts/search_looks.py "电影感冷调人像" --limit 6 --contact-sheet tmp/sheet.jpg --json

# 2. 结合原片预览图或 trlr_image_measure 统计自动做相容性推荐
python scripts/search_looks.py "" --source-image "path/to/preview.jpg" --limit 6

# 3. 注册自定义参考样张到本机检索池
python scripts/add_custom_look.py --image "assets/custom/my_ref.jpg" --name "我的胶片青橙" --mood-tags "电影感,青橙"

# 4. 追加经用户确认的长期审美偏好
python scripts/add_taste.py --taste-file _default.md --entry "偏好暗部保留可用纹理，不压成死黑"
```

---

## 仓库目录结构

```text
lightroom-look-match/
├── SKILL.md                           # Skill 核心工作流指令
├── README.md                          # 中文使用说明
├── NOTICE.md                          # 版权与脱敏边界声明
├── .gitignore                         # 严格排除本地样张、原始抓取与签名 URL
├── assets/
│   ├── custom/                        # 用户自备参考图目录
│   └── tastes/                        # 中文初始审美偏好模板（_default / portrait / landscape）
├── references/
│   ├── public-style-index-v2.json     # 195 套脱敏公开风格索引
│   ├── public-annotations.json        # 195 套非官方中文调色策略解读（供本地建库复用）
│   ├── catalog.md                     # 人类可读中文风格目录
│   ├── grading-playbook.md            # ToneRelay 60 参数映射与防崩坏护栏
│   └── taste-workflow.md              # 个人审美记忆与归因规范
└── scripts/
    ├── search_looks.py                # 混合检索 + Contact Sheet 生成（自动兼容公开回退模式）
    ├── build_lab_fingerprints.py      # CIELAB 三区与影调指纹提取
    ├── merge_unified_index.py         # 合并 Lab 指纹与标注生成本地 style-index-v2.json
    ├── export_public_index.py         # 导出脱敏公开索引与目录
    ├── add_custom_look.py             # 注册自定义参考图
    ├── add_taste.py                   # 追加确认后的个人审美偏好
    ├── sync_nikon_recipe_catalog.py   # 尼康云创本地同步脚本
    └── sync_panasonic_lut_catalog.py  # 松下 LUMIX 本地同步脚本
```

---

## 构建说明

本 Skill 的工作流架构、CIELAB 三区色彩指纹提取管线、195 套样张离线视觉调色策略精标，以及面向 ToneRelay Lightroom MCP 60 项全局参数与原生 AI 蒙版的仿色规范，均基于 **Google Antigravity（反重力）** 平台与 **Gemini 4** 模型构建完成。

