"""
工具函数 — 跨模块复用的通用小功能

这里只放真正通用、和具体业务无关的辅助函数。多个模块都会用到、
且拿到别的项目也能继续用的小功能才允许放进来。
业务相关的逻辑放在各自的模块里。

原来的 extract_json() 正则解析函数已移除，系统改用 agno 原生 tool calling，
agent 直接调用工具函数提交结构化数据，不再需要手动解析 JSON 文本。

关键方法：
  sanitize_filename(name)  清理文件名中的非法字符，防止保存文件时系统报错

调用示例：
  from utils import sanitize_filename
  safe_name = sanitize_filename('我的<>小说')  # 返回 '我的__小说'
"""

import re


def sanitize_filename(name):
    """清理文件名中的非法字符，只保留安全字符。

    Windows 文件名不允许 \\ / : * ? " < > | 这些字符，
    全部替换为下划线，同时截断到 50 字符防止路径过长。

    调用示例：
        sanitize_filename('废墟上的<微光>')   # 返回 '废墟上的_微光_'
        sanitize_filename('a/b:c')            # 返回 'a_b_c'
    """
    return re.sub(r'[\\/:*?"<>|]', '_', name)[:50]
