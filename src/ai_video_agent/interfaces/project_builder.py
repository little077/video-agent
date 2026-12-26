import argparse

from ai_video_agent.agents.video_project_agent import generate_video_project


def main() -> None:
    """命令行入口：指定 run_id，运行视频工程生成并打印摘要与工具调用记录。"""

    # 按 run_id 隔离目录后，单独跑工程生成必须指明要操作哪一次运行的目录
    parser = argparse.ArgumentParser(
        prog="generate-video-project",
        description="指定 run_id，运行视频工程生成并验收。",
    )
    parser.add_argument(
        "--run-id",
        required=True,
        help="本次运行的 run_id（对应 var/runs/<run_id>/）",
    )
    args = parser.parse_args()

    summary, tool_records = generate_video_project({"run_id": args.run_id})  # pyright: ignore[reportArgumentType]
    print(f"工程路径：{summary.project_path}")
    print(f"场景：{'、'.join(summary.scene_ids)}")
    print(f"总时长：{summary.duration_seconds} 秒")
    print(f"工具调用 {len(tool_records)} 次：")
    for record in tool_records:
        print(record)
