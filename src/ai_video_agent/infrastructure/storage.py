import json
from pathlib import Path

from ai_video_agent.domain.schema import VideoSpec
from ai_video_agent.domain.state import VideoState
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths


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

    模板严格按 VideoSpec / VideoScene 的字段名逐行输出「字段名: 值」，
    字段名与 schema 保持一致；design_source 不属于 VideoSpec 字段，不渲染进文件。
    """
    lines = [
        "# Video Spec",
        "",
        "## Basic",
        "",
        f"- title: {spec.title}",
        f"- aspect_ratio: {spec.aspect_ratio}",
        f"- estimated_duration_second: {spec.estimated_duration_second}s",
        f"- fps: {spec.fps}",
        "",
        "## Scenes",
        "",
    ]
    for scene in spec.scenes:
        lines.extend(
            [
                f"### {scene.scene_id}",
                "",
                f"- scene_id: {scene.scene_id}",
                f"- narration: {scene.narration}",
                f"- visual_intent: {scene.visual_intent}",
                f"- text_elements: {'、'.join(scene.text_elements)}",
                f"- animation: {scene.animation}",
                f"- duration_second: {scene.duration_second}s",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def save_script(state: VideoState) -> dict[str, object]:
    """把状态里的最终口播稿保存到本次运行目录下的 script.md。

    运行目录由 state 里的 run_id 推导（var/runs/<run_id>），不再写死全局 workspace；
    内容没变化时不重复写入，只打印提示；写文件出错时把阶段置为 FAILED 并记录固定错误文案。
    返回要合并回状态里的增量字段。
    """
    try:
        # 本次运行的路径统一由 run_id 推导，不把 Path 对象存进 state
        paths = resolve_run_paths(str(state["run_id"]))
        changed = writeIfChange(paths.script, str(state["script"]))
        if not changed:
            print(f"[save_script] 口播稿内容没有变化，跳过写入：{paths.script}")
        return {"script_path": str(paths.script)}
    except Exception:
        # 兜底：任何写入异常都不往上抛，统一转成失败状态
        return {
            "stage": "FAILED",
            "errors": ["保存口播稿失败"],
        }


def save_design_artifact(design_markdown: str, *, run_id: str) -> dict[str, object]:
    """把合并后的完整设计写入本次运行目录下的 design.md。

    路径由 run_id 推导（var/runs/<run_id>/design.md），内容没变化时跳过写入；
    写文件出错时把阶段置为 FAILED 并记录固定错误文案，返回要合并回状态里的增量字段。
    """
    try:
        paths = resolve_run_paths(run_id)
        changed = writeIfChange(paths.design, design_markdown)
        if not changed:
            print(f"[save_design_artifact] 设计内容没有变化，跳过写入：{paths.design}")
        return {"design_path": str(paths.design)}
    except (OSError, ValueError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存 design.md 失败：{error}"],
        }


def save_project_state(state: VideoState) -> dict[str, object]:
    """把当前状态保存为本次运行目录下的 project-state.json 快照。

    路径同样由 state 里的 run_id 推导（var/runs/<run_id>/project-state.json）；
    内容没变化时跳过写入并打印提示；写文件出错时把阶段置为 FAILED 并记录固定错误文案。
    返回要合并回状态里的增量字段。
    """
    try:
        paths = resolve_run_paths(str(state["run_id"]))
        # ensure_ascii=False 让中文原样写入，indent=2 方便人直接打开看
        content = json.dumps(state, ensure_ascii=False, indent=2)
        changed = writeIfChange(paths.state, content)
        if not changed:
            print(f"[save_project_state] 状态内容没有变化，跳过写入：{paths.state}")
        return {"project_state_path": str(paths.state)}
    except Exception:
        # 兜底：任何写入异常都不往上抛，统一转成失败状态
        return {
            "stage": "FAILED",
            "errors": ["保存状态快照失败"],
        }
