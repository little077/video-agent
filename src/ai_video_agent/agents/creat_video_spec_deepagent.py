# create_deep_agent：deepagents 包的顶层工厂，在 create_agent 基础上预装了文件系统、子代理等工具
import time

from deepagents import HarnessProfile, create_deep_agent, register_harness_profile
from langchain_anthropic.middleware import AnthropicPromptCachingMiddleware
from langchain_core.messages import HumanMessage
from langgraph.graph.state import RunnableConfig

# 模型适配器在 infrastructure 包，跨包一律用绝对导入；不传 model 会退回默认 claude-sonnet-4-6，
# 既读不到 .env 里的网关配置，也会触发 model=None 的弃用警告
from ai_video_agent.domain.schema import VideoSpec
from ai_video_agent.domain.state import VideoState
from ai_video_agent.infrastructure.model import create_model
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths
from ai_video_agent.infrastructure.storage import render_video_spec, writeIfChange


SystemPrompt = """
 你负责把用户已经确认的中文口播稿规划成短知识短视频场景。要求：
  1.按照语义拆分至1~6个连续场景，不按固定字数机械拆分；
  2. 如果原文中包含第一、第二、第三等并列结构，每一项单独成幕；
  3. 严格保留原始对应口播稿，不增加原文没有的事实；
  4. 每幕只设置一个主要视觉意图和一种简单动画；
  5. scene_id 必须从 scene-01 开始按顺序连续编号（scene-01、scene-02……）；
  6. 每幕 text_elements 为 1~4 条，duration_second 为 2~20 的整数，title 不超过 30 字；
  7. 必须通过 VideoSpec 结构化工具返回结果，不要只回复普通文本，也不创建视频工程。

"""

def create_video_spec_agent():
  """创建返回视频规格的 DeepAgent"""

  # 自定义网关模型（glm-5.4）不支持 Anthropic 的 cache_control 提示词缓存，
  # 按 provider 注册 harness profile，把 deepagents 自动挂上的提示词缓存中间件剔除
  register_harness_profile(
    "anthropic",
    HarnessProfile(excluded_middleware=frozenset({AnthropicPromptCachingMiddleware})),
  )

  return create_deep_agent(model=create_model(),
  system_prompt=SystemPrompt,
  response_format=VideoSpec)


def generate_video_spec(state: VideoState, config: RunnableConfig) -> dict[str, object]:
  """真实调用 LLM，用 DeepAgent 生成视频规格并落盘为 video-spec.md。"""

  # 上游已经失败就跳过，不再调用模型（state 里的失败值是全大写 FAILED）
  if state["stage"] == "FAILED":
    return {}

  try:
    script = str(state["script"]).strip()
    print(
      "[generate_video_spec] 正在调用 DeepAgent 生成视频规格（模型思考 + 结构化输出通常需要 1 分钟左右）...",
      flush=True,
    )
    started = time.perf_counter()
    agent = create_video_spec_agent()

    result = agent.invoke(
      {
        "messages": [
          HumanMessage(
            content=(
              "请根据下面的最终口播稿生成 video script，不要改写事实，也不要添加原文没有的观点。\n"
              + script
            )
          )
        ]
      },
      config=config,
    )
    print(f"[generate_video_spec] DeepAgent 返回，耗时 {time.perf_counter() - started:.1f} 秒", flush=True)

    # response_format=VideoSpec 时结构化结果不在 messages 里，而在 structured_response；
    # 节点只能返回 VideoState 的增量字段，不能把整个 result 直接交回给状态图
    spec = result.get("structured_response")
    if isinstance(spec, dict):
      spec = VideoSpec.model_validate(spec)
    if not isinstance(spec, VideoSpec):
      raise TypeError("模型没有返回合法的视频规格")

    # 本次运行的规格文件路径由 state 里的 run_id 推导（var/runs/<run_id>/video-spec.md），
    # 与 build_video_project 的路径校验用同一套定位规则
    run_id = state.get("run_id")
    if not run_id:
      raise ValueError("缺少 run_id，无法定位本次运行目录")
    spec_path = resolve_run_paths(str(run_id)).video_spec

    # 渲染模板与规则版 save_video_spec 共用，落盘格式保持一致
    content = render_video_spec(spec, str(state["design_source"]))
    changed = writeIfChange(spec_path, content)
    if not changed:
      print(f"[generate_video_spec] 视频规格内容没有变化，跳过写入：{spec_path}")
    print(f"[generate_video_spec] 视频规格已写入：{spec_path}（共 {len(spec.scenes)} 幕）", flush=True)

    return {
      "video_spec_path": str(spec_path),
      "scene_count": len(spec.scenes),
      "stage": "SPEC_READY",
    }
  except Exception as e:
    print(f"Error generating video spec: {e}", flush=True)
    return {
      "stage": "FAILED",
      "errors": [f"生成视频规格失败：{e}"],
    }
