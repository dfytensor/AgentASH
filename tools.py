"""
阶段提交工具 — agent 通过 agno 原生 tool calling 直接提交结构化结果

这是整个系统从"正则解析 JSON 文本"切换到"原生 tool calling"方案的核心文件。
每个流水线阶段对应一个提交函数，agent 完成思考后直接调用对应函数，
把结构化数据作为函数参数传入。agno 框架自动解析 LLM 生成的 tool_call 参数
并调用 Python 函数，整个流程不需要任何 JSON 字符串正则匹配和手动解析。

设计思想（数据流链路）：
  触发：pipeline 调用 agent.run(prompt)
  指令：LLM 生成 tool_call，agno 解析参数，调用 submit_xxx()
  数据：submit_xxx() 把结构化数据写入 _stage_results 字典
  反馈：pipeline 通过 get_stage_result() 读取结果返回给用户

  _stage_results 使用 pop 读取，读完即删，防止残留数据污染下次调用。

  复杂参数（list/dict）使用 Any 类型声明，因为部分模型有时会把数组/对象
  作为 JSON 字符串传递而非原生类型，_ensure_parsed() 统一处理这两种情况。

 共享数据：
   _stage_results        所有阶段的提交结果暂存字典，agent 写入，pipeline 读取
   _writing_accumulator  写手逐节拍正文累积器，submit_beat 写入，get_chapter_prose 读取
 
 关键方法：
   submit_spark(...)             灵感扩展阶段提交
   submit_synopsis(...)          故事梗概阶段提交
   submit_outline(...)           大纲设计阶段提交
   submit_character(...)         人物设计阶段提交
   submit_plot(...)              情节设计阶段提交
   submit_scene(...)             场景设计阶段提交
   submit_chapter_outline(...)   章节细纲阶段提交
   submit_beat(...)              写手逐节拍提交(含写手情感状态)
   submit_review(...)            审核阶段提交
   get_stage_result(stage)       pipeline 调用：读取并清除某阶段的结果
   get_chapter_prose()           pipeline 调用：读取并清除写手累积的章节正文

调用示例（在 agents.py 中把工具传给 agent）：
  from tools import submit_spark
  agent = Agent(tools=[submit_spark], ...)

调用示例（在 pipeline.py 中 agent 运行后读取结果）：
  from tools import get_stage_result
  agent.run(prompt)
  data = get_stage_result("spark")
"""

import json
from typing import Any


_stage_results = {}
_writing_accumulator = {}


def _ensure_parsed(value, expected_type):
    """确保值是期望的 Python 类型，兼容 LLM tool calling 的各种格式偏差。

    LLM tool calling 有三种常见格式问题：
    1. 把 list/dict 参数作为 JSON 字符串传递（如 '[{"name":"..."}]'）
    2. 把数组当作对象传递（如 {"0":{...},"1":{...}} 代替 [{...},{...}]）
    3. 把对象当作数组传递（如 [{key:val}] 代替 {key:val}）
    这个函数统一处理这些情况，让 submit 函数总能拿到正确的 Python 类型。

    调用示例：
        characters = _ensure_parsed(characters, list)   # list/str/dict 都能转
        reader_match = _ensure_parsed(reader_match, dict)  # dict/str/list 都能转
    """
    if isinstance(value, expected_type):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, expected_type):
                return parsed
            # JSON 解析成功但类型不匹配，递归处理解析后的值
            return _ensure_parsed(parsed, expected_type)
        except (json.JSONDecodeError, ValueError):
            pass
    # LLM 把数组当作对象传递：{"0":{...},"1":{...}} -> [{...},{...}]
    if expected_type is list and isinstance(value, dict):
        return list(value.values())
    # LLM 把对象当作数组传递：[{...}] -> 取第一个元素
    if expected_type is dict and isinstance(value, list):
        return value[0] if value else {}
    return value



