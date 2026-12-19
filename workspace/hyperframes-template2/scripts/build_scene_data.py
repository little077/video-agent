from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


FIELD_PATTERN = re.compile(r"^- ([a-z_]+):\s*(.+)$", re.MULTILINE)
SCENE_PATTERN = re.compile(
    r"^### (?P<heading>scene-\d+)\s*$\n(?P<body>.*?)(?=^### scene-\d+\s*$|\Z)",
    re.MULTILINE | re.DOTALL,
)


def split_text_elements(value: str) -> list[str]:
    """将 VideoSpec 中的文本元素拆成可以绑定到模板的标题和说明。"""
    return [part.strip() for part in re.split(r"[、，,/]", value) if part.strip()]


def parse_duration(value: str) -> float:
    match = re.fullmatch(r"(?P<seconds>\d+(?:\.\d+)?)s", value.strip())
    if match is None:
        raise ValueError(f"场景时长必须使用秒并以 s 结尾：{value}")

    duration = float(match.group("seconds"))
    if not 2 <= duration <= 12:
        raise ValueError(f"场景时长必须在 2～12 秒之间：{duration}")
    return duration


def build_scene_data(video_spec: str) -> dict[str, str | float]:
    scene_match = SCENE_PATTERN.search(video_spec)
    if scene_match is None:
        raise ValueError("VideoSpec 中没有找到 scene-01 格式的场景。")

    fields = dict(FIELD_PATTERN.findall(scene_match.group("body")))
    required = {
        "scene_id",
        "narration",
        "visual_intent",
        "text_elements",
        "animation",
        "duration",
    }
    missing = sorted(required - fields.keys())
    if missing:
        raise ValueError("VideoSpec 第一幕缺少字段：" + "、".join(missing))

    scene_id = fields["scene_id"]
    if scene_id != scene_match.group("heading"):
        raise ValueError("场景标题与 scene_id 不一致。")

    text_elements = split_text_elements(fields["text_elements"])
    headline = text_elements[0] if text_elements else fields["narration"]
    subtitle = " · ".join(text_elements[1:]) if len(text_elements) > 1 else fields["narration"]

    return {
        "sceneLabel": scene_id.replace("scene-", "SCENE "),
        "headline": headline,
        "subtitle": subtitle,
        "narration": fields["narration"],
        "visualIntent": fields["visual_intent"],
        "animationHint": fields["animation"],
        "sceneDuration": parse_duration(fields["duration"]),
        "background": "#07111f",
        "surface": "#12243b",
        "surfaceStrong": "#173553",
        "foreground": "#f5f7fa",
        "muted": "#9fb1c7",
        "accent": "#65e6c4",
        "accentWarm": "#ffcc66",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="读取 VideoSpec 第一幕，生成 HyperFrames 模板变量。"
    )
    parser.add_argument("input", type=Path, help="VideoSpec Markdown 路径")
    parser.add_argument("output", type=Path, help="输出的 JSON 路径")
    args = parser.parse_args()

    scene_data = build_scene_data(args.input.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(scene_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"已生成模板变量：{args.output}")


if __name__ == "__main__":
    main()
