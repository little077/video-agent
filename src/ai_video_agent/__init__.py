# 对外只暴露一个 main：命令行入口 ai-video-agent 通过 ai_video_agent:main 找到它
# 注意是“从 .main 模块里取函数”，不能写成 from . import main（那样拿到的是模块对象）
from .main import main

# __all__ 必须顶格写在模块层，写进函数体里就变成局部变量了
__all__ = ["main"]
