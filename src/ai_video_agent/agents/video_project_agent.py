# create_deep_agent：deepagents 包的顶层工厂，在 create_agent 基础上预装了文件系统、子代理等工具
from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from langchain.agents.middleware import TodoListMiddleware
from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware
from langchain_core.messages import HumanMessage
from langgraph.graph.state import RunnableConfig

# 模型适配器在 infrastructure 包，跨包一律用绝对导入
from ai_video_agent.domain.state import VideoState
from ai_video_agent.infrastructure.model import create_model
from ai_video_agent.infrastructure.project_backend import VideoProjectBackend
from ai_video_agent.infrastructure.run_workspace import RunPaths, resolve_run_paths
from ai_video_agent.infrastructure.video_project import (
  VideoProjectSummary,
  reset_video_project_directory,
  validate_video_project,
)

SystemPrompt = """你负责根据工作区中的 /video-spec.md 创建完整的多场景 HyperFrames 视频工程。

必须遵守以下规则：
1. 开始后必须先使用 write_todos 制定计划，再查看可用的 Skills，找到与视频工程生成匹配的技能，并先完整读取该技能的 SKILL.md 文档，然后才开始动手。
2. 完整读取 /video-spec.md，严格按照 Skill 中规定的工程目录结构、时间轴、Composition 文件契约和完成条件，在 /video-project/ 目录下生成视频工程。
3. 只能修改 /video-project/ 目录内的文件；/video-spec.md、/script.md、Skill 文档以及工作区中的其他文件都只能作为只读输入，不得修改。
4. 不要执行 shell、npm、npx、HyperFrames CLI、脚手架或任何同类命令，也不要检查、预览或渲染视频。
5. 结束前必须读回 index.html、package.json、hyperframes.json、meta.json、build-report.md 以及所有场景文件（compositions/scene-XX.html），确认每个文件的真实内容都已经正确落盘，并且与 /video-spec.md 保持一致。
6. 保持简洁：不要读取 hyperframes-template* 等参考工程，不要在思考中逐像素设计布局；按 Skill 契约直接写简洁合法的文件，完成一幕的规划就立即用 write_file 写出，再继续下一幕。
"""


def create_video_project_agent(run_paths: RunPaths):
  """创建搭建视频工程的 DeepAgent；backend 根目录指向本次运行的目录。"""

  # 自定义网关模型不支持 Anthropic 的 cache_control 提示词缓存，
  # 按 provider 注册 harness profile，把 deepagents 自动挂上的提示词缓存中间件剔除
  register_harness_profile(
    "anthropic",
    HarnessProfile(excluded_middleware=frozenset({AnthropicPromptCachingMiddleware})),
  )

  return create_deep_agent(
    model=create_model(),
    system_prompt=SystemPrompt,
    backend=VideoProjectBackend(
      root_dir=run_paths.root,
      virtual_mode=True,
    ),
    middleware=[TodoListMiddleware()],
    skills=["/skills/"],
  )


def generate_video_project(
  state: VideoState,
  config: RunnableConfig | None = None,
) -> tuple[VideoProjectSummary, list[str]]:
  """准备目录、运行 Agent、验收成果，返回摘要和工具调用记录。"""

  # 本次运行的路径统一由 state 里的 run_id 推导，缺失时直接报错
  run_id = state.get("run_id")
  if not run_id:
    raise ValueError("缺少 run_id，无法定位本次运行目录")
  run_paths = resolve_run_paths(str(run_id))

  # 检查本次运行目录下的 video-spec.md 和 Skill 文档是否存在
  missing = []
  if not run_paths.video_spec.is_file():
    missing.append(str(run_paths.video_spec))
  if not run_paths.video_project_skill.is_file():
    missing.append(str(run_paths.video_project_skill))
  if missing:
    raise RuntimeError("缺少文件：" + "、".join(missing))

  reset_video_project_directory(run_paths)

  agent = create_video_project_agent(run_paths)
  result = agent.invoke(
    {
      "messages": [
        HumanMessage(
          content="请读取 /video-spec.md，按照 video-project Skill 在 /video-project/ 下生成视频工程。"
        )
      ]
    },
    config=config,
  )

  # 检查执行过程：记录模型发起的工具调用
  tool_records = [
    f"{call['name']}({call.get('args', {})})"
    for message in result.get("messages", [])
    for call in (getattr(message, "tool_calls", None) or [])
  ]

  summary = validate_video_project(run_paths)
  return summary, tool_records


