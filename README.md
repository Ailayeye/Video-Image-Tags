# vtag · 视频关键词打标（本地、离线、无审查）

给一批视频自动打中文关键词标签。C++ 单体 exe，本地跑，不联网、不上传、不过滤内容；**模型、路径、词表、阈值全部在 `config\` 的文本文件里改**，不用重新编译。



三种模式同一个 exe，`--mode` 切换：

| 模式 | 怎么打标 | 本机耗时 | 适合 |
|---|---|---|---|
| **clip** | 中文 CLIP 零样本，跟固定词表比相似度 | 很快，主要是抽帧和一次文本向量 | 大批量筛选、要“命中时间段”、标签可控 |
| **vlm** | Qwen2.5-VL-3B 逐帧写一句中文描述，再从描述里抽词 | 慢，每帧一次推理 | 几百条、想知道“它看到了什么”、要摘要 |
| **hybrid** | CLIP 全量 + 只把“没把握的帧”送 VLM | 中，接近 clip | 要 CLIP 的覆盖率 + VLM 的发现新词 |

> VLM 也可以不跑本机：`[vlm] provider = openai / anthropic / gemini` 直接调云端接口（OpenAI 兼容、Claude、Gemini），见 [接口模型](docs/07-接口模型.md)。

> 想先看效果：**双击 `试跑三种模式.bat`**，各跑 5 条视频三种模式，结果分别落在 `out_try_clip\` / `out_try_vlm\` / `out_try_hybrid\`。
>
> 或者命令行：`.\build\vtag.exe --max 5`（5 条视频，约 10 秒）

---

> 运行组件（VC++ 运行库、WebView2、ONNX Runtime、DirectML、llama.cpp、Python + opencv、模型清单）见
> [`docs\00-运行组件清单.md`](docs/00-运行组件清单.md)。新增依赖会先补到那张表里。

## 图形界面（图视频识别）

> 三步：**选素材 → 加载模型 → 开始**。模型加载失败会在头部直接标红，不会跑到一半才报错；
> 加载成功后改模式/模型会变回「模型未加载」。界面日志同时写 `work\studio_run.log`。


```powershell
.\build\图视频识别.exe        # 或者双击 dist\图视频识别-win64\图视频识别.bat
```

- 左栏：素材目录（可多个）、识别视频/图片开关、文件名过滤、模式、**词表（标签词表 / VLM 抽词表 / 提示句，都能就地新建和修改）**、模型与 mmproj、算力、参数、输出目录、文件操作
- 中间：结果表格（名称 / 类型 / 帧数 / 时长 / 标签 / 模式），勾选后可批量移动、复制、删到回收站、打包 zip；搜索支持 这种排除写法，配合全选/反选/取消全选
- 右下：日志（可清屏、可清空日志文件）；顶部：检查 / 加载模型 / 开始 / 停止 / 打开输出
- 「按 CSV 第一列操作…」：CSV 第一列填 id 或文件名，就能对这批文件做移动/复制/删除
- 启动时素材文件夹是空的（每次自己选，避免拿上次的目录误跑），参数默认每条取 10 帧

界面用 WebView2（Win11 自带；Win10 缺的话程序会提示并引导安装）。**不含缩略图**：结果是一次性拼好的表格，几千条也不卡；抽帧默认 4 进程并行（`[frames] workers`）。

界面和命令行共用同一份 `config\config.ini`，界面里的选择只在本次生效，不改配置文件。

---

## 三步用起来

```powershell
cd D:\vtag

# 1. 填视频目录（已经有值就跳过）
notepad config\config.ini        # [paths] video_dir = 你的视频目录

# 2. 自检
.\build\vtag.exe --check

# 3. 跑
.\build\vtag.exe                  # 默认 clip 模式，全部视频
notepad out\tags.csv              # 结果（Excel 直接开）

