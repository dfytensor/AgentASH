"""
小说写作系统 — 命令行交互入口

用户在这里输入命令触发创作流程，命令被解析后调用对应的 pipeline 或 project 方法。
这是整个系统"触发事件"的入口，所有用户交互都在这里处理，
不包含任何业务逻辑，只负责：接收命令、解析路由、调用指令、显示反馈。

架构链路（触发事件 -> 指令执行 -> 数据修改 -> 效果反馈）：
  用户输入命令              触发事件
  -> main.py 解析命令       路由到对应处理函数
  -> pipeline.run_stage()   指令执行（agent 思考 + tool calling 提交）
  -> 数据保存到磁盘          数据修改
  -> 显示结果给用户          效果反馈

命令列表：
  /new <灵感>        从灵感开始新项目，自动执行完整流水线
  /resume <项目名>   恢复已有项目，查看进度
  /go                继续执行当前项目的下一个未完成阶段
  /list              列出所有已有项目
  /stage <阶段>      重新执行指定阶段 (spark/synopsis/outline/character/plot/scene)
  /write [章节号]    写作指定章节(默认下一章)
  /review <章节号>   审核指定章节
  /assemble          合成完整版
  /status            查看当前项目状态
  /help              显示帮助
  /quit              退出

调用方式：
  python main.py
"""

import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config import NOVELS_DIR, STAGES, STAGE_KEYS, STAGE_NAMES
from store import Project, list_projects
from pipeline import Pipeline


BANNER = """
+=============================================+
|   小说写作系统 v2.0 — 渐进式创作引擎         |
|                                             |
|   灵感->梗概->大纲->人物->情节->场景->细纲->写作  |
+=============================================+
"""


HELP = """
命令:
  /new <灵感>        从灵感开始新项目
  /resume <项目名>   恢复已有项目
  /list              列出所有项目
  /stage <阶段>      重新执行指定阶段 (spark/synopsis/outline/character/plot/scene)
  /write [章节号]    写作指定章节(默认下一章)
  /review <章节号>   审核指定章节
  /assemble          合成完整版
  /status            查看当前项目状态
  /quit              退出
"""


def log(msg):
    """打印消息并立即刷新缓冲区，确保日志实时显示。"""
    print(msg, flush=True)


def display_artifact(stage, data):
    """按阶段类型格式化显示产物数据，让用户快速了解当前阶段的产出。

    每个阶段的显示格式不同，根据数据结构提取关键字段展示。
    如果数据为空则显示提示。
    """
    if not data:
        log("  (无数据)")
        return

    if stage == "spark":
        emo = data.get("emotion_core", {})
        reader = data.get("reader", {})
        log(f"  标题: <<{data.get('title', '')}>>")
        log(f"  概念: {data.get('concept', '')}")
        log(f"  类型: {data.get('genre', '')} | 基调: {data.get('tone', '')}")
        log(f"  主题: {data.get('themes', [])}")
        log(f"  情感核心: {emo.get('one_sentence', '')}")
        log(f"  核心冲突: {emo.get('conflict', '')}")
        log(f"  认知转变: {emo.get('cognitive_shift', '')}")
        log(f"  读者群: {reader.get('group', '')}")
        log(f"  读者W: {reader.get('W', [])}")

    elif stage == "synopsis":
        log(f"  梗概: {data.get('synopsis', '')[:200]}...")
        log(f"  转折点: {data.get('turning_points', [])}")
        log(f"  情感弧线: {data.get('emotional_arc', '')}")
        log(f"  预估章节: {data.get('estimated_chapters', '?')}")

    elif stage == "outline":
        total = data.get("total_chapters", "?")
        log(f"  总章节: {total}")
        for a in data.get("acts", []):
            log(f"  第{a.get('act')}幕 {a.get('name', '')}: 章{a.get('chapters', [])} | {a.get('emotion_goal', '')}")
        log(f"  ---")
        for c in data.get("chapters", []):
            log(f"  第{c.get('chapter')}章 {c.get('title', '')}: {c.get('summary', '')[:60]}...")

    elif stage == "character":
        for c in data.get("characters", []):
            log(f"  {c.get('name', '')}({c.get('role', '')}, {c.get('age', '')}岁): "
                f"W={c.get('W_0', [])}, 矛盾={c.get('core_contradiction', '')}")
        rm = data.get("reader_match", {})
        log(f"  读者匹配度RMS={rm.get('protagonist_rms', '?')}, 群覆盖率={rm.get('group_coverage', '?')}")

    elif stage == "plot":
        events = data.get("events", [])
        log(f"  共{len(events)}个事件")
        for e in events[:10]:
            log(f"  {e.get('id', '')} 第{e.get('chapter', '')}章 IS={e.get('IS', '?')} "
                f"{e.get('change_type', '')} {e.get('direction', '')}: {e.get('description', '')[:40]}...")
        if len(events) > 10:
            log(f"  ... (还有{len(events) - 10}个事件)")

    elif stage == "scene":
        scenes = data.get("scenes", [])
        log(f"  共{len(scenes)}个场景")
        for s in scenes[:8]:
            log(f"  {s.get('id', '')} {s.get('name', '')}: {s.get('key_image', '')}")
        if len(scenes) > 8:
            log(f"  ... (还有{len(scenes) - 8}个场景)")

    elif stage == "chapter_outline":
        for co in data.get("chapter_outlines", []):
            beats = co.get("beats", [])
            log(f"  第{co.get('chapter', '')}章 {co.get('title', '')}: "
                f"{len(beats)}个节拍, 目标{co.get('word_target', '?')}字")

    elif stage == "writing":
        log(f"  (正文已写入文件)")


