import math
import re
from pathlib import Path

from langgraph.types import interrupt
from pydantic import ValidationError

# StateGraph：状态图的「构建器」。先用 add_node 登记节点、add_edge 连边，最后 compile() 才把这张
#   声明式的图编译成可执行对象——它管的是「流程形状」（有哪些步、怎么连），不是节点里的业务逻辑。
# START / END：框架内置的两个「哨兵节点」（值是固定字符串 "__start__" / "__end__"），不是普通函数节点。
#   add_edge(START, "x") 表示图一启动就进 x；add_edge("x", END) 表示 x 跑完就收工。
#   它们由框架提供，不用也不能再 add_node。
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import RunnableConfig

# 规格节点换成 DeepAgent 版本：函数定义在 agents 包，跨包一律绝对导入
from ai_video_agent.agents.creat_video_spec_deepagent import generate_video_spec

# VideoState / Stage 定义在 domain.state：storage 节点函数也要用它做入参类型，放领域层两边都能引
from ai_video_agent.application.project_nodes import (
    begin_project_build,
    build_video_project,
)
from ai_video_agent.domain.design_choice import DesignChoiceResponse, resolve_design
from ai_video_agent.domain.schema import DesignChoiceOption, UserChoice, VideoRequest, VideoSpec, VideoScene
from ai_video_agent.domain.state import VideoState
from ai_video_agent.infrastructure.run_workspace import create_run_id, prepare, resolve_run_paths
from ai_video_agent.infrastructure.storage import (
    render_video_spec,
    save_design_artifact,
    save_project_state,
    save_script,
    writeIfChange,
)


def read_thread_id(config: RunnableConfig) -> str:
    """从节点注入的运行时配置（configurable.thread_id）读取当前线程的真实 thread_id。"""
    thread_id = config.get("configurable", {}).get("thread_id")
    if not thread_id:
        raise ValueError("运行时配置里缺少 thread_id")
    return str(thread_id)


def initialize_run(state: VideoState, config: RunnableConfig) -> dict[str, object]:
    """由服务端生成run_id，并初始化业务逻辑"""
    run_id = create_run_id()
    initial_state:dict[str,object] = {
        "thread_id":"",
        "script": str(state["script"]).strip(),
        "script_path": None,
        "project_state_path": None,
        "design_source": "pending",
        "custom_design_markdown": None,
        "design_path": None,
        "video_spec_path": None,
        "project_path": None,
        "output_path": None,
        "stage": "RECEIVED", 
        "errors": [],        
        "scene_count": 0,
        "run_id": run_id,
    }
    try:
        prepare(run_id)
        # 占位的空 thread_id 换成 LangGraph 运行时由服务端分配的真实线程 ID
        initial_state["thread_id"] = read_thread_id(config)
        return initial_state
    except(FileExistsError, FileNotFoundError, OSError, ValueError) as error:
        return {
            **initial_state,
            "errors": [str(error)],
            "stage": "FAILED",
        }


user_input = UserChoice(
    question="你想选择什么风格?",
    option=[
        DesignChoiceOption(
            value="default",
            label="默认",
            description="使用默认风格",
        ),
        DesignChoiceOption(
            value="custom",
            label="自定义",
            description="使用自定义风格",
        ),
    ],
    instruction="请选择一种设计风格.",
    response_schema=DesignChoiceResponse.model_json_schema(),
)


def mark_waiting_for_design(state: VideoState) -> dict[str, object]:
    """在进入中断节点前，先写入可观察的等待阶段 WAITING_FOR_DESIGN。"""
    if state["stage"] == "FAILED":
        return {}
    return {"stage": "WAITING_FOR_DESIGN"}


def user_choice(state: VideoState) -> dict[str, object]:
    """暂停 Graph：把稳定的设计选择问题通过 interrupt 交给外部客户端，等待用户回复。

    response_schema 会让 LangGraph 在恢复时先按 DesignChoiceResponse 校验答案，
    不合法直接拒绝、不写入状态，客户端可以换一个合法答案再次恢复。
    """
    if state["stage"] == "FAILED":
        return {}
    choice = interrupt(user_input, response_schema=DesignChoiceResponse)
    return {
        "design_source": choice.design_source,
        "custom_design_markdown": choice.design_markdown,
    }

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
        "custom_design_markdown": None,
        "design_path": None,
        # 三个路径都还没有产物，一律 None，由对应节点跑完再回填
        "video_spec_path": None,
        "project_path": None,
        "output_path": None,
        "stage": "RECEIVED",  # 初始阶段：一切还没开始
        "errors": [],         # 起点没有任何错误、
        "scene_count": 0,
        "run_id": None,
        
    }



