"""
项目数据持久化 — 小说创作项目的加载、保存、读取

每个小说项目在 novels/ 目录下有一个子文件夹，里面存放各阶段的 JSON 产物和章节正文。
这个模块负责所有文件读写操作，其他模块通过 Project 类来存取数据，不直接操作文件。

设计思想：
  数据修改集中在这里，任何人看到 Project 的方法就知道数据存在哪、怎么读、怎么写。
  内存缓存 artifacts 字典避免反复读磁盘，save() 时同时更新缓存和写入文件。

关键数据：
  Project.artifacts   内存中的阶段产物缓存 {阶段名: 数据字典}，启动时从磁盘加载
  Project.dir         项目在磁盘上的目录路径

关键方法：
  project.save(stage, data)              保存某个阶段的产物到 JSON 文件
  project.get(stage)                     读取某个阶段的产物（优先从缓存读）
  project.has(stage)                     检查某阶段是否已完成
  project.save_chapter(num, content)     保存章节正文到 TXT 文件
  project.get_chapter(num)               读取章节正文
  project.save_chapter_outline(num, data) 保存单章细纲（追加到 chapter_outline.json）
  project.get_chapter_outline(num)       读取单章细纲
  project.assemble_book()                把所有章节合成一个完整版 TXT
  list_projects()                        列出所有已有项目

调用示例：
  p = Project("废墟上的微光")             # 加载或创建项目
  p.save("spark", {"title": "废墟微光"})  # 保存灵感阶段数据
  data = p.get("spark")                  # 读取灵感阶段数据
  p.save_chapter(1, "第一章正文...")      # 保存章节正文
  print(list_projects())                  # 列出所有项目
"""

import json
import os
from config import NOVELS_DIR, STAGE_KEYS
from utils import sanitize_filename


class Project:
    def __init__(self, name):
        self.name = sanitize_filename(name)
        self.dir = os.path.join(NOVELS_DIR, self.name)
        os.makedirs(os.path.join(self.dir, "chapters"), exist_ok=True)
        self.artifacts = {}
        self._load()


    def _load(self):
        """启动时从磁盘加载所有已完成的阶段产物到内存缓存。"""
        for key in STAGE_KEYS:
            p = self._path(key)
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    self.artifacts[key] = json.load(f)


    def _path(self, stage):
        """返回某个阶段 JSON 文件的完整路径。"""
        return os.path.join(self.dir, f"{stage}.json")


    def save(self, stage, data):
        """保存某个阶段的产物，同时更新内存缓存和写入磁盘文件。

        调用示例：
            project.save("spark", {"title": "废墟微光", "concept": "..."})
        """
        self.artifacts[stage] = data
        with open(self._path(stage), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


    def get(self, stage, default=None):
        """读取某个阶段的产物，优先从内存缓存读取，不存在则返回 default。"""
        return self.artifacts.get(stage, default)


    def has(self, stage):
        """检查某阶段是否已完成（内存缓存中是否存在）。"""
        return stage in self.artifacts


    def completed_stages(self):
        """返回所有已完成阶段的键名列表，按 STAGE_KEYS 顺序排列。"""
        return [k for k in STAGE_KEYS if k in self.artifacts]


    def next_stage(self):
        """返回下一个未完成的阶段键名，全部完成则返回 None。"""
        for k in STAGE_KEYS:
            if k not in self.artifacts:
                return k
        return None


    def save_chapter(self, chapter_num, content):
        """保存章节正文到 TXT 文件，返回文件路径。

        调用示例：
            path = project.save_chapter(1, "第一章正文内容...")
        """
        path = os.path.join(self.dir, "chapters", f"chapter_{chapter_num:03d}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path


    def get_chapter(self, chapter_num):
        """读取章节正文，不存在则返回 None。"""
        path = os.path.join(self.dir, "chapters", f"chapter_{chapter_num:03d}.txt")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        return None


    def get_written_chapter_count(self):
        """统计已写入的章节数量，通过扫描 chapters 目录下的 .txt 文件。"""
        cp = os.path.join(self.dir, "chapters")
        if not os.path.exists(cp):
            return 0
        return len([f for f in os.listdir(cp) if f.endswith(".txt")])


    def save_chapter_outline(self, chapter_num, data):
        """保存单章细纲，追加到 chapter_outline.json 的 chapter_outlines 数组中。

        如果该章已有细纲则覆盖替换，按章节号排序保存。
        """
        outlines = self.get("chapter_outline") or {"chapter_outlines": []}
        if "chapter_outlines" not in outlines:
            outlines = {"chapter_outlines": []}
        co_list = outlines["chapter_outlines"]
        entry = data.get("chapter_outline", data)
        if isinstance(entry, dict):
            entry["chapter"] = chapter_num
        found = False
        for i, co in enumerate(co_list):
            if co.get("chapter") == chapter_num:
                co_list[i] = entry
                found = True
                break
        if not found:
            co_list.append(entry)
        co_list.sort(key=lambda x: x.get("chapter", 0))
        self.save("chapter_outline", outlines)


    def get_chapter_outline(self, chapter_num):
        """读取指定章节的细纲，不存在则返回 None。"""
        outlines = self.get("chapter_outline") or {"chapter_outlines": []}
        for co in outlines.get("chapter_outlines", []):
            if co.get("chapter") == chapter_num:
                return co
        return None


    def assemble_book(self):
        """把所有章节合成一个完整版 TXT 文件，返回文件路径。

        章节按文件名排序拼接，以 --- 分隔。没有章节时返回 None。
        """
        title = self.name
        cp = os.path.join(self.dir, "chapters")
        chapters = []
        if os.path.exists(cp):
            for f in sorted(os.listdir(cp)):
                if f.endswith(".txt"):
                    with open(os.path.join(cp, f), "r", encoding="utf-8") as fh:
                        chapters.append(fh.read())
        if not chapters:
            return None
        book = f"# {title}\n\n" + "\n\n---\n\n".join(chapters)
        path = os.path.join(self.dir, f"{title}_完整版.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(book)
        return path



def list_projects():
    """列出所有已有项目，返回项目名称的排序列表。"""
    if not os.path.exists(NOVELS_DIR):
        return []
    return sorted(
        d for d in os.listdir(NOVELS_DIR)
        if os.path.isdir(os.path.join(NOVELS_DIR, d)) and not d.startswith('.')
    )
