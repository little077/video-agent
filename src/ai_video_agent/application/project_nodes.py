from pathlib import Path

from langgraph.graph.state import RunnableConfig

from ai_video_agent.agents.video_project_agent import generate_video_project
from ai_video_agent.domain.state import VideoState
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths


def begin_project_build(state: VideoState) -> dict[str, object]:
  """搭建视频工程前的准备节点：确认规格文件路径可用后，把阶段推进到 BUILDING。

  上游已经失败（stage == FAILED）时什么都不改；
  状态里缺少 video_spec_path（或对应文件不在磁盘上）时，直接进入 FAILED 并记录原因；
  检查通过后返回 stage=BUILDING，交给后续长时间运行的 Agent 去真正创建工程。
  """

  # 上游任一节点已经失败，就什么都不做，保持 FAILED 不变
  if state["stage"] == "FAILED":
    return {}

  # 没有规格文件的路径，或者路径指向的文件不在磁盘上，后面的 Agent 无据可依
  spec_path = state.get("video_spec_path")
  if not spec_path or not Path(spec_path).is_file():
    return {
      "stage": "FAILED",
      "errors": ["视频规格文件路径缺失，无法开始搭建视频工程"],
    }

  # 材料齐全，阶段推进到 BUILDING：接下来由 Agent 去创建工程
  return {"stage": "BUILDING"}


def build_video_project(
  state: VideoState,
  config: RunnableConfig,
) -> dict[str, object]:
  """调用工程生成 Agent 搭建视频工程，并把结果统一转成状态增量。"""

  # 上游任一节点已经失败，就什么都不做，保持 FAILED 不变
  if state["stage"] == "FAILED":
    return {}

  try:
    # 本次运行的规格文件路径由 state 里的 run_id 推导
    run_id = state.get("run_id")
    if not run_id:
      raise ValueError("缺少 run_id，无法定位本次运行目录")
    expected_spec_path = resolve_run_paths(str(run_id)).video_spec.resolve()

    # state 里的规格文件路径必须是本次运行目录下的那份 video-spec.md，
    # 防止指向其他文件导致 Agent 读错图纸
    spec_path = Path(str(state["video_spec_path"])).resolve()
    if spec_path != expected_spec_path:
      raise ValueError(f"视频规格文件路径不匹配：{spec_path}")

    # 真正调用工程生成 Agent（内部会检查输入文件、清空旧目录、跑 Agent、验收）
    summary, _tool_records = generate_video_project(state, config)

    # 验收出的场景数必须与工作流状态里记录的 scene_count 一致
    if len(summary.scene_ids) != state["scene_count"]:
      raise ValueError("工程场景数量与工作流状态不一致")

    # 验收通过：回填工程路径，阶段推进到 PROJECT_READY
    return {
      "stage": "PROJECT_READY",
      "project_path": summary.project_path,
    }
  except Exception as error:
    # Agent 运行失败或验收不通过，统一转成 FAILED 状态并记录原因
    return {
      "stage": "FAILED",
      "errors": [f"搭建视频工程失败：{error}"],
    }
