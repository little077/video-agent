# TypedDict：键名和类型都声明死的 dict，用于工作流节点之间传状态（运行时仍是普通 dict，不做校验）。
from pathlib import Path
from typing import Literal, TypedDict

# StateGraph：状态图的「构建器」。先用 add_node 登记节点、add_edge 连边，最后 compile() 才把这张
#   声明式的图编译成可执行对象——它管的是「流程形状」（有哪些步、怎么连），不是节点里的业务逻辑。
# START / END：框架内置的两个「哨兵节点」（值是固定字符串 "__start__" / "__end__"），不是普通函数节点。
#   add_edge(START, "x") 表示图一启动就进 x；add_edge("x", END) 表示 x 跑完就收工。
#   它们由框架提供，不用也不能再 add_node。
from langgraph.graph import END, START, StateGraph

from .schema import VideoRequest
from .storage import (
    preview_path,
    project_path,
    save_project_state,
    save_script,
    video_spec_path,
    writeIfChange,
)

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


def save_demo_video_spec(state: VideoState) -> dict[str, object]:
    """假节点：生成一个教学版的视频规格，不调用模型，也不代表正式规范。

    这一步把口播稿和设计来源拼成一份固定模板的规格文件（video-spec.md），
    成功后回填 video_spec_path 并把阶段推进到 SPEC_READY。
    真实项目里这里会调用模型把口播稿拆成分镜/字幕/画面清单。
    """

    # 上游任一节点已经失败，就什么都不做，保持 FAILED 不变
    if state["stage"] == "FAILED":
        return {}
    try:
        # 教学版规格：固定模板，不调模型；内容只由设计来源和口播稿决定
        spec = (
            "# 视频规格（教学 Demo）\n\n"
            "> 占位文件：不调用模型，不代表正式规范。\n\n"
            f"- 设计来源：{state['design_source']}\n"
            f"- 口播稿：{state['script']}\n"
        )
        # writeIfChange 只在内容变化时才写盘，避免每次重跑都改文件时间戳
        changed = writeIfChange(video_spec_path, spec)
        if not changed:
            print(f"[save_demo_video_spec] 视频规格内容没有变化，跳过写入：{video_spec_path}")
        # 返回增量：告诉后续节点规格文件在哪，并把阶段标成 SPEC_READY
        return {"video_spec_path": str(video_spec_path), "stage": "SPEC_READY"}
    except Exception:
        # 写文件失败不往上抛异常，转成 FAILED 状态交给后面的节点处理
        return {
            "stage": "FAILED",
            "errors": ["保存视频规格失败"],
        }


def build_demo_project(state: VideoState) -> dict[str, object]:
    """假节点：模拟搭建视频工程，只写一个预览占位文件，不真正生成视频。不调用hyperframes"""

    # 上游已经失败就直接跳过
    if state["stage"] == "FAILED":
        return {}
    try:
        # 教学版只写一个预览占位文件；真实项目里这里才产出分镜/配音/字幕/HTML 工程
        # 注意：这一步产出的是“渲染要用的材料”，不是最终 MP4，所以校验放在它后面
        preview = (
            "Demo 预览占位文件\n"
            f"设计来源：{state['design_source']}\n"
            f"口播稿：{state['script']}\n"
        )
        changed = writeIfChange(preview_path, preview)
        if not changed:
            print(f"[build_demo_project] 预览内容没有变化，跳过写入：{preview_path}")
        # 返回工程目录路径，阶段推进到 BUILDING（工程已搭好，还没开始渲染）
        return {"project_path": str(project_path), "stage": "BUILDING"}
    except Exception:
        return {
            "stage": "FAILED",
            "errors": ["构建示例工程失败"],
        }