def submit_spark(
    title: str,
    concept: str,
    genre: str,
    tone: str,
    themes: Any,
    emotion_core: Any,
    reader: Any,
) -> str:
    """提交灵感扩展的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        title: 小说标题
        concept: 核心概念描述(50-100字)
        genre: 类型(如现实主义、奇幻、科幻等)
        tone: 基调(如沉重、温暖、黑暗中的微光等)
        themes: 主题列表(3-5个字符串的数组)
        emotion_core: 情感核心对象，必须包含：
            one_sentence: 一句话描述终极情感-认知转变
            start_emotions: 起始情感态描述
            end_emotions: 终极情感态描述
            conflict: 核心情感冲突
            cognitive_shift: 读者应获得的认知转变
            archetype: 情感核心原型(废墟重建/认知颠覆/爱的救赎/孤独回响/成长代价/命运反抗/身份追寻/善恶灰度)
        reader: 读者对象，必须包含：
            group: 目标读者群描述
            W: 10维情感向量数组(归一化浮点数组和=1，顺序为 joy,sad,anger,fear,trust,disgust,love,desire,shame,calm)
    """
    themes = _ensure_parsed(themes, list)
    emotion_core = _ensure_parsed(emotion_core, dict)
    reader = _ensure_parsed(reader, dict)
    _stage_results["spark"] = {
        "title": title, "concept": concept, "genre": genre,
        "tone": tone, "themes": themes,
        "emotion_core": emotion_core, "reader": reader,
    }
    return f"灵感扩展已提交：{title}"



def submit_synopsis(
    synopsis: str,
    beginning: str,
    development: str,
    climax: str,
    ending: str,
    turning_points: Any,
    emotional_arc: str,
    estimated_chapters: int,
    global_hooks: Any = None,
) -> str:
    """提交故事梗概的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        synopsis: 完整梗概(500-800字)，涵盖开头、发展、高潮、结局
        beginning: 开头部分概述(100字)
        development: 发展部分概述(150字)
        climax: 高潮部分概述(100字)
        ending: 结局部分概述(100字)
        turning_points: 关键转折点列表(3-5个字符串)
        emotional_arc: 情感弧线描述(从起始到终极的变化路径，100字)
        estimated_chapters: 预估章节数(10-30之间的整数)
        global_hooks: 全局钩子列表(2-4个)，每个是对象，包含：
            name: 钩子名称(如"差点相认""未兑现的承诺""神秘符号")
            description: 钩子描述(30字，说明这个悬念如何贯穿故事)
            tension: 基础张力值(0.3-0.8，越高读者越放不下)
    """
    turning_points = _ensure_parsed(turning_points, list)
    global_hooks = _ensure_parsed(global_hooks, list) if global_hooks else []
    _stage_results["synopsis"] = {
        "synopsis": synopsis, "beginning": beginning,
        "development": development, "climax": climax, "ending": ending,
        "turning_points": turning_points, "emotional_arc": emotional_arc,
        "estimated_chapters": estimated_chapters,
        "global_hooks": global_hooks,
    }
    return f"故事梗概已提交，预估{estimated_chapters}章，{len(global_hooks)}个全局钩子"



def submit_outline(
    total_chapters: int,
    acts: Any,
    chapters: Any,
) -> str:
    """提交大纲设计的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        total_chapters: 总章节数(8-10的整数)
        acts: 五幕数组(5个对象)，每个对象包含：
            act: 幕数(1-5)
            name: 幕名
            chapters: 章节范围(如 [1,2,3])
            emotion_goal: 情感目标(20字以内)
            is_range: IS值范围描述
        chapters: 章节数组，每个对象包含：
            chapter: 章节序号
            act: 所属幕数
            title: 章节标题
            summary: 章节概要(40字以内)
            key_events: 关键事件列表(2个字符串)
            emotion_goal: 情感目标(15字以内)
            pov: 视角
    """
    acts = _ensure_parsed(acts, list)
    chapters = _ensure_parsed(chapters, list)
    _stage_results["outline"] = {
        "total_chapters": total_chapters,
        "acts": acts, "chapters": chapters,
    }
    return f"大纲已提交，共{total_chapters}章{len(acts)}幕"