# 产物目录跟模式绑定：clip → out\，vlm → out_vlm\，hybrid → out_hybrid\
# 跑完会打一个「成功 N / 失败 N / 跳过 N」的汇总框；双击运行时窗口不会自己关
```

模型和运行库本机已经下好了（`models\` 9.7GB，含没用上的备选；`runtime\` 0.4GB）。换机器的话：

```powershell
python scripts\fetch_models.py --only all      # 或 --only clip / --only vlm
```

详细步骤见 **[docs/01-快速开始.md](docs/01-快速开始.md)**。

---

## 文档

| 文件 | 内容 |
|---|---|
| [docs/01-快速开始.md](docs/01-快速开始.md) | 安装、自检、跑第一条、全量跑、看结果、按需调参 |
| [docs/02-配置说明.md](docs/02-配置说明.md) | **每一个配置项**的意思和推荐值（含四种打分模式怎么选） |
| [docs/03-输出格式.md](docs/03-输出格式.md) | JSON / CSV / JSONL 的每个字段，怎么用标签筛文件 |
| [docs/04-三种模式.md](docs/04-三种模式.md) | clip / vlm / hybrid 的原理、实测数据、怎么选、怎么调 |
| [docs/05-编译与排错.md](docs/05-编译与排错.md) | 自己编译 + 按报错原文查问题（本机踩过的坑都在里面） |

---

## 目录

```
D:\vtag\
├── build\vtag.exe          ← 主程序
├── config\
│   ├── config.ini          ← 唯一需要改的文件（路径/模式/阈值都在里面）
│   ├── tags.general.txt    ← 默认通用词表（176 个标签，可随意改）
│   ├── prompts.txt         ← CLIP 的提示词模板
│   ├── vlm_prompt.txt      ← VLM 的描述提示词
│   └── vlm_keywords.txt    ← 从 VLM 描述里抽词的说法表
├── models\                 ← CLIP + Qwen2.5-VL + SmolVLM2（可删，删了用 clip 模式）
├── runtime\                ← onnxruntime / DirectML / llama.cpp
├── scripts\
│   ├── fetch_models.py     ← 下载模型和运行库（断点续传）
│   ├── extract_frames.py   ← 抽帧（cv2，中文路径安全）
│   └── build.ps1           ← 重新编译
├── work\                   ← 帧缓存、文本向量缓存、运行日志（可删）
├── out\                    ← 结果
├── docs\                   ← 文档
└── src\                    ← C++ 源码（约 5000 行，无第三方依赖除了 nlohmann/json）
```

**要备份的**：`config\`（你的配置和词表）。`models\` `runtime\` `work\` `out\` 都能重新生成。

---

## 环境要求

- Windows 10/11 x64
- Python 3.8+ 且装了 `opencv-python`（只用来抽帧，`python -c "import cv2"` 能过就行）
- 显卡：有独显更好（Intel Arc / NVIDIA / AMD 都走 DirectML），没有就 CPU（CLIP 在 CPU 上也能用，只是慢几倍；VLM 在 CPU 上会非常慢）
- 磁盘：clip 模式约 1GB（只有 CLIP 模型），clip+vlm 约 4.6GB（再加 Qwen2.5-VL-3B）；`models\` 里现在共 9.7GB，因为还留着没启用的备选（moondream2 3.5GB、SmolVLM2 三个 2.6GB），不要可以直接删
- **不需要** Visual Studio / CUDA / ffmpeg 运行（编译才要 VS）

---

## 想改什么 → 改哪里

| 想改 | 改 |
|---|---|
| 视频目录 | `config.ini` → `[paths] video_dir`（多个用逗号隔开） |
| 标签体系 | `config\tags.general.txt`（默认通用；`[分组]` + `标签 \|\| 同义词, 同义词`） |
| 标签多少/多干净 | `[clip] top_k`、`threshold`、`min_hits` |
| 抽帧密度（最影响速度） | `[frames] interval_sec` |
| 用哪个模型 | `[run] mode`、`[clip] model`、`[vlm] model` + `mmproj` |
| 输出什么 | `[output]` 那几项 |
| 临时改不想动配置 | 命令行：`--mode` `--device` `--video` `--out` `--filter` `--max` |

全部配置项在 [docs/02-配置说明.md](docs/02-配置说明.md)。

---

## 边界与已知限制

- **只做图片级打标**：不分析音频、不做语音识别、不做动作时序建模（“跳舞”是逐帧判断的比例，不是“跳了 12 秒”的精确动作识别）。
- **中文 CLIP 的余弦区分度很窄**（0.30~0.45 全挤在一起），所以分数只能用来排序，`min_cosine` 这类绝对阈值几乎不起作用；真正有效的是 `top_k`。
- **标签必须先在词表里**（clip/hybrid）。要“自动发现新词”就得跑 vlm 或 hybrid，看 `out\suggested_tags.txt` 再补词表。
- **不改视频文件**：全程只读视频、只写 `work\` 和 `out\`。
- 单进程单线程跑视频（模型内部并行）；几万条素材建议按目录分批 + 多开几个进程（用 `--filter` 切分，`--out` 分开）。
