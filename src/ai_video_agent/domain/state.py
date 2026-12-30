# TypedDict：键名和类型都声明死的 dict，用于工作流节点之间传状态（运行时仍是普通 dict，不做校验）。
from typing import Literal, TypedDict

# 工作流的阶段枚举，推进顺序：RECEIVED -> WAITING_FOR_DESIGN -> DESIGN_READY -> SPEC_READY -> BUILDING -> VALIDATING -> RENDERING -> COMPLETED
Stage = Literal[
    "RECEIVED",            # 请求已转成状态，还没开始干活
    "WAITING_FOR_DESIGN",  # 脚本到手，等设计产出
    "DESIGN_READY",        # 设计方案已出，可以拆规格
    "SPEC_READY",          # 视频规格文件已写好，文字变成可执行清单
    "BUILDING",            # 按规格生产分镜画面/配音/字幕并拼成工程
    "PROJECT_READY",       # 工程文件已写好，可以渲染
    "VALIDATING",          # 拼接完成，渲染前先查音画对齐、缺素材等
    "RENDERING",           # 正式转码出片，最耗时
    "COMPLETED",           # 成片产出，output_path 有值
    "FAILED",              # 任意阶段都可能跳进来的终态，errors 非空
]


class VideoState(TypedDict):
    """在视频工作流节点之间传递的最小状态。"""
    run_id: str | None                            
    thread_id: str                          # 任务身份，给断点续跑和定位工作目录用
    script: str                             # 口播稿正文，分镜/字幕/配音的唯一文字源头
    script_path: str | None                 # 口播稿落盘路径，保存后才有值
    project_state_path: str | None          # 状态快照路径，保存后才有值
    design_source: Literal["pending","default", "custom"]  # 设计来源，pending 表示待设计，default 走模板、custom 走自定义
    custom_design_markdown: str | None      # 恢复中断时提交的自定义设计覆盖内容，选默认设计时为 None
    design_path: str | None                 # 合并后的设计规范文件路径（design.md），DESIGN_READY 之后才有值
    video_spec_path: str | None             # 视频规格文件路径，SPEC_READY 之后才有值
    project_path: str | None                # 本次任务的工作目录，放中间产物
    output_path: str | None                 # 最终成片路径，只有 COMPLETED 非空
    stage: Stage                            # 当前阶段，节点靠它路由：入口断言、出口推进
    errors: list[str]                       # 失败原因累加收集箱，空表示目前没出错
    scene_count: int                        # 视频场景数，