def submit_character(
    characters: Any,
    reader_match: Any,
) -> str:
    """提交人物设计的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        characters: 角色数组(5个对象)，每个对象包含：
            name: 姓名
            role: 功能角色(主角/共鸣型/异频型/催化剂/镜像)
            age: 年龄
            backstory: 背景经历(80字)
            W_0: 10维情感向量(归一化浮点数组，各值0.01-0.6，和=1)
            core_contradiction: 核心情感矛盾
            defense_mechanism: 防御机制
            arc_direction: 弧光方向
            vulnerability: 脆弱点(可选)
            key_traits: 关键特征列表(可选)
        reader_match: 读者匹配度对象，包含：
            protagonist_rms: 主角与读者的匹配度(浮点数)
            group_coverage: 群覆盖率(浮点数)
    """
    characters = _ensure_parsed(characters, list)
    reader_match = _ensure_parsed(reader_match, dict)
    _stage_results["character"] = {
        "characters": characters, "reader_match": reader_match,
    }
    return f"人物设计已提交，共{len(characters)}个角色"



def submit_plot(
    events: Any,
    tension_curve: Any,
) -> str:
    """提交情节设计的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        events: 事件数组，每个对象包含：
            id: 事件ID(如 E1.1)
            chapter: 所在章节
            act: 所属幕数
            description: 事件描述(30字以内)
            involved: 涉及角色名列表
            IS: 情感强度值(0.1-1.0)
            change_type: 变化类型(临时/临时偏强/阶段性/永久/重大转折)
            direction: 方向(正向/负向/混合)
            character_impacts: 角色影响对象(每角色包含 delta_summary 和 behavior_shift)
            emotion_core_progress: 情感核心推进度(1-10)
        tension_curve: 张力曲线数组，每个对象包含：
            event_id: 事件ID
            tension: 张力值(0-1)
    """
    events = _ensure_parsed(events, list)
    tension_curve = _ensure_parsed(tension_curve, list)
    _stage_results["plot"] = {
        "events": events, "tension_curve": tension_curve,
    }
    return f"情节设计已提交，共{len(events)}个事件"



def submit_scene(scenes: Any) -> str:
    """提交场景设计的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        scenes: 场景数组，每个对象包含：
            id: 场景ID(如 S1.1)
            chapter: 所在章节
            event_id: 关联事件ID
            name: 场景名称
            setting: 场景设定(20字)
            atmosphere: 氛围描述(30字)
            sensory: 感官对象，包含 visual/auditory/tactile/olfactory
            key_image: 核心意象(15字)
            emotion_color: 情感色彩
    """
    scenes = _ensure_parsed(scenes, list)
    _stage_results["scene"] = {"scenes": scenes}
    return f"场景设计已提交，共{len(scenes)}个场景"



def submit_chapter_outline(chapter_outline: Any) -> str:
    """提交章节细纲的结构化结果。完成思考后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        chapter_outline: 章节细纲对象，包含：
            chapter: 章节序号
            title: 章节标题
            length_feel: 篇幅感(短篇/中篇/长篇)
            pov: 视角
            opening: 开头设计(20字)
            closing: 结尾设计(20字)
            closing_hook: 章末钩子对象，包含：
                type: 钩子类型(悬念/反转/未解/暗示/冲突升级)
                description: 钩子描述(30字，这章结尾留什么让读者放不下)
                bait: 诱饵(15字，读者最想知道的那一个东西)
            beats: 叙事节拍数组(5-7个)，每个包含 type/description/characters/emotion/pacing/intensity
            key_dialogues: 关键对话数组(2-3个)，每个包含 characters/topic/subtext
            active_hooks: 本章激活的全局钩子名称列表(从synopsis的global_hooks中选取)
            notes: 备注(30字)
            word_target: 目标字数(可选)
    """
    chapter_outline = _ensure_parsed(chapter_outline, dict)
    if isinstance(chapter_outline, str):
        try:
            chapter_outline = json.loads(chapter_outline)
        except (json.JSONDecodeError, ValueError):
            chapter_outline = {"chapter": 0, "notes": chapter_outline}
    _stage_results["chapter_outline"] = chapter_outline
    ch = chapter_outline.get("chapter", "?")
    hook = chapter_outline.get("closing_hook", {})
    hook_desc = hook.get("bait", "") or hook.get("description", "")
    return f"第{ch}章细纲已提交，章末钩子: {hook_desc}"



