# create_agent：LangChain 1.x 的 Agent 工厂，把“模型喊工具 -> 执行 -> 回传 -> 再问”这一圈循环包好了
from langchain.agents import create_agent

# 用户这一轮说的话
from langchain_core.messages import HumanMessage
# ValidationError：Pydantic 校验失败时抛的异常类型，catch 它才能拿到“哪个字段、为什么错”
from pydantic import ValidationError

# 观察型中间件：打印每次模型调用前后的消息数，不改请求也不改响应
from ai_video_agent.middleware import log_model_call
# 模型适配器在 infrastructure 包
from ai_video_agent.infrastructure.model import create_model
# 最终交付物的固定结构：只有“统计哪个词”和“几次”两个字段；VideoRequest 是刚加的输入模型
from ai_video_agent.domain.schema import VideoRequest, WordCount
from ai_video_agent.tool import count_word, read_book
# 本节把 main 从「Agent 调用」切到「工作流状态图」演示：
# build_demo_graph 返回 compile() 好的可执行图；create_initial_state 把校验过的 VideoRequest 转成 VideoState
from ai_video_agent.application.workflow import build_demo_graph, create_initial_state


SYSTEM_PROMPT = """你是一个通用 Demo，负责处理用户给出的文本类任务。

你可以调用以下通用工具：
- read_book：读取当前文档的正文内容。
- count_word：统计某个字或词在给定文本中出现的次数，是通用的字数统计工具，不针对任何特定文档。

规则：
1. 需要看内容时，先调用 read_book 拿到正文，不要凭记忆编造。
2. 只要涉及「某个字或词出现了几次」，必须调用 count_word 统计，
   次数一律以 count_word 的返回值为准，绝对不要自己数。
3. 最后把「是哪个字/词」和「出现几次」交代清楚，这两个值就是固定的输出结构（WordCount）。"""


