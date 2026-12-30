"""最小的 Agent Server 客户端：提交视频工作流，在设计选择中断处恢复原线程直到终态。

用法（先在另一个终端启动服务：uv run langgraph dev）：
    uv run python -m ai_video_agent.interfaces.api_client
    uv run python -m ai_video_agent.interfaces.api_client --design-source custom --design-file data/custom-design-example.md
"""

import argparse
from pathlib import Path

import httpx
from langgraph_sdk import get_sync_client
from pydantic import ValidationError

from ai_video_agent.config.settings import PROJECT_ROOT, load_agent_server_settings
from ai_video_agent.domain.design_choice import DesignChoiceResponse
from ai_video_agent.domain.schema import VideoWorkFlowInput

# 默认口播稿：直接用仓库里现成的测试文本
DEFAULT_SCRIPT_FILE = PROJECT_ROOT / "docs" / "test" / "最后一盏灯.txt"


def _print_validation_errors(exc: ValidationError) -> None:
    for err in exc.errors():
        field = ".".join(str(part) for part in err["loc"])
        print(f"  - 字段 {field}：{err['msg']}")


def _stream_updates(client, thread_id: str, assistant_id: str, **kwargs) -> None:
    """消费一次运行：updates 模式下每个节点跑完都会推一条 {"节点名": 该节点写回的增量}。"""
    for part in client.runs.stream(
        thread_id,
        assistant_id,
        stream_mode="updates",
        **kwargs,
    ):
        if part.event == "updates" and isinstance(part.data, dict):
            for node_name, update in part.data.items():
                print(f"[节点 {node_name}] 写回 {update}")
        elif part.event == "error":
            print(f"[运行出错] {part.data}")


def main() -> None:
    """命令行入口：读取口播稿与设计选择 -> 建线程 -> 运行到中断 -> 恢复 -> 打印最终状态。"""

    # 服务地址 / 图名 / 超时都从 AGENT_SERVER_* 环境变量或 .env 读，不在代码里写死
    try:
        settings = load_agent_server_settings()
    except RuntimeError as error:
        print(error)
        raise SystemExit(1) from None

    parser = argparse.ArgumentParser(
        prog="api-client",
        description="通过 Agent Server 提交一次视频工作流运行，并在设计选择中断处恢复。",
    )
    parser.add_argument(
        "--url",
        default=settings.url,
        help="Agent Server 地址（默认读 AGENT_SERVER_URL）",
    )
    parser.add_argument(
        "--script-file",
        default=str(DEFAULT_SCRIPT_FILE),
        help="口播稿文本文件路径",
    )
    parser.add_argument(
        "--design-source",
        choices=("default", "custom"),
        default="default",
        help="设计来源：default 默认设计，custom 自定义覆盖",
    )
    parser.add_argument(
        "--design-file",
        type=Path,
        help="自定义设计覆盖 Markdown 文件，--design-source custom 时必填",
    )
    args = parser.parse_args()

    # 1. 用公开输入契约（VideoWorkFlowInput）校验要提交的内容：
    #    script 不能为空白、长度有上限，多传的字段会被 extra="forbid" 拒绝
    try:
        payload = VideoWorkFlowInput(
            script=Path(args.script_file).read_text(encoding="utf-8"),
        )
    except ValidationError as exc:
        print("输入验证失败")
        _print_validation_errors(exc)
        raise SystemExit(1) from None
    except OSError as exc:
        print(f"读取口播稿失败：{exc}")
        raise SystemExit(1) from None

    # 2. 设计选择答案也要先过协议校验：白名单字段、颜色格式、长度上限
    try:
        design_markdown = (
            args.design_file.read_text(encoding="utf-8") if args.design_file else None
        )
        choice = DesignChoiceResponse(
            design_source=args.design_source,
            design_markdown=design_markdown,
        )
    except ValidationError as exc:
        print("设计选择验证失败")
        _print_validation_errors(exc)
        raise SystemExit(1) from None
    except OSError as exc:
        print(f"读取自定义设计文件失败：{exc}")
        raise SystemExit(1) from None

    print("输入校验通过")
    print(f"  口播稿字符数：{len(payload.script)}")
    print(f"  设计来源：{choice.design_source}")

    # 3. 连接服务，找到设置里指定图对应的 assistant（dev 模式启动时会自动创建）
    client = get_sync_client(url=args.url, timeout=settings.timeout_seconds)
    try:
        assistants = client.assistants.search(graph_id=settings.graph_id)
    except httpx.ConnectError:
        print(f"连接不上 Agent Server（{args.url}），请先启动：uv run langgraph dev")
        raise SystemExit(1) from None

    if not assistants:
        print(
            f"服务上没有找到图 {settings.graph_id} 对应的 assistant，"
            "请确认 langgraph.json 配置无误"
        )
        raise SystemExit(1)

    assistant_id = str(assistants[0]["assistant_id"])
    print(f"已连接 Agent Server：{args.url}（assistant={assistant_id}）")

    # 4. 每次运行开一个新线程：线程里保存这次运行的完整状态，事后还能按 thread_id 查
    thread = client.threads.create()
    thread_id = str(thread["thread_id"])
    print(f"已创建线程：{thread_id}")

    # 5. 第一次运行：跑到 user_choice 的 interrupt 处停下
    print("\n=== 开始运行工作流 ===")
    _stream_updates(client, thread_id, assistant_id, input=payload.model_dump())
    state = client.threads.get_state(thread_id)["values"]

    # 6. 中断时在同一个线程上用 Command(resume=...) 恢复，把设计选择答案交回 user_choice
    if state.get("stage") == "WAITING_FOR_DESIGN":
        print(f"\n=== 工作流停在设计选择，提交 {choice.design_source} 恢复 ===")
        _stream_updates(
            client,
            thread_id,
            assistant_id,
            command={"resume": choice.model_dump(exclude_none=True)},
        )
        state = client.threads.get_state(thread_id)["values"]

    # 7. 运行结束后从线程状态里取最终结果（和本地 main.py 的打印格式保持一致）
    final_state = state
    print("\n=== 最终状态 ===")
    print(f"  run_id：{final_state.get('run_id')}")
    print(f"  stage：{final_state.get('stage')}")
    print(f"  口播稿字符数：{len(str(final_state.get('script', '')))}")
    print(f"  设计来源：{final_state.get('design_source')}")
    print(f"  脚本路径：{final_state.get('script_path')}")
    print(f"  设计规范路径：{final_state.get('design_path')}")
    print(f"  状态路径：{final_state.get('project_state_path')}")
    print(f"  视频规格路径：{final_state.get('video_spec_path')}")
    print(f"  工程路径：{final_state.get('project_path')}")
    print(f"  输出路径：{final_state.get('output_path')}")
    if final_state.get("errors"):
        print(f"  错误：{final_state['errors']}")


if __name__ == "__main__":
    main()
