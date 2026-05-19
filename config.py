"""
配置文件 — 集中管理所有常量和模型创建函数

整个小说创作系统用到的所有配置项都在这里：情感维度、流水线阶段、模型参数。
修改这里就能全局影响所有模块，不需要到处找配置散落在哪里。

关键数据：
  EMOTION_DIMS      10维情感向量维度名称列表，顺序固定，所有 W 向量都按这个顺序解读
  STAGES            8个流水线阶段的 (阶段键, 中文名) 列表，顺序即执行顺序
  make_model()      创建 LLM 模型实例，所有 agent 通过这个函数获取模型连接

调用示例：
  from config import make_model, EMOTION_DIMS
  model = make_model(8000)                    # 创建 max_tokens=8000 的模型
  print(EMOTION_DIMS)                         # ['joy', 'sad', 'anger', ...]
"""

import os
from agno.models.lmstudio import LMStudio


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
NOVELS_DIR = os.path.join(BASE_DIR, "novels")


EMOTION_DIMS = ["joy", "sad", "anger", "fear", "trust", "disgust", "love", "desire", "shame", "calm"]
EMOTION_DIMS_STR = ",".join(EMOTION_DIMS)


STAGES = [
    ("spark", "灵感扩展"),
    ("synopsis", "故事梗概"),
    ("outline", "大纲设计"),
    ("character", "人物设计"),
    ("plot", "情节设计"),
    ("scene", "场景设计"),
    ("chapter_outline", "章节细纲"),
    ("writing", "逐章写作"),
]

STAGE_KEYS = [s[0] for s in STAGES]
STAGE_NAMES = {s[0]: s[1] for s in STAGES}


def make_model(max_tokens=16000):
    """创建 LLM 模型实例，连接本地 LMStudio 服务。

    所有 agent 都通过这个函数获取模型，方便统一修改模型参数。
    LMStudio 通过 OpenAI 兼容 API 提供服务，支持 function calling。

    调用示例：
        model = make_model(8000)    # max_tokens=8000，适合大纲、人物等中等长度输出
        model = make_model()        # 默认 16000，适合灵感、写作等长输出
    """
    return LMStudio(
        id="qwen/qwen3.5-9b",
        base_url="http://127.0.0.1:3000/v1",
        max_tokens=max_tokens,
        timeout=3600,
    )
