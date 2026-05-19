# AgentASH — 渐进式 AI 小说写作系统

一句话灵感 → 完整小说。8 阶段流水线，写手拥有情感共振系统，文风随写作内容实时变化。

## 前置要求

- Python 3.11+
- [LM Studio](https://lmstudio.ai/) 已安装并运行
- LM Studio 中加载了一个支持 function calling 的模型，开启本地服务端口 `3000`

支持的模型（已测试）：
- `qwen/qwen3.5-9b`
- `qwen/qwen3.6-35b-a3b`

## 安装

```bash
git clone <repo-url> AgentASH
cd AgentASH
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/Mac

pip install agno==2.6.1
```

## 配置

打开 `config.py`，确认模型设置匹配你的 LM Studio：

```python
# config.py 第 55-60 行
return LMStudio(
    id="qwen/qwen3.5-9b",          # 模型名（改为你在 LM Studio 中加载的模型）
    base_url="http://127.0.0.1:3000/v1",  # LM Studio 本地服务地址
    max_tokens=max_tokens,
    timeout=3600,
)
```

如果你的 LM Studio 使用不同端口，修改 `base_url` 即可。

## 快速开始

### 1. 启动 LM Studio

打开 LM Studio，加载模型，点击 "Start Server"，确认服务运行在 `localhost:3000`。

### 2. 启动系统

```bash
python main.py
```

你会看到：

```
+=============================================+
|   小说写作系统 v2.0 — 渐进式创作引擎         |
|                                             |
|   灵感->梗概->大纲->人物->情节->场景->细纲->写作  |
+=============================================+

你>
```

### 3. 一句话开始写小说

```
你> /new 一个在废墟中发现唯一一株绿苗的女孩的故事
```

系统自动执行完整流水线：

```
Stage 1/8: 灵感扩展  → 标题、概念、情感核心、目标读者
Stage 2/8: 故事梗概  → 完整故事弧线、转折点
Stage 3/8: 大纲设计  → 五幕结构、8-10章大纲
Stage 4/8: 人物设计  → 5个角色的情感系统
Stage 5/8: 情节设计  → 每章的事件序列、IS值
Stage 6/8: 场景设计  → 关键场景的感官描写
Stage 7/8: 章节细纲  → 逐章的叙事节拍
Stage 8/8: 逐章写作  → 逐节拍写正文，写手情感共振
```

每个阶段完成后会展示结果，你可以选择：

```
> 接受(a) / 重试(r) / 放弃(q):
```

- **直接回车或 `a`**：接受并保存，进入下一阶段
- **`r`**：不满意，重试本阶段
- **`q`**：跳过本阶段

写作阶段（Stage 8）自动保存，不需要确认。

## 完整命令列表

| 命令 | 说明 | 示例 |
|------|------|------|
| `/new <灵感>` | 从灵感开始新项目 | `/new 一个废墟中的故事` |
| `/resume <项目名>` | 恢复已有项目 | `/resume 废墟微光` |
| `/go` | 继续当前项目下一个未完成阶段 | `/go` |
| `/list` | 列出所有项目 | `/list` |
| `/status` | 查看当前项目进度 | `/status` |
| `/stage <阶段>` | 重新执行指定阶段 | `/stage character` |
| `/write [章节号]` | 写作指定章节（默认下一章） | `/write 3` |
| `/review <章节号>` | 审核章节质量 | `/review 1` |
| `/assemble` | 合成完整版 | `/assemble` |
| `/help` | 显示帮助 | `/help` |
| `/quit` | 退出 | `/quit` |

也可以直接输入文字（不带 `/`），系统会把它当作新项目的灵感。

## 写手情感共振系统

Stage 8 的写手 agent 拥有自己的 10 维情感向量 `W_writer`：

```
[joy, sad, anger, fear, trust, disgust, love, desire, shame, calm]
```

写作过程中：

1. 写手读到一个悲伤场景 → `sad` 维度上升 → 下一个节拍的文风自然变沉滞
2. 写到一个惊吓瞬间 → `fear` 飙升 → 接下来句子变碎、断裂
3. 写到温暖回忆 → `joy/trust` 上升 → 文风松弛、有呼吸感

每个节拍写完后，写手通过 `submit_beat` 提交正文和当前情感状态。Pipeline 收集所有节拍拼接为完整章节，并打印情感轨迹：

```
[情感轨迹] 疲惫警觉中带着坚持 → 坚定与怀疑 → 震惊泪水 → 怜惜敬畏
```

## 项目目录结构

```
AgentASH/
├── config.py              # 模型和常量配置
├── utils.py               # 工具函数
├── store.py               # 项目数据持久化
├── tools.py               # Agent tool calling 提交工具
├── agents.py              # 9 个创作 agent 定义
├── pipeline.py            # 8 阶段流水线编排
├── main.py                # 命令行交互入口
└── novels/                # 项目数据目录
    └── 废墟微光/
        ├── spark.json          # 灵感扩展结果
        ├── synopsis.json       # 故事梗概
        ├── outline.json        # 五幕大纲
        ├── character.json      # 人物情感系统
        ├── plot.json           # 情节事件序列
        ├── scene.json          # 场景设计
        ├── chapter_outline.json # 所有章节细纲
        ├── chapters/
        │   ├── chapter_001.txt
        │   ├── chapter_002.txt
        │   └── ...
        └── 废墟微光_完整版.txt  # /assemble 生成的完整版
```

## 8 阶段流水线详解

| 阶段 | 中文名 | 输入 | 输出 | 耗时参考 |
|------|--------|------|------|----------|
| spark | 灵感扩展 | 一句话灵感 | 标题、概念、情感核心、目标读者 | 30-90s |
| synopsis | 故事梗概 | spark | 完整故事弧线、转折点 | 30-160s |
| outline | 大纲设计 | spark + synopsis | 五幕结构、8-10章大纲 | 30-210s |
| character | 人物设计 | spark + synopsis + outline | 5角色情感系统 | 80-290s |
| plot | 情节设计 | spark + outline + character | 事件序列、IS值 | 100-420s |
| scene | 场景设计 | spark + plot + character | 感官场景 | 30-160s |
| chapter_outline | 章节细纲 | 全部上述 | 每章叙事节拍（逐章执行） | 20-70s/章 |
| writing | 逐章写作 | 全部上述 + 细纲 | 正文（逐章执行） | 40-120s/章 |

耗时取决于本地模型速度和内容复杂度。

## 常见问题

### agent 返回数据为空

模型偶尔会不调用工具直接输出文本。系统会自动重试。如果反复失败，检查 LM Studio 日志确认 function calling 是否正常。

### 写作质量不满意

用 `/stage` 重跑特定阶段调整方向，或用 `/write` 重写特定章节。阶段之间的数据会自动传递。

### 想换模型

编辑 `config.py` 中的 `id` 参数，改为你在 LM Studio 中加载的模型名。较大的模型（35B+）写作质量明显更好。

### 中断后恢复

`/resume <项目名>` 恢复项目，`/go` 从中断处继续。已完成的阶段会自动跳过。

## 编程调用

不想用命令行，也可以直接在 Python 中调用：

```python
from store import Project
from pipeline import Pipeline

# 创建或加载项目
project = Project("我的小说")
pipeline = Pipeline(project)

# 执行单个阶段
spark_data = pipeline.run_stage("spark", intent="一个关于时间旅行的故事")
project.save("spark", spark_data)

# 执行完整流水线
synopsis = pipeline.run_stage("synopsis")
project.save("synopsis", synopsis)

# 写特定章节
prose = pipeline.run_stage("writing", chapter_num=1)
project.save_chapter(1, prose)

# 审核章节
content = project.get_chapter(1)
review = pipeline.run_review(1, content)
print(review["score"])
```

## 技术栈

- **Python 3.11+**
- **agno 2.6.1** — AI agent 框架，原生 tool calling
- **LM Studio** — 本地大模型服务，OpenAI 兼容 API
- 无需 GPU 云服务，完全本地运行
