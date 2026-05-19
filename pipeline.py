"""
流水线编排 — 8 阶段小说创作的执行引擎

这个文件实现了小说创作的完整流水线。每个阶段创建对应的 agent，组装上下文提示词，
运行 agent，agent 通过 tool calling 调用 submit_xxx() 工具提交结构化结果，
pipeline 通过 get_stage_result() 从共享存储中读取结果。
不再需要 extract_json() 正则解析。

 架构链路（触发事件 -> 指令执行 -> 数据修改 -> 效果反馈）：
   用户命令(main.py) 
     -> pipeline.run_stage(阶段名)        触发
     -> _run_xxx() 组装提示词并调用 agent  指令执行
     -> agent.run() -> tool.submit_xxx()   数据修改（写入 _stage_results）
     -> get_stage_result() 读取结果        效果反馈（返回给 main.py 显示）
   
   写手阶段特殊处理：
     写手 agent 逐节拍写作，每个节拍调用 submit_beat 提交正文 + 情感状态，
     pipeline 通过 get_chapter_prose() 获取拼接后的完整正文和情感轨迹。

关键方法：
  pipeline.run_stage(stage, **kwargs)     运行指定阶段，返回结构化数据字典
  pipeline.run_review(chapter_num, ...)   审核章节，返回审核结果字典

调用示例：
  from pipeline import Pipeline
  from store import Project
  project = Project("废墟上的微光")
  pipeline = Pipeline(project)
  spark_data = pipeline.run_stage("spark", intent="一个关于废墟的故事")
  review_data = pipeline.run_review(1, "第一章正文内容...")
"""

import json
import time
from config import STAGE_NAMES
from store import Project
from tools import get_stage_result, get_chapter_prose, _writing_accumulator
from agents import (
    create_spark_agent, create_synopsis_agent, create_outline_agent,
    create_character_agent, create_plot_agent, create_scene_agent,
    create_chapter_outline_agent, create_writer_agent, create_review_agent,
)


def log(msg):
    """打印日志并立即刷新输出，确保实时显示。"""
    print(msg, flush=True)


def call_agent(stage_name, agent, prompt):
    """调用 agent 运行并记录耗时和输出长度。

    这是所有阶段的统一调用入口，负责：发送提示词、记录日志、处理异常。
    agent 运行过程中如果调用了工具，agno 会自动处理 tool_call 循环。
    返回 agent 的文本回复内容（用于写作阶段），结构化数据从 get_stage_result() 获取。

    调用示例：
        resp = call_agent("灵感扩展", agent, "用户的创作灵感：...")
        # 结构化数据需要另外调用 get_stage_result("spark") 获取
    """
    log(f"  >> {stage_name} 思考中...")
    t0 = time.time()
    try:
        resp = agent.run(prompt)
        content = resp.content or ""
    except Exception as e:
        log(f"  [{stage_name}] 异常: {e}")
        content = ""
    elapsed = time.time() - t0
    log(f"  [{stage_name}] 完成, {elapsed:.0f}s, {len(content)}字")
    if len(content) < 50:
        log(f"  [{stage_name}] 响应过短: {content[:200]}")
    return content



