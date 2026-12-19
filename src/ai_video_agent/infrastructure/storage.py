import json
from pathlib import Path

from ai_video_agent.domain.schema import VideoSpec
from ai_video_agent.domain.state import VideoState


# 项目根目录：本文件在 src/ai_video_agent/infrastructure/ 下，parents[0]=infrastructure，parents[1]=ai_video_agent，parents[2]=src，parents[3]=项目根
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# 本次任务的工作目录（落盘区）：中间产物、状态快照都往这里放，不散落在项目根
workspace_root = PROJECT_ROOT / "workspace"

# 口播稿输入文件：把 main 里写死的脚本挪到文件，换稿只改文件、不动代码
script_path = workspace_root / "script.md"

# 视频规格文件：设计阶段产出的文字清单
video_spec_path = workspace_root / "video-spec.md"

# 本次任务的项目目录：放中间产物
project_path = workspace_root / "project"

# 预览文件：项目目录下 output/preview.txt
preview_path = project_path / "output" / "preview.txt"

# 工作流状态快照的起点：下一轮从这份 JSON 恢复，就不再从头跑
start_path = workspace_root / "project-state.json"


def writeIfChange(path: Path, content: str) -> bool:
    """只有文件内容发生变化时才写入。

    返回 True 表示本次真的写入了文件（文件原本不存在，或内容有变化）；
    返回 False 表示文件已存在且内容完全一致，本次没有写入。
    """
    # 父目录可能还不存在（例如 workspace 第一次落盘），先补建；已存在也不报错
    path.parent.mkdir(parents=True, exist_ok=True)

    # 文件存在且内容一字不差，跳过写入，避免无意义的磁盘写入和时间戳变化
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False

    path.write_text(content, encoding="utf-8")
    return True


def render_video_spec(spec: VideoSpec, design_source: str) -> str:
    """把 VideoSpec 渲染成 video-spec.md 的 Markdown 文本。

    规则版 save_video_spec 和 DeepAgent 版 generate_video_spec 共用它，
    保证两种生成方式落盘出来的规格文件格式一致。
    """
    # 按编号顺序（第一幕、第二幕……）渲染 Markdown
    numerals = "一二三四五六七八九十"
    lines = [
        f"# 视频规格：{spec.title}",
        "",
        "## 基本信息",
        "",
        "| 字段 | 值 |",
        "| --- | --- |",
        f"| 标题 | {spec.title} |",
        f"| 画面比例 | {spec.aspect_ratio} |",
        f"| 帧率 | {spec.fps} fps |",
        f"| 场景数量 | {len(spec.scenes)} |",
        f"| 预计总时长 | {spec.estimated_duration_second} 秒 |",
        f"| 设计来源 | {design_source} |",
        "",
        "## 分幕清单",
        "",
    ]
    for index, scene in enumerate(spec.scenes, start=1):
        scene_label = f"第{numerals[index - 1]}幕"
        lines.extend(
            [
                f"### {scene_label}（{scene.scene_id}）｜ {scene.duration_second} 秒",
                "",
                f"- **口播稿**：{scene.narration}",
                f"- **画面意图**：{scene.visual_intent}",
                "- **屏幕文字**：",
                *[f"  - {element}" for element in scene.text_elements],
                f"- **动画**：{scene.animation}",
                f"- **时长**：{scene.duration_second} 秒",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def save_script(state: VideoState) -> dict[str, object]:
    """把状态里的最终口播稿保存为 script.md。

    内容没变化时不重复写入，只打印提示；写文件出错时把阶段置为 FAILED 并记录固定错误文案。
    返回要合并回状态里的增量字段。
    """
    try:
        changed = writeIfChange(script_path, str(state["script"]))
        if not changed:
            print(f"[save_script] 口播稿内容没有变化，跳过写入：{script_path}")
        return {"script_path": str(script_path)}
    except Exception:
        # 兜底：任何写入异常都不往上抛，统一转成失败状态
        return {
            "stage": "FAILED",
            "errors": ["保存口播稿失败"],
        }


def save_project_state(state: VideoState) -> dict[str, object]:
    """把当前状态保存为可观测的 project-state.json 快照。

    内容没变化时跳过写入并打印提示；写文件出错时把阶段置为 FAILED 并记录固定错误文案。
    返回要合并回状态里的增量字段。
    """
    try:
        # ensure_ascii=False 让中文原样写入，indent=2 方便人直接打开看
        content = json.dumps(state, ensure_ascii=False, indent=2)
        changed = writeIfChange(start_path, content)
        if not changed:
            print(f"[save_project_state] 状态内容没有变化，跳过写入：{start_path}")
        return {"project_state_path": str(start_path)}
    except Exception:
        # 兜底：任何写入异常都不往上抛，统一转成失败状态
        return {
            "stage": "FAILED",
            "errors": ["保存状态快照失败"],
        }
