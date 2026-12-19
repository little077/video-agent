from ai_video_agent.agents.video_project_agent import generate_video_project


def main() -> None:
    """命令行入口：运行视频工程生成并打印摘要与工具调用记录。"""

    summary, tool_records = generate_video_project({})  # pyright: ignore[reportArgumentType]
    print(f"工程路径：{summary.project_path}")
    print(f"场景：{'、'.join(summary.scene_ids)}")
    print(f"总时长：{summary.duration_seconds} 秒")
    print(f"工具调用 {len(tool_records)} 次：")
    for record in tool_records:
        print(record)
