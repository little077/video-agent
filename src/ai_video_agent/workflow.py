# TypedDict：键名和类型都声明死的 dict，用于工作流节点之间传状态（运行时仍是普通 dict，不做校验）。
from typing import Literal, TypedDict

# StateGraph：状态图的「构建器」。先用 add_node 登记节点、add_edge 连边，最后 compile() 才把这张
#   声明式的图编译成可执行对象——它管的是「流程形状」（有哪些步、怎么连），不是节点里的业务逻辑。
# START / END：框架内置的两个「哨兵节点」（值是固定字符串 "__start__" / "__end__"），不是普通函数节点。
#   add_edge(START, "x") 表示图一启动就进 x；add_edge("x", END) 表示 x 跑完就收工。
#   它们由框架提供，不用也不能再 add_node。
from langgraph.graph import END, START, StateGraph

from .schema import VideoRequest
from .storage import save_project_state, save_script

# 工作流的阶段枚举，推进顺序：RECEIVED -> WAITING_FOR_DESIGN -> DESIGN_READY -> SPEC_READY -> BUILDING -> VALIDATING -> RENDERING -> COMPLETED
Stage = Literal[
    "RECEIVED",            # 请求已转成状态，还没开始干活
    "WAITING_FOR_DESIGN",  # 脚本到手，等设计产出（大概率是挂起点）
    "DESIGN_READY",        # 设计方案已出，可以拆规格
    "SPEC_READY",          # 视频规格文件已写好，文字变成可执行清单
    "BUILDING",            # 按规格生产分镜画面/配音/字幕并拼成工程
    "VALIDATING",          # 拼接完成，渲染前先查音画对齐、缺素材等
    "RENDERING",           # 正式转码出片，最耗时
    "COMPLETED",           # 成片产出，output_path 有值
    "FAILED",              # 任意阶段都可能跳进来的终态，errors 非空
]


class VideoState(TypedDict):
    """在视频工作流节点之间传递的最小状态。"""

    thread_id: str                          # 任务身份，给断点续跑和定位工作目录用
    script: str                             # 口播稿正文，分镜/字幕/配音的唯一文字源头
    script_path: str | None                 # 口播稿落盘路径，保存后才有值
    project_state_path: str | None          # 状态快照路径，保存后才有值
    design_source: Literal["default", "custom"]  # 设计来源，default 走模板、custom 走自定义
    video_spec_path: str | None             # 视频规格文件路径，SPEC_READY 之后才有值
    project_path: str | None                # 本次任务的工作目录，放中间产物
    output_path: str | None                 # 最终成片路径，只有 COMPLETED 非空
    stage: Stage                            # 当前阶段，节点靠它路由：入口断言、出口推进
    errors: list[str]                       # 失败原因累加收集箱，空表示目前没出错


def create_initial_state(
    request: VideoRequest,
    *,
    thread_id: str = "lesson-demo",  # keyword-only 默认值，方便多个 demo 共用同一份线程名
) -> VideoState:
    """把已经校验过的 VideoRequest 转换成工作流初始状态。"""

    # 这里只做"输入模型 -> 状态"的字段搬运，不再重复校验（能进来就说明 schema 已经过了）
    return {
        "thread_id": thread_id,
        "script": request.script,
        "script_path": None,
        "project_state_path": None,
        "design_source": request.source,  # schema 里字段叫 source，状态里叫 design_source，名字在这一行对齐
        # 三个路径都还没有产物，一律 None，由对应节点跑完再回填
        "video_spec_path": None,
        "project_path": None,
        "output_path": None,
        "stage": "RECEIVED",  # 初始阶段：一切还没开始
        "errors": [],         # 起点没有任何错误
    }



def receive_request(state: VideoState) -> dict[str, object]:
    """假节点：表示工作流已经接收输入。"""

    # 上游已经失败就不要再覆盖 stage，空增量等于什么都不改
    if state["stage"] == "FAILED":
        return {}
    return {"stage": "RECEIVED"}


def prepare_design(state: VideoState) -> dict[str, object]:
    """假节点：暂时不读取文件，只表示设计已经准备好。"""

    if state["stage"] == "FAILED":
        return {}
    return {"stage": "DESIGN_READY"}


def complete_demo(state: VideoState) -> dict[str, object]:
    """假节点：暂时不生成视频，只演示工作流可以到达完成状态。"""

    if state["stage"] == "FAILED":
        return {}
    return {"stage": "COMPLETED"}


def build_demo_graph():
    """创建本节的线性状态图：口播稿落盘、三个假节点推进阶段、最后存状态快照。"""

    builder = StateGraph(VideoState)
    builder.add_node("receive_request", receive_request)
    builder.add_node("save_script", save_script)
    builder.add_node("prepare_design", prepare_design)
    builder.add_node("complete_demo", complete_demo)
    builder.add_node("save_project_state", save_project_state)

    builder.add_edge(START, "receive_request")
    builder.add_edge("receive_request", "save_script")
    builder.add_edge("save_script", "prepare_design")
    builder.add_edge("prepare_design", "complete_demo")
    builder.add_edge("complete_demo", "save_project_state")
    builder.add_edge("save_project_state", END)

    return builder.compile()