class Pipeline:
    def __init__(self, project: Project):
        self.project = project
        self._agents = {}


    def _get_agent(self, stage):
        """获取或创建指定阶段的 agent，缓存避免重复创建。"""
        if stage not in self._agents:
            factory = {
                "spark": create_spark_agent,
                "synopsis": create_synopsis_agent,
                "outline": create_outline_agent,
                "character": create_character_agent,
                "plot": create_plot_agent,
                "scene": create_scene_agent,
                "chapter_outline": create_chapter_outline_agent,
                "review": create_review_agent,
            }
            self._agents[stage] = factory[stage]()
        return self._agents[stage]


    def run_stage(self, stage, **kwargs):
        """运行指定阶段，路由到对应的 _run_xxx 方法。

        调用示例：
            pipeline.run_stage("spark", intent="一个关于废墟的故事")
            pipeline.run_stage("writing", chapter_num=1)
        """
        handler = {
            "spark": self._run_spark,
            "synopsis": self._run_synopsis,
            "outline": self._run_outline,
            "character": self._run_character,
            "plot": self._run_plot,
            "scene": self._run_scene,
            "chapter_outline": self._run_chapter_outline,
            "writing": self._run_writing,
        }
        return handler[stage](**kwargs)


    def _run_spark(self, intent="", **kw):
        """Stage 1: 灵感扩展。把用户的一句话灵感扩展成完整的故事概念。

        数据流：用户灵感 -> agent 思考 -> submit_spark() -> _stage_results -> get_stage_result()
        """
        agent = self._get_agent("spark")
        prompt = f"用户的创作灵感：{intent}\n\n请扩展为完整的故事概念，然后调用 submit_spark 工具提交。"
        call_agent("灵感扩展", agent, prompt)
        return get_stage_result("spark")


    def _run_synopsis(self, **kw):
        """Stage 2: 故事梗概。根据故事概念撰写完整梗概。

        数据流：spark 数据 -> agent 思考 -> submit_synopsis() -> get_stage_result()
        """
        agent = self._get_agent("synopsis")
        spark = self.project.get("spark")
        ctx = json.dumps(spark, ensure_ascii=False, indent=2)
        prompt = f"故事概念：\n{ctx}\n\n请撰写完整的故事梗概，然后调用 submit_synopsis 工具提交。"
        call_agent("故事梗概", agent, prompt)
        return get_stage_result("synopsis")


    def _run_outline(self, **kw):
        """Stage 3: 大纲设计。根据梗概设计五幕章节大纲，8-12章。

        数据流：spark + synopsis -> agent 思考 -> submit_outline() -> get_stage_result()
        """
        agent = self._get_agent("outline")
        spark = self.project.get("spark", {})
        synopsis = self.project.get("synopsis", {})
        emo = spark.get("emotion_core", {})

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"类型：{spark.get('genre', '')}\n"
            f"基调：{spark.get('tone', '')}\n"
            f"主题：{spark.get('themes', [])}\n"
            f"情感核心：{emo.get('one_sentence', '')}\n"
            f"核心冲突：{emo.get('conflict', '')}\n"
            f"情感弧线：{synopsis.get('emotional_arc', '')}\n"
            f"预估章节数：{synopsis.get('estimated_chapters', 15)}\n\n"
            f"故事梗概：\n{synopsis.get('synopsis', '')}\n\n"
            f"转折点：{synopsis.get('turning_points', [])}"
        )
        prompt = (
            f"{ctx}\n\n请设计完整的章节大纲，按五幕情感动力学模型组织。"
            f"总章节数控制在8-12章。每章summary控制在50字以内。"
            f"然后调用 submit_outline 工具提交。"
        )
        call_agent("大纲设计", agent, prompt)
        return get_stage_result("outline")


    def _run_character(self, **kw):
        """Stage 4: 人物设计。设计5个角色及情感系统。

        数据流：spark + synopsis + outline -> agent -> submit_character() -> get_stage_result()
        """
        agent = self._get_agent("character")
        spark = self.project.get("spark", {})
        synopsis = self.project.get("synopsis", {})
        outline = self.project.get("outline", {})
        emo = spark.get("emotion_core", {})
        reader = spark.get("reader", {})

        ch_summaries = "\n".join(
            f"第{c.get('chapter')}章 {c.get('title', '')}: {c.get('summary', '')}"
            for c in outline.get("chapters", [])
        )
        act_goals = "\n".join(
            f"第{a.get('act')}幕 {a.get('name', '')}: {a.get('emotion_goal', '')}"
            for a in outline.get("acts", [])
        )

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"情感核心：{emo.get('one_sentence', '')}\n"
            f"核心冲突：{emo.get('conflict', '')}\n"
            f"认知转变：{emo.get('cognitive_shift', '')}\n"
            f"读者群：{reader.get('group', '')}\n"
            f"读者W：{reader.get('W', [])}\n\n"
            f"梗概：{synopsis.get('synopsis', '')}\n\n"
            f"五幕目标：\n{act_goals}\n\n"
            f"章节概要：\n{ch_summaries}"
        )
        prompt = (
            f"{ctx}\n\n请设计角色系统：主角、共鸣型、异频型、催化剂、镜像。"
            f"然后调用 submit_character 工具提交。"
        )
        call_agent("人物设计", agent, prompt)
        return get_stage_result("character")


    def _run_plot(self, **kw):
        """Stage 5: 情节设计。为每章编排详细事件序列。

        数据流：spark + outline + character -> agent -> submit_plot() -> get_stage_result()
        """
        agent = self._get_agent("plot")
        spark = self.project.get("spark", {})
        outline = self.project.get("outline", {})
        character = self.project.get("character", {})
        emo = spark.get("emotion_core", {})

        char_brief = "\n".join(
            f"{c.get('name', '')}({c.get('role', '')}, {c.get('age', '')}岁): "
            f"W={c.get('W_0', [])}, 矛盾={c.get('core_contradiction', '')}, "
            f"脆弱点={c.get('vulnerability', '')}"
            for c in character.get("characters", [])
        )
        ch_brief = "\n".join(
            f"第{c.get('chapter')}章[{c.get('act', '')}幕] {c.get('title', '')}: "
            + " | ".join(c.get('key_events', []))
            for c in outline.get("chapters", [])
        )
        act_brief = "\n".join(
            f"第{a.get('act')}幕 {a.get('name', '')}(章{a.get('chapters', [])}): "
            f"IS范围={a.get('is_range', '')}, 目标={a.get('emotion_goal', '')}"
            for a in outline.get("acts", [])
        )

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"情感核心：{emo.get('one_sentence', '')}\n"
            f"核心冲突：{emo.get('conflict', '')}\n\n"
            f"=== 五幕结构 ===\n{act_brief}\n\n"
            f"=== 角色系统 ===\n{char_brief}\n\n"
            f"=== 章节事件 ===\n{ch_brief}"
        )
        prompt = f"{ctx}\n\n请为每章设计详细的情节事件序列，然后调用 submit_plot 工具提交。"
        call_agent("情节设计", agent, prompt)
        return get_stage_result("plot")


    def _run_scene(self, **kw):
        """Stage 6: 场景设计。为关键事件设计感官场景。

        数据流：spark + plot + character -> agent -> submit_scene() -> get_stage_result()
        """
        agent = self._get_agent("scene")
        spark = self.project.get("spark", {})
        plot = self.project.get("plot", {})
        character = self.project.get("character", {})

        char_names = ", ".join(c.get("name", "") for c in character.get("characters", []))
        events_brief = "\n".join(
            f"{e.get('id', '')} (第{e.get('chapter', '')}章, IS={e.get('IS', '?')}, "
            f"{e.get('direction', '')}): {e.get('description', '')}"
            for e in plot.get("events", [])
        )

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"角色：{char_names}\n\n"
            f"=== 情节事件 ===\n{events_brief}"
        )
        prompt = (
            f"{ctx}\n\n请为每个关键事件设计场景(IS>=0.5必须有，其他可选)。"
            f"然后调用 submit_scene 工具提交。"
        )
        call_agent("场景设计", agent, prompt)
        return get_stage_result("scene")


    def _run_chapter_outline(self, chapter_num=None, **kw):
        """Stage 7: 章节细纲(单章)。为指定章节设计场景级叙事节拍。

        数据流：spark + outline + character + plot + scene -> agent -> submit_chapter_outline()
        如果未指定 chapter_num 则返回 None。
        """
        if chapter_num is None:
            return None

        agent = self._get_agent("chapter_outline")
        spark = self.project.get("spark", {})
        outline = self.project.get("outline", {})
        character = self.project.get("character", {})
        plot = self.project.get("plot", {})
        scene = self.project.get("scene", {})
        emo = spark.get("emotion_core", {})

        # 在大纲中找到当前章的信息，找不到则报错返回
        ch_info = None
        for c in outline.get("chapters", []):
            if c.get("chapter") == chapter_num:
                ch_info = c
                break
        if not ch_info:
            log(f"  [错误] 未找到第{chapter_num}章的大纲")
            return None

        # 收集本章涉及的角色信息
        char_map = {c.get("name", f"角色{i}"): c for i, c in enumerate(character.get("characters", []))}
        involved = set()
        ch_events = []
        for e in plot.get("events", []):
            if e.get("chapter") == chapter_num:
                ch_events.append(e)
                for n in e.get("involved", []):
                    involved.add(n)

        char_ctx = "\n".join(
            f"{n}: {char_map[n].get('backstory', '')[:80]}, "
            f"W={char_map[n].get('W_0', [])}, "
            f"矛盾={char_map[n].get('core_contradiction', '')}, "
            f"防御={char_map[n].get('defense_mechanism', '')}"
            for n in involved if n in char_map
        )

        events_ctx = "\n".join(
            f"{e.get('id', '')} (IS={e.get('IS', '?')}, {e.get('change_type', '')}, "
            f"{e.get('direction', '')}): {e.get('description', '')}\n"
            f"  涉及: {e.get('involved', [])}\n"
            f"  影响: {json.dumps(e.get('character_impacts', {}), ensure_ascii=False)}"
            for e in ch_events
        )

        ch_scenes = [s for s in scene.get("scenes", []) if s.get("chapter") == chapter_num]
        scenes_ctx = "\n".join(
            f"{s.get('id', '')}: {s.get('name', '')} - {s.get('atmosphere', '')}\n"
            f"  感官: 视={s.get('sensory', {}).get('visual', '')}, "
            f"听={s.get('sensory', {}).get('auditory', '')}\n"
            f"  核心意象: {s.get('key_image', '')}, 情感色彩: {s.get('emotion_color', '')}"
            for s in ch_scenes
        )

        # 拼接上一章结尾用于衔接
        prev_co = self.project.get_chapter_outline(chapter_num - 1) if chapter_num > 1 else None
        prev_ending = ""
        if prev_co:
            prev_ending = f"\n上一章结尾设计: {prev_co.get('closing', '')}"
            prev_hook = prev_co.get("closing_hook", {})
            if prev_hook:
                prev_ending += f"\n上一章章末钩子: {prev_hook.get('description', '')}"

        # 全局钩子
        synopsis = self.project.get("synopsis", {})
        global_hooks = synopsis.get("global_hooks", [])
        hooks_ctx = ""
        if global_hooks:
            hooks_ctx = "\n=== 全局钩子 ===\n" + "\n".join(
                f"- {h.get('name', '')}: {h.get('description', '')} (张力={h.get('tension', '?')})"
                for h in global_hooks
            )

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"情感核心：{emo.get('one_sentence', '')}\n\n"
            f"=== 第{chapter_num}章大纲 ===\n"
            f"标题: {ch_info.get('title', '')}\n"
            f"概要: {ch_info.get('summary', '')}\n"
            f"情感目标: {ch_info.get('emotion_goal', '')}\n"
            f"视角: {ch_info.get('pov', '')}{prev_ending}\n\n"
            f"=== 涉及角色 ===\n{char_ctx}\n\n"
            f"=== 情节事件 ===\n{events_ctx}\n\n"
            f"=== 场景设计 ===\n{scenes_ctx or '(无专门场景设计)'}\n"
            f"{hooks_ctx}"
        )
        prompt = (
            f"{ctx}\n\n请为第{chapter_num}章设计详细的叙事节拍细纲，"
            f"必须包含 closing_hook（章末钩子）和 active_hooks（本章激活的全局钩子）。"
            f"然后调用 submit_chapter_outline 工具提交。"
        )
        call_agent(f"第{chapter_num}章细纲", agent, prompt)
        return get_stage_result("chapter_outline")


    def _run_writing(self, chapter_num=None, **kw):
        """Stage 8: 逐章写作(单章)。写手逐节拍写作，情感状态实时追踪。

        写手 agent 拥有自己的情感向量 W_writer，随写作内容实时变化。
        每个节拍写完后调用 submit_beat 提交正文和情感状态，
        pipeline 通过 get_chapter_prose() 获取拼接的完整正文和情感轨迹。

        数据流：spark + character + 章节细纲 -> agent(逐节拍) -> submit_beat() -> get_chapter_prose()
        """
        if chapter_num is None:
            return None

        # 写手 agent 不缓存，每章创建新的以保证情感状态干净
        agent = create_writer_agent()
        _writing_accumulator.clear()

        spark = self.project.get("spark", {})
        character = self.project.get("character", {})
        emo = spark.get("emotion_core", {})
        co = self.project.get_chapter_outline(chapter_num)
        if not co:
            log(f"  [错误] 未找到第{chapter_num}章的细纲")
            return None

        beats = co.get("beats", [])
        if not beats:
            log(f"  [错误] 第{chapter_num}章细纲无节拍")
            return None

        # 拼接前一章结尾用于衔接
        prev_ending = ""
        prev_ch = self.project.get_chapter(chapter_num - 1)
        if prev_ch:
            prev_ending = f"\n\n前文结尾(用于衔接):\n...{prev_ch[-400:]}"

        char_brief = "\n".join(
            f"{c.get('name', '')}: W={c.get('W_0', [])}, "
            f"矛盾={c.get('core_contradiction', '')}, "
            f"防御={c.get('defense_mechanism', '')}, "
            f"特征={c.get('key_traits', [])}"
            for c in character.get("characters", [])
        )

        # 构建节拍清单，让写手知道要写哪些
        beats_info = "\n".join(
            f"节拍{i+1} [{b.get('pacing', '?')}, 强度{b.get('intensity', '?')}]: "
            f"{b.get('type', '')} - {b.get('description', '')}\n"
            f"  情感: {b.get('emotion', '')} | 角色: {b.get('characters', [])}"
            for i, b in enumerate(beats)
        )

        # 章末钩子
        hook = co.get("closing_hook", {})
        hook_ctx = ""
        if hook:
            hook_ctx = (
                f"\n=== 章末钩子（最后一个节拍必须写出） ===\n"
                f"类型: {hook.get('type', '')}\n"
                f"描述: {hook.get('description', '')}\n"
                f"诱饵: {hook.get('bait', '')}"
            )

        # 全局钩子
        synopsis = self.project.get("synopsis", {})
        global_hooks = synopsis.get("global_hooks", [])
        active_hooks = co.get("active_hooks", [])
        hooks_ctx = ""
        if global_hooks:
            all_hooks = "\n".join(
                f"- {h.get('name', '')}: {h.get('description', '')}"
                for h in global_hooks
            )
            active = ", ".join(active_hooks) if active_hooks else "(无特别指定)"
            hooks_ctx = (
                f"\n=== 全局钩子 ===\n{all_hooks}\n"
                f"本章激活: {active}"
            )

        ctx = (
            f"标题：{spark.get('title', '')}\n"
            f"情感核心：{emo.get('one_sentence', '')}\n\n"
            f"=== 角色情感速查 ===\n{char_brief}\n\n"
            f"=== 第{chapter_num}章细纲 ===\n"
            f"标题: {co.get('title', '')}\n"
            f"开头: {co.get('opening', '')}\n"
            f"结尾: {co.get('closing', '')}\n"
            f"备注: {co.get('notes', '')}\n\n"
            f"=== 叙事节拍(共{len(beats)}个，请逐个写作并提交) ===\n{beats_info}"
            f"{hook_ctx}"
            f"{hooks_ctx}"
            f"{prev_ending}"
        )
        prompt = (
            f"{ctx}\n\n"
            f"请按节拍顺序逐个写作。每写完一个节拍(300-500字)立即调用 submit_beat 提交正文和你的情感状态。"
            f"共{len(beats)}个节拍。先设定你的初始W_writer，然后开始写第一个节拍。"
        )
        call_agent(f"第{chapter_num}章", agent, prompt)

        prose, final_W, emotion_trace = get_chapter_prose()

        # 打印情感轨迹摘要
        if emotion_trace:
            emotions_str = " → ".join(
                f"{t.get('emotion', '?')}" for t in emotion_trace
            )
            log(f"  [情感轨迹] {emotions_str}")

        # 不足2000字时续写
        if prose and len(prose) < 2000:
            gap = 2000 - len(prose)
            log(f"  [续写] 第{chapter_num}章仅{len(prose)}字，需补{gap}字...")
            expand_agent = create_writer_agent()
            _writing_accumulator.clear()
            expand_prompt = (
                f"你正在写小说《{spark.get('title', '')}》第{chapter_num}章。"
                f"前面的内容已经写了{len(prose)}字，还需要继续写至少{gap}字。\n\n"
                f"前面内容的结尾：\n...{prose[-600:]}\n\n"
                f"请续写这一章剩下的部分。"
                f"保持风格一致，继续推进故事，不要重复前面的内容。"
                f"按节奏分段提交，每段300-500字调用一次 submit_beat。"
                f"最后一段要写出章末钩子效果。"
            )
            call_agent(f"第{chapter_num}章续写", expand_agent, expand_prompt)
            expanded, _, _ = get_chapter_prose()
            if expanded:
                prose = prose + "\n\n" + expanded

        return prose


    def run_review(self, chapter_num, content):
        """审核指定章节的正文质量，返回审核结果字典。

        数据流：spark + 章节细纲 + 章节正文 -> agent -> submit_review() -> get_stage_result()

        调用示例：
            result = pipeline.run_review(1, "第一章正文内容...")
            print(result["score"])
        """
        agent = self._get_agent("review")
        spark = self.project.get("spark", {})
        co = self.project.get_chapter_outline(chapter_num)
        emo = spark.get("emotion_core", {})

        ctx = (
            f"情感核心：{emo.get('one_sentence', '')}\n"
            f"该章情感目标：{co.get('notes', '') if co else ''}\n"
            f"该章开头设计：{co.get('opening', '') if co else ''}\n"
            f"该章结尾设计：{co.get('closing', '') if co else ''}\n\n"
            f"=== 章节正文 ===\n{content[:6000]}"
        )
        prompt = f"{ctx}\n\n请审核这章正文的质量，然后调用 submit_review 工具提交审核结果。"
        call_agent("审核", agent, prompt)
        return get_stage_result("review")