def validate_demo_outputs(state: VideoState) -> dict[str, object]:
    """检查教学版视频规格和工程路径是否已经准备好。

    它检查的是“渲染前要用的材料在不在”（规格文件 + 工程目录），
    不是检查最终视频——最终视频要到 render_demo 才产出。
    """

    if state["stage"] == "FAILED":
        return {}

    # 缺什么记什么，最后一次性汇总到 errors 里
    miss: list[str] = []
    spec = state.get("video_spec_path")
    if not spec or not Path(spec).is_file():
        miss.append("video_spec_path")
    proj = state.get("project_path")
    if not proj or not Path(proj).is_dir():
        miss.append("project_path")

    # 只要有缺项就置为失败，并把缺的字段名写进 errors
    if miss:
        return {
            "stage": "FAILED",
            "errors": [f"缺少产物：{', '.join(miss)}"],
        }
    # 材料齐全，阶段推进到 VALIDATING，随后由条件边决定去渲染还是去失败
    return {"stage": "VALIDATING"}


def route_after_validation(state: VideoState) -> str:
    """根据状态决定校验之后走失败分支还是渲染分支。

    这不是节点，而是条件边上的“岔路口判断函数”：不改状态，只返回下一个目标节点名。
    stage 已经是 FAILED 或 errors 里有内容，就走 fail_demo；否则走 render_demo。
    """
    if state["stage"] == "FAILED" or state["errors"]:
        return "fail_demo"
    return "render_demo"


def render_demo(state: VideoState) -> dict[str, object]:
    """假节点：模拟“渲染出片”这一步，不真正调用渲染器/不调用 HyperFrames。

    真实项目里会拿工程目录去转码出 MP4；教学版只推进阶段到 COMPLETED。
    """
    if state["stage"] == "FAILED":
        return {}
    print("[render_demo] 模拟渲染完成（教学占位，不真正出片）")
    # 走到这里说明校验通过，阶段推进到最终完成态
    return {"stage": "COMPLETED"}


def fail_demo(state: VideoState) -> dict[str, object]:
    """假节点：失败分支的收尾节点，打印错误并把阶段固定在 FAILED。"""
    print(f"[fail_demo] 流程失败：{state['errors']}")
    # 只负责收尾，errors 保留上游已经写好的内容
    return {"stage": "FAILED"}


def build_demo_graph():
    """创建本节的状态图：读取 → 落盘口播稿 → 设计 → 规格 → 搭工程 → 校验分叉 → 出片/失败 → 存快照。"""

    builder = StateGraph(VideoState)

    # ——— 登记节点：每个函数都是一步处理，读 state 并返回要合并的增量 ———
    builder.add_node("receive_request", receive_request)              # 假节点：标记 RECEIVED
    builder.add_node("save_script", save_script)                       # 真节点：写 script.md
    builder.add_node("prepare_design", prepare_design)                 # 假节点：标记 DESIGN_READY
    builder.add_node("save_demo_video_spec", save_demo_video_spec)     # 假节点：写 video-spec.md
    builder.add_node("build_demo_project", build_demo_project)         # 假节点：搭工程 + 写 preview.txt
    builder.add_node("validate_demo_outputs", validate_demo_outputs)   # 校验：规格和工程目录是否齐全
    builder.add_node("render_demo", render_demo)                       # 假节点：模拟出片
    builder.add_node("fail_demo", fail_demo)                           # 假节点：失败收尾
    builder.add_node("save_project_state", save_project_state)         # 真节点：写状态快照

    # ——— 普通边：固定先后顺序，像水渠一样一环扣一环 ———
    builder.add_edge(START, "receive_request")
    builder.add_edge("receive_request", "save_script")
    builder.add_edge("save_script", "prepare_design")
    builder.add_edge("prepare_design", "save_demo_video_spec")
    builder.add_edge("save_demo_video_spec", "build_demo_project")
    # 校验放在搭工程之后、渲染之前：此时规格和工程目录刚产出，渲染还没开始
    builder.add_edge("build_demo_project", "validate_demo_outputs")

    # ——— 条件边：校验之后分叉，由 route_after_validation 按错误列表决定走哪条 ———
    # errors 为空且 stage 未失败 → render_demo；否则 → fail_demo
    builder.add_conditional_edges(
        "validate_demo_outputs",
        route_after_validation,
        {
            "render_demo": "render_demo",
            "fail_demo": "fail_demo",
        },
    )

    # ——— 两条分支最后都汇到保存状态快照，这样成功和失败都能留下记录 ———
    builder.add_edge("render_demo", "save_project_state")
    builder.add_edge("fail_demo", "save_project_state")
    builder.add_edge("save_project_state", END)

    return builder.compile()