def submit_review(
    score: int,
    passed: bool,
    strengths: Any,
    issues: Any,
    overall: str,
) -> str:
    """提交审核结果的结构化数据。完成审核后调用此工具提交，不要直接输出 JSON 文本。

    Args:
        score: 总分(1-10整数)
        passed: 是否通过(score >= 7 为通过)
        strengths: 优点列表(字符串数组)
        issues: 问题列表，每个对象包含：
            dimension: 审核维度名
            description: 问题描述
            suggestion: 修改建议(具体可执行的)
        overall: 总体评价(50字)
    """
    strengths = _ensure_parsed(strengths, list)
    issues = _ensure_parsed(issues, list)
    _stage_results["review"] = {
        "score": score, "passed": passed,
        "strengths": strengths, "issues": issues, "overall": overall,
    }
    return f"审核完成，得分{score}/10，{'通过' if passed else '未通过'}"



def submit_beat(
    beat_index: int,
    prose: str,
    writer_emotion: str,
    writer_W: Any = None,
) -> str:
    """提交一个叙事节拍的正文和写手此刻的情感状态。每写完一个节拍必须立即调用此工具。

    Args:
        beat_index: 节拍序号(从1开始)
        prose: 这个节拍的小说正文(300-500字)
        writer_emotion: 写完这段后你现在的情感状态描述(20字)
        writer_W: 你此刻的10维情感向量(归一化浮点数组和=1，顺序joy,sad,anger,fear,trust,disgust,love,desire,shame,calm)
    """
    writer_W = _ensure_parsed(writer_W, list) if writer_W else None
    session = "current"
    if session not in _writing_accumulator:
        _writing_accumulator[session] = {"beats": [], "current_W": None}
    _writing_accumulator[session]["beats"].append({
        "beat_index": beat_index,
        "prose": prose,
        "writer_emotion": writer_emotion,
        "writer_W": writer_W,
    })
    _writing_accumulator[session]["current_W"] = writer_W
    total = sum(len(b["prose"]) for b in _writing_accumulator[session]["beats"])
    return f"节拍{beat_index}已提交({len(prose)}字)，累计{total}字。你的情感: {writer_emotion}"



def get_chapter_prose():
    """读取并清除写手累积的章节正文。

    pipeline 在写作 agent 完成后调用此函数获取拼接的正文和最终情感状态。
    同时返回每个节拍的情感追踪记录，用于分析和后续章节衔接。
    """
    session = "current"
    if session not in _writing_accumulator:
        return None, None, None
    data = _writing_accumulator.pop(session)
    prose = "\n\n".join(b["prose"] for b in data["beats"])
    emotion_trace = [
        {"beat": b["beat_index"], "emotion": b["writer_emotion"], "W": b["writer_W"]}
        for b in data["beats"]
    ]
    return prose, data.get("current_W"), emotion_trace



def get_stage_result(stage):
    """读取并清除某个阶段的提交结果。

    pipeline 在 agent.run() 之后调用此函数获取结构化数据。
    使用 pop 而不是 get，读完即删，防止残留数据影响下次调用。
    如果 agent 没有调用工具提交数据，返回 None。

    调用示例：
        data = get_stage_result("spark")
        if data is None:
            print("agent 未提交数据，需要重试")
    """
    return _stage_results.pop(stage, None)