def receive_request(state: VideoState) -> dict[str, object]:
    """假节点：表示工作流已经接收输入。"""

    # 上游已经失败就不要再覆盖 stage，空增量等于什么都不改
    if state["stage"] == "FAILED":
        return {}
    return {"stage": "RECEIVED"}


def prepare_design(state: VideoState) -> dict[str, object]:
    """解析默认设计并合入用户的自定义覆盖，落盘 design.md 后推进到 DESIGN_READY。"""

    if state["stage"] == "FAILED":
        return {}
    if state["design_source"] == "pending":
        return {
            "stage": "FAILED",
            "errors": ["尚未提交设计选择，不能继续生成 VideoSpec"],
        }
    try:
        choice = DesignChoiceResponse(
            design_source=state["design_source"],
            design_markdown=state.get("custom_design_markdown"),
        )
        design_markdown = resolve_design(choice)
        saved = save_design_artifact(design_markdown, run_id=str(state["run_id"]))
        if saved.get("stage") == "FAILED":
            return saved
        return {**saved, "stage": "DESIGN_READY"}
    except (KeyError, OSError, ValueError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"准备设计失败：{error}"],
        }


def save_video_spec(state: VideoState) -> dict[str, object]:
    """按 state 里的口播稿和 scene_count 构造 VideoSpec，校验后输出 video-spec.md。

    scene_count > 0 时按该幕数把口播稿拆成对应幕数；为 0 时整篇作为 1 幕。
    每幕字段只从 state 取（script / design_source / scene_count），不写死具体动效；
    构造 VideoSpec 时由 Pydantic 校验全部约束，最后按「第一幕、第二幕……」顺序写 MD，
    成功回填 video_spec_path、scene_count 并把阶段推进到 SPEC_READY。
    """

    # 上游任一节点已经失败，就什么都不做，保持 FAILED 不变
    if state["stage"] == "FAILED":
        return {}
    try:
        script = str(state["script"]).strip()
        # 幕数来自 state：>0 表示上游指定目标幕数；0 表示未指定，整篇口播稿作为 1 幕
        target_scene_count = int(state.get("scene_count") or 0) or 1

        # 1. 按目标幕数把口播稿切成连续片段：
        #    句数足够时按完整句子均匀分组，句数不够时再按字数均分，不按句数决定幕数
        sentences = [
            part.strip()
            for part in re.findall(r"[^。！？!?；;…\n]+[。！？!?；;…]*", script)
            if part.strip()
        ] or [script]
        narrations: list[str] = []
        if len(sentences) >= target_scene_count:
            index = 0
            for i in range(target_scene_count):
                size = len(sentences) // target_scene_count + (
                    1 if i < len(sentences) % target_scene_count else 0
                )
                narrations.append("".join(sentences[index : index + size]))
                index += size
        else:
            start = 0
            base, extra = divmod(len(script), target_scene_count)
            for i in range(target_scene_count):
                end = start + base + (1 if i < extra else 0)
                if script[start:end].strip():
                    narrations.append(script[start:end].strip())
                start = end

        # 2. 逐幕构造 VideoScene：只使用 state 里的 script、scene_count、design_source
        design_source = str(state["design_source"])
        scenes = []
        for index, narration in enumerate(narrations, start=1):
            elements: list[str] = []
            for clause in re.split(r"[，,、。！？!?；;：:…]+", narration):
                if clause.strip() and clause.strip() not in elements:
                    elements.append(clause.strip())
                if len(elements) == 4:
                    break
            spoken_chars = len(re.sub(r"\s+", "", narration))
            scenes.append(
                VideoScene(
                    scene_id=f"scene-{index:02d}",
                    narration=narration,
                    visual_intent=f"以画面呈现口播内容：{narration}",
                    text_elements=elements or [narration],
                    # state 里目前只有设计来源标识，没有具体动效字段，这里不再写死动画名
                    animation=f"按 {design_source} 设计来源对应的动效方案执行",
                    duration_second=max(2, min(20, math.ceil(spoken_chars / 4))),
                )
            )

        # 3. 组装 VideoSpec：这一步会走完全部 Pydantic 校验（scene_id 连续性、时长范围等）
        title = re.sub(r"[。！？!?；;…\s]+", "", script)[:30] or "未命名视频"
        spec = VideoSpec(title=title, scenes=scenes)

        # 4. 按编号顺序（第一幕、第二幕……）渲染 Markdown（模板在 storage 里与 DeepAgent 版共用）
        content = render_video_spec(spec, design_source)

        # 本次运行的规格文件路径由 state 里的 run_id 推导，与 build_video_project 的路径校验一致
        run_id = state.get("run_id")
        if not run_id:
            raise ValueError("缺少 run_id，无法定位本次运行目录")
        spec_path = resolve_run_paths(str(run_id)).video_spec

        # writeIfChange 只在内容变化时才写盘，避免每次重跑都改文件时间戳
        changed = writeIfChange(spec_path, content)
        if not changed:
            print(f"[save_video_spec] 视频规格内容没有变化，跳过写入：{spec_path}")
        # 返回增量：回填规格路径和实际幕数，阶段推进到 SPEC_READY
        return {
            "video_spec_path": str(spec_path),
            "scene_count": len(spec.scenes),
            "stage": "SPEC_READY",
        }
    except ValidationError as exc:
        # 构造 VideoSpec 违反 schema 约束时，把具体字段原因汇总进 errors
        details = [
            f"{'.'.join(str(part) for part in err['loc'])}：{err['msg']}"
            for err in exc.errors()
        ]
        return {
            "stage": "FAILED",
            "errors": [f"视频规格校验失败：{'；'.join(details)}"],
        }
    except Exception:
        # 写文件失败不往上抛异常，转成 FAILED 状态交给后面的节点处理
        return {
            "stage": "FAILED",
            "errors": ["保存视频规格失败"],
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
    design = state.get("design_path")
    if not design or not Path(design).is_file():
        miss.append("design_path")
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
    """创建本节的状态图：读取 → 落盘口播稿 → 标记等待设计 → 保存等待快照 → 中断等待用户选择设计风格 → 合并设计 → 规格 → 准备建工程 → 搭工程 → 校验分叉 → 出片/失败 → 存快照。"""

    builder = StateGraph(VideoState)

    # ——— 登记节点：每个函数都是一步处理，读 state 并返回要合并的增量 ———
    builder.add_node("initialize_run", initialize_run)              # 假节点：标记 RECEIVED
    builder.add_node("save_script", save_script)                       # 真节点：写 script.md
    builder.add_node("mark_waiting_for_design", mark_waiting_for_design)  # 状态节点：进入中断前标记 WAITING_FOR_DESIGN
    builder.add_node("save_waiting_state", save_project_state)         # 真节点：中断前落盘等待状态快照
    builder.add_node("user_choice", user_choice)                     # 中断节点：通过 interrupt 等待用户选择设计风格
    builder.add_node("prepare_design", prepare_design)                 # 真节点：合并默认设计与自定义覆盖，写 design.md
    builder.add_node("generate_video_spec", generate_video_spec)           # 真节点：DeepAgent 生成并写 video-spec.md
    builder.add_node("begin_project_build", begin_project_build)       # 真节点：检查规格路径并把阶段推进到 BUILDING
    builder.add_node("build_video_project", build_video_project)       # 真节点：调工程生成 Agent 生成 HyperFrames 工程
    builder.add_node("validate_demo_outputs", validate_demo_outputs)   # 校验：设计、规格和工程目录是否齐全
    builder.add_node("render_demo", render_demo)                       # 假节点：模拟出片
    builder.add_node("fail_demo", fail_demo)                           # 假节点：失败收尾
    builder.add_node("save_project_state", save_project_state)         # 真节点：写状态快照

    # ——— 普通边：固定先后顺序，像水渠一样一环扣一环 ———
    builder.add_edge(START, "initialize_run")
    builder.add_edge("initialize_run", "save_script")
    # 口播稿落盘后再进入设计选择：先标记等待阶段并存一份等待快照，再到 user_choice 中断等待客户端回复
    builder.add_edge("save_script", "mark_waiting_for_design")
    builder.add_edge("mark_waiting_for_design", "save_waiting_state")
    builder.add_edge("save_waiting_state", "user_choice")
    # 用户选择完成后继续进入设计准备，后续流程与之前一致
    builder.add_edge("user_choice", "prepare_design")
    builder.add_edge("prepare_design", "generate_video_spec")
    builder.add_edge("generate_video_spec", "begin_project_build")
    builder.add_edge("begin_project_build", "build_video_project")
    # 校验放在搭工程之后、渲染之前：此时规格和工程目录刚产出，渲染还没开始
    builder.add_edge("build_video_project", "validate_demo_outputs")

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