def main() -> None:
    """最小 Demo：只给模型、系统提示词、两个工具，其余全交给 create_agent。"""
    # 固定配置：先写死一份“用户输入”，模拟用户已经填好了。
    # 以后接真实来源（命令行参数、接口请求体）时，只要替换这个 dict 即可。
    # 想验证失败分支：把 script 改成全是空格 / 超过 20000 字，或把 source 改成 default、custom 以外的值
    user_input = {
        "script": """复联5之后，杜姆把残破的宇宙拼成了斗界。
他穿白袍坐上王座，自称神君，麾下是一支雷神军团。
但不是所有人都会被改写：史蒂夫、金刚狼，还有从太空舱里醒来的另一个托尼。
战死的雷神从英灵殿归来，带着简、海姆达尔和奥丁，只打最后一战。
真正击败杜姆的不是拳头：洛基夺回世界树之心，富兰克林改写规则，旺达收走神格。
斗界碎成一条时间线，变种人一直存在，只有少数人记得旧世界。
杜姆变回普通人维克多，不记得自己当过神，只记得女儿的笑。
片尾，教室里的铅笔浮起来，哨兵的眼睛亮了。""",
        "source": "default",
    }

    # 构造 VideoRequest 的瞬间就会跑 schema 校验：类型、长度、source 取值、clean_text 去空判空全在这时生效。
    # 校验不过会抛 ValidationError，这里统一拦住，给用户友好提示，而不是把整段异常栈糊到脸上
    try:
        request = VideoRequest(**user_input)  # pyright: ignore[reportArgumentType]
    except ValidationError as exc:
        # 1. 先给一句人话结论
        print("输入验证失败")
        # 2. 再逐条打印“哪个字段、错在哪”。errors() 每项都有 loc（字段路径）和 msg（原因）
        for err in exc.errors():
            field = ".".join(str(part) for part in err["loc"])
            print(f"  - 字段 {field}：{err['msg']}")
        # 3. 以非 0 退出码结束程序（1=失败，0=成功）。用异常退出而不是 return，
        #    是因为 SystemExit 属于 BaseException，一路上的 except Exception 吞不掉它，能真正退出。
        #    from None 的本意是「不把上面那个 ValidationError 串进异常链」；对 SystemExit 而言
        #    程序退出时本就不打印回溯，所以这里它更偏习惯性写法，几乎看不出差别。
        raise SystemExit(1) from None

    print("输入校验通过")
    print(f"  口播稿字符数：{len(request.script)}")
    print(f"  设计来源：{request.source}")

    # 【本节停用：校验以下的 Agent 逻辑整段注释掉】想回到 Agent demo，去掉每行行首的 "# " 即可。
    # 这一节练的是「工作流状态图」，不再走 create_agent 那条模型循环。
    # agent = create_agent(
    #     model=create_model(),
    #     tools=[read_book, count_word],
    #     system_prompt=SYSTEM_PROMPT,
    #     middleware=[log_model_call],
    #     response_format=WordCount,
    # )
    # result = agent.invoke(
    #     {"messages": [HumanMessage(content="先用 read_book 读取《最后一盏灯》全文，再用 count_word 统计「灯」字出现了几次，次数以工具返回为准。")]}
    # )
    # print("消息链：" + " -> ".join(message.type for message in result["messages"]))
    # counts: WordCount = result["structured_response"]
    # print(f"「{counts.word}」出现了 {counts.count} 次")

    # ——— 本节新逻辑：直接拿工作流的图和初始状态来打印 ———
    # build_demo_graph() 内部已经 add_node + add_edge + compile()，返回的就是那张可执行图
    graph = build_demo_graph()

    # create_initial_state 要的是一个「已经过 Pydantic 校验」的 VideoRequest；
    # request 正是上面用固定口播稿构造并通过校验的那个对象，直接传进去换成初始状态
    init_state = create_initial_state(request)

    # ——— 打印初始化状态：关键字段逐行展开，方便和最终状态对比 ———
    print("\n=== 初始化状态 ===")
    print(f"  线程 ID：{init_state['thread_id']}")
    print(f"  stage：{init_state['stage']}")
    print(f"  口播稿字符数：{len(init_state['script'])}")
    print(f"  设计来源：{init_state['design_source']}")

    # ——— 真正跑一遍：graph.stream 每经过一个节点就 yield 一次，能看清整条运行流程 ———
    # 用 stream 而不是 invoke，是因为 invoke 只给你最后一个状态；stream 给的是「每一步谁跑了、改了啥」。
    # stream 默认是 updates 模式：每个事件形如 {"节点名": {该节点写回状态的增量}}，没改的字段不会出现在里面。
    print("\n=== 开始运行工作流 ===")
    print(f"[入口] stage={init_state['stage']}")
    current_state = init_state
    for event in graph.stream(init_state):
        for node_name, update in event.items():
            # 上游 FAILED 时有些节点直接 return {}（空增量），updates 模式下 update 会是 None，
            # 不能直接 ** 合并，先跳过并提示，避免把打印循环弄崩
            if not update:
                print(f"[节点 {node_name}] 没有写回任何增量（被跳过）")
                continue
            # 没写 reducer 的字段按「覆盖」合并：把该节点的增量叠到累计状态上，模拟框架内部的合并
            current_state = {**current_state, **update}
            print(f"[节点 {node_name}] 写回 {update} -> 累计 stage={current_state['stage']}")
    # ——— 最终状态：把流程跑完后的状态和各类落盘路径汇总打印 ———
    # 路径类字段为 None 表示对应阶段还没产出（教学版 render_demo 不真正出片，output_path 保持 None）
    print("\n=== 最终状态 ===")
    print(f"  stage：{current_state['stage']}")
    print(f"  线程 ID：{current_state['thread_id']}")
    print(f"  口播稿字符数：{len(str(current_state['script']))}")
    print(f"  设计来源：{current_state['design_source']}")
    print(f"  场景数量：{current_state.get('scene_count')}")
    print(f"  脚本路径：{current_state.get('script_path')}")
    print(f"  状态路径：{current_state.get('project_state_path')}")
    print(f"  视频规格路径：{current_state.get('video_spec_path')}")
    print(f"  工程路径：{current_state.get('project_path')}")
    print(f"  输出路径：{current_state.get('output_path')}")
    if current_state.get("errors"):
        print(f"  错误：{current_state['errors']}")
