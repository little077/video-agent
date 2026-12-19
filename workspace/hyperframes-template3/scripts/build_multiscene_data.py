from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any


BASIC_FIELD_PATTERN = re.compile(r"^- ([a-z_]+):\s*(.+)$", re.MULTILINE)
FIELD_PATTERN = re.compile(r"^- ([a-z_]+):\s*(.+)$", re.MULTILINE)
SCENE_PATTERN = re.compile(
    r"^### (?P<heading>scene-\d+)\s*$\n(?P<body>.*?)(?=^### scene-\d+\s*$|\Z)",
    re.MULTILINE | re.DOTALL,
)
REQUIRED_SCENE_FIELDS = {
    "scene_id",
    "narration",
    "visual_intent",
    "text_elements",
    "animation",
    "duration",
}
ORDINAL_LABELS = {"第一", "第二", "第三", "第四", "第五", "第六"}


def split_text_elements(value: str) -> list[str]:
    """把 VideoSpec 的 text_elements 拆成可以直接绑定的文本变量。"""
    return [part.strip() for part in re.split(r"[、，,/]", value) if part.strip()]


def parse_duration(value: str) -> float:
    """把 4s 形式的时长转成秒，并保护课程允许的范围。"""
    match = re.fullmatch(r"(?P<seconds>\d+(?:\.\d+)?)s", value.strip())
    if match is None:
        raise ValueError(f"场景时长必须使用秒并以 s 结尾：{value}")

    duration = float(match.group("seconds"))
    if not 2 <= duration <= 12:
        raise ValueError(f"场景时长必须在 2～12 秒之间：{duration}")
    return duration


def format_seconds(value: float) -> str:
    return str(int(value)) if value.is_integer() else f"{value:g}"


def build_scene_variables(
    fields: dict[str, str],
    *,
    scene_index: int,
    start: float,
    duration: float,
) -> dict[str, str | float]:
    """把业务字段映射为场景模板需要的实例变量。"""
    text_elements = split_text_elements(fields["text_elements"])
    if not text_elements:
        text_elements = [fields["narration"]]

    first = text_elements[0]
    if first in ORDINAL_LABELS and len(text_elements) > 1:
        headline = text_elements[1]
        subtitle = " · ".join(text_elements[2:]) or fields["narration"]
        scene_label = f"SCENE {scene_index:02d} · {first}条原则"
    else:
        headline = first
        subtitle = " · ".join(text_elements[1:]) or fields["narration"]
        scene_label = f"SCENE {scene_index:02d} · 总论点"

    end = start + duration
    return {
        "sceneLabel": scene_label,
        "headline": headline,
        "subtitle": subtitle,
        "narration": fields["narration"],
        "visualIntent": fields["visual_intent"],
        "animationHint": fields["animation"],
        "sceneDuration": duration,
        "globalWindow": f"全局 {format_seconds(start)}s～{format_seconds(end)}s",
        "localWindow": f"局部 0s～{format_seconds(duration)}s",
        "background": "#07111f",
        "surface": "#12243b",
        "surfaceStrong": "#173553",
        "foreground": "#f5f7fa",
        "muted": "#9fb1c7",
        "accent": "#65e6c4",
        "accentWarm": "#ffcc66",
    }