def ask_confirm(prompt="> 接受(a) / 重试(r) / 放弃(q)"):
    """询问用户是否接受当前阶段的结果，返回 'a'/'r'/'q'。

    a = accept 接受并保存
    r = retry 重试本阶段
    q = quit 放弃本阶段
    直接回车默认接受。
    """
    try:
        inp = input(f"{prompt}: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return "q"
    if inp in ("a", "accept", "y", "yes", ""):
        return "a"
    elif inp in ("r", "retry", "redo"):
        return "r"
    elif inp in ("q", "quit", "cancel", "n", "no"):
        return "q"
    return "a"


def run_single_stage(pipeline, project, stage, **kwargs):
    """运行单个阶段并处理用户交互（接受/重试/放弃）。

    对于写作阶段：直接保存正文到文件，不需要用户确认。
    对于其他阶段：显示结果后让用户选择接受、重试或放弃。

    返回 True 表示阶段成功完成，False 表示被放弃。
    """
    stage_name = STAGE_NAMES.get(stage, stage)
    idx = STAGE_KEYS.index(stage) + 1
    total = len(STAGE_KEYS)
    log(f"\n{'=' * 50}")
    log(f"  Stage {idx}/{total}: {stage_name}")
    log(f"{'=' * 50}")

    while True:
        result = pipeline.run_stage(stage, **kwargs)

        # 写作阶段直接保存，不需要确认
        if stage == "writing":
            if result:
                ch_num = kwargs.get("chapter_num", 1)
                path = project.save_chapter(ch_num, result)
                log(f"  已保存: {path}")
                display_artifact(stage, result)
            return result is not None

        # 其他阶段需要用户确认
        if result and (isinstance(result, dict) and len(result) > 0):
            log(f"\n{'-' * 40}")
            display_artifact(stage, result)
            log(f"{'-' * 40}")
            choice = ask_confirm()
            if choice == "a":
                project.save(stage, result)
                log(f"  + {stage_name} 已保存")
                return True
            elif choice == "r":
                log(f"  -> 重试 {stage_name}...")
                continue
            else:
                log(f"  x 跳过 {stage_name}")
                return False
        else:
            # agent 未提交数据或结果为空，自动重试
            log(f"  [警告] {stage_name} 返回数据为空，重试中...")
            continue


def run_pipeline(pipeline, project, start_from=None):
    """运行完整流水线，从指定阶段开始依次执行。

    跳过已完成的阶段（除非是 start_from 指定的阶段）。
    chapter_outline 和 writing 阶段在前面阶段全部完成后单独逐章处理。

    返回 True 表示流水线全部完成，False 表示中途放弃。
    """
    stages_to_run = STAGE_KEYS
    if start_from:
        idx = STAGE_KEYS.index(start_from)
        stages_to_run = STAGE_KEYS[idx:]

    # 执行阶段 1-6（跳过 chapter_outline 和 writing，后面单独处理）
    for stage in stages_to_run:
        if stage in ("chapter_outline", "writing"):
            continue
        if project.has(stage) and stage != start_from:
            log(f"  + {STAGE_NAMES[stage]} 已完成，跳过")
            continue
        ok = run_single_stage(pipeline, project, stage)
        if not ok:
            return False

    # 获取总章节数，从大纲数据中读取
    outline = project.get("outline", {})
    total_chapters = outline.get("total_chapters", 0)
    if not total_chapters:
        log("  [错误] 大纲中无章节数")
        return False

    # Stage 7: 逐章生成细纲，跳过已有细纲的章节
    log(f"\n{'=' * 50}")
    log(f"  Stage 7/8: 章节细纲 (共{total_chapters}章)")
    log(f"{'=' * 50}")

    existing = project.get("chapter_outline", {}).get("chapter_outlines", [])
    done = {co.get("chapter") for co in existing}

    for ch in range(1, total_chapters + 1):
        if ch in done:
            log(f"  + 第{ch}章细纲已完成，跳过")
            continue
        log(f"\n  -- 第{ch}/{total_chapters}章细纲 --")
        result = pipeline.run_stage("chapter_outline", chapter_num=ch)
        if result:
            project.save_chapter_outline(ch, result)
            log(f"  + 第{ch}章细纲已保存")
        else:
            log(f"  [警告] 第{ch}章细纲生成失败")

    # Stage 8: 逐章写作，跳过已有正文的章节
    log(f"\n{'=' * 50}")
    log(f"  Stage 8/8: 逐章写作 (共{total_chapters}章)")
    log(f"{'=' * 50}")

    for ch in range(1, total_chapters + 1):
        existing_text = project.get_chapter(ch)
        if existing_text:
            log(f"  + 第{ch}章已写，跳过 ({len(existing_text)}字)")
            continue
        log(f"\n  -- 写作第{ch}/{total_chapters}章 --")
        result = pipeline.run_stage("writing", chapter_num=ch)
        if result:
            path = project.save_chapter(ch, result)
            log(f"  + 第{ch}章已保存: {path} ({len(result)}字)")

    # 合成完整版
    log(f"\n{'=' * 50}")
    book_path = project.assemble_book()
    if book_path:
        log(f"  完整版已生成: {book_path}")
    log(f"{'=' * 50}")

    return True


def main():
    """命令行交互主循环，解析用户输入并路由到对应的处理逻辑。"""
    print(BANNER)

    project = None
    pipeline = None

    while True:
        try:
            inp = input("\n你> ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not inp:
            continue

        if inp == "/quit":
            break

        elif inp == "/help":
            print(HELP)

        elif inp == "/list":
            projects = list_projects()
            if projects:
                log("已有项目:")
                for p in projects:
                    log(f"  - {p}")
            else:
                log("  (无项目)")

        elif inp.startswith("/new "):
            intent = inp[5:].strip()
            if not intent:
                log("  用法: /new <灵感描述>")
                continue
            title_guess = intent[:10]
            project = Project(title_guess)
            pipeline = Pipeline(project)
            log(f"  新项目: {project.name}")
            run_pipeline(pipeline, project, start_from="spark")

        elif inp.startswith("/resume "):
            name = inp[8:].strip()
            if not name:
                log("  用法: /resume <项目名>")
                continue
            project = Project(name)
            pipeline = Pipeline(project)
            completed = project.completed_stages()
            next_stage = project.next_stage()
            log(f"  项目: {project.name}")
            log(f"  已完成: {', '.join(STAGE_NAMES.get(s, s) for s in completed)}")
            if next_stage:
                log(f"  下一阶段: {STAGE_NAMES.get(next_stage, next_stage)}")
                log("  输入 /go 继续，或 /status 查看详情")
            else:
                log("  所有阶段已完成!")

        elif inp == "/go":
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            next_stage = project.next_stage()
            if next_stage:
                run_pipeline(pipeline, project, start_from=next_stage)
            else:
                log("  所有阶段已完成!")

        elif inp == "/status":
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            log(f"  项目: {project.name}")
            completed = project.completed_stages()
            for key, name in STAGES:
                status = "+" if key in completed else "o"
                if key == "chapter_outline":
                    co_data = project.get("chapter_outline", {})
                    count = len(co_data.get("chapter_outlines", []))
                    total = project.get("outline", {}).get("total_chapters", "?")
                    log(f"  {status} {name}: {count}/{total}")
                elif key == "writing":
                    written = project.get_written_chapter_count()
                    total = project.get("outline", {}).get("total_chapters", "?")
                    log(f"  {status} {name}: {written}/{total}")
                else:
                    log(f"  {status} {name}")

        elif inp.startswith("/stage "):
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            stage = inp[7:].strip()
            if stage in STAGE_KEYS:
                run_single_stage(pipeline, project, stage)
            else:
                log(f"  未知阶段: {stage}")
                log(f"  可用: {', '.join(STAGE_KEYS[:6])}")

        elif inp.startswith("/write"):
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            parts = inp.split()
            ch_num = int(parts[1]) if len(parts) > 1 else None
            if ch_num is None:
                written = project.get_written_chapter_count()
                ch_num = written + 1
            run_single_stage(pipeline, project, "writing", chapter_num=ch_num)

        elif inp.startswith("/review "):
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            ch_num = int(inp.split()[1])
            content = project.get_chapter(ch_num)
            if content:
                result = pipeline.run_review(ch_num, content)
                if result:
                    log(f"  评分: {result.get('score', '?')}/10")
                    log(f"  通过: {'是' if result.get('passed') else '否'}")
                    for s in result.get("strengths", []):
                        log(f"  + {s}")
                    for issue in result.get("issues", []):
                        log(f"  x [{issue.get('dimension', '')}] {issue.get('description', '')}")
                        log(f"    建议: {issue.get('suggestion', '')}")
            else:
                log(f"  第{ch_num}章未写")

        elif inp == "/assemble":
            if not project:
                log("  请先 /new 或 /resume 一个项目")
                continue
            path = project.assemble_book()
            if path:
                log(f"  完整版: {path}")
            else:
                log("  没有已写的章节")

        else:
            # 直接输入文本当作新项目的灵感
            if not project:
                project = Project(inp[:10])
                pipeline = Pipeline(project)
                log(f"  新项目: {project.name}")
            run_pipeline(pipeline, project, start_from="spark")


if __name__ == "__main__":
    main()