def build_manifest(video_spec: str, *, limit: int | None = None) -> dict[str, Any]:
    """读取多幕 VideoSpec，生成 JSON 数据契约和累计时间窗口。"""
    basic_section = video_spec.split("## Scenes", maxsplit=1)[0]
    basic = dict(BASIC_FIELD_PATTERN.findall(basic_section))
    matches = list(SCENE_PATTERN.finditer(video_spec))
    if not matches:
        raise ValueError("VideoSpec 中没有找到 scene-01 格式的场景。")

    if limit is not None:
        if limit < 1:
            raise ValueError("limit 必须大于 0。")
        matches = matches[:limit]

    scenes: list[dict[str, Any]] = []
    start = 0.0

    for index, match in enumerate(matches, start=1):
        fields = dict(FIELD_PATTERN.findall(match.group("body")))
        missing = sorted(REQUIRED_SCENE_FIELDS - fields.keys())
        if missing:
            raise ValueError(
                f"{match.group('heading')} 缺少字段：" + "、".join(missing)
            )

        expected_scene_id = f"scene-{index:02d}"
        scene_id = fields["scene_id"]
        if scene_id != match.group("heading"):
            raise ValueError(f"{match.group('heading')} 的标题与 scene_id 不一致。")
        if scene_id != expected_scene_id:
            raise ValueError(
                f"场景编号必须连续：期待 {expected_scene_id}，实际得到 {scene_id}。"
            )

        duration = parse_duration(fields["duration"])
        variables = build_scene_variables(
            fields,
            scene_index=index,
            start=start,
            duration=duration,
        )
        scenes.append(
            {
                "sceneId": scene_id,
                "composition": f"compositions/{scene_id}.html",
                "start": start,
                "duration": duration,
                "end": start + duration,
                "variables": variables,
            }
        )
        start += duration

    return {
        "source": "workspace/video-spec.md",
        "title": basic.get("title", "多场景视频"),
        "aspectRatio": basic.get("aspect_ratio", "9:16"),
        "fps": int(basic.get("fps", "30")),
        "sceneCount": len(scenes),
        "totalDuration": start,
        "scenes": scenes,
    }


def render_scene_slots(manifest: dict[str, Any]) -> str:
    slots: list[str] = []
    for scene in manifest["scenes"]:
        variables = html.escape(
            json.dumps(scene["variables"], ensure_ascii=False, separators=(",", ":")),
            quote=True,
        )
        slots.append(
            "\n".join(
                [
                    "      <div",
                    f'        id="slot-{scene["sceneId"]}"',
                    '        class="clip scene-slot"',
                    f'        data-composition-id="{scene["sceneId"]}"',
                    f'        data-composition-src="{scene["composition"]}"',
                    f'        data-variable-values="{variables}"',
                    f'        data-start="{format_seconds(scene["start"])}"',
                    f'        data-duration="{format_seconds(scene["duration"])}"',
                    '        data-track-index="1"',
                    '        data-width="1080"',
                    '        data-height="1920"',
                    "      ></div>",
                ]
            )
        )
    return "\n\n".join(slots)


def render_index(template: str, manifest: dict[str, Any]) -> str:
    """只生成总时间轴和实例变量，不修改三个手工场景模板。"""
    duration_token = "__TOTAL_DURATION__"
    slots_token = "<!-- GENERATED_SCENE_SLOTS -->"
    if duration_token not in template or slots_token not in template:
        raise ValueError("index 模板缺少总时长或场景插槽占位符。")

    return (
        template.replace(
            duration_token,
            format_seconds(float(manifest["totalDuration"])),
        )
        .replace(slots_token, render_scene_slots(manifest))
        .replace("__VIDEO_TITLE__", html.escape(str(manifest["title"])))
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="读取多幕 VideoSpec，生成场景 JSON 与 HyperFrames 总时间轴。"
    )
    parser.add_argument("input", type=Path, help="VideoSpec Markdown 路径")
    parser.add_argument("data_output", type=Path, help="场景 JSON 输出路径")
    parser.add_argument("index_template", type=Path, help="总时间轴 HTML 模板")
    parser.add_argument("index_output", type=Path, help="生成的 index.html 路径")
    parser.add_argument("--limit", type=int, default=None, help="只选择前 N 幕")
    args = parser.parse_args()

    manifest = build_manifest(
        args.input.read_text(encoding="utf-8"),
        limit=args.limit,
    )
    args.data_output.parent.mkdir(parents=True, exist_ok=True)
    args.data_output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    index_html = render_index(
        args.index_template.read_text(encoding="utf-8"),
        manifest,
    )
    args.index_output.write_text(index_html, encoding="utf-8")
    print(
        f"已从 {args.input} 生成 {manifest['sceneCount']} 幕数据，"
        f"总时长 {format_seconds(manifest['totalDuration'])} 秒。"
    )


if __name__ == "__main__":
    main()
