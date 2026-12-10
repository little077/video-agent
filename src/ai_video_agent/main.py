# create_agent：LangChain 1.x 的 Agent 工厂，把“模型喊工具 -> 执行 -> 回传 -> 再问”这一圈循环包好了
from langchain.agents import create_agent

# 用户这一轮说的话
from langchain_core.messages import HumanMessage
# ValidationError：Pydantic 校验失败时抛的异常类型，catch 它才能拿到“哪个字段、为什么错”
from pydantic import ValidationError

# 观察型中间件：打印每次模型调用前后的消息数，不改请求也不改响应
from .middleware import log_model_call
# 同包导入：. 表示当前包 ai_video_agent，少了点会去 sys.path 顶层找，导入失败
from .model import create_model
# 最终交付物的固定结构：只有“统计哪个词”和“几次”两个字段；VideoRequest 是刚加的输入模型
from .schema import VideoRequest, WordCount
from .tool import count_word, read_book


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
        "script": "一只小猫在月光下追着萤火虫跑。",
        "source": "default",
    }

    # 构造 VideoRequest 的瞬间就会跑 schema 校验：类型、长度、source 取值、clean_text 去空判空全在这时生效。
    # 校验不过会抛 ValidationError，这里统一拦住，给用户友好提示，而不是把整段异常栈糊到脸上
    try:
        request = VideoRequest(**user_input)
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

    print(f"已通过校验：source={request.source}，脚本长度={len(request.script)}")

    # 第一步：建 Agent。五个参数就是全部配置：
    # model=模型，tools=工具清单（模型能看到 name/description/参数），system_prompt=人设与规矩，
    # middleware=每次调模型前后插一刀的钩子，response_format=最终输出的固定结构
    agent = create_agent(
        model=create_model(),
        tools=[read_book, count_word],
        system_prompt=SYSTEM_PROMPT,
        # 传实例列表，不是类：create_agent 会按顺序包在模型调用外面（写多个就是洋葱圈，先写的在外层）
        middleware=[log_model_call],
        # 传 Pydantic 类即可，不必手写 JSON Schema：库里会把 WordCount 变成一份 schema
        # 交给模型。模型名不在内置能力表里（deepseek-v4.1-flash-1017 走兼容网关），
        # 会自动降级成“把 schema 伪装成一个工具调用”的 ToolStrategy，兼容性最好。
        # 模型填完之后，Agent 把 JSON 解析成 WordCount 实例，放进 state 的 structured_response。
        response_format=WordCount,
    )

    # 第二步：一句话丢进去。注意入参是 {"messages": [...]}，不是裸字符串。
    # 小说只是这一次的输入数据，写在任务指令里（不是写进工具/提示词的身份里）；
    # 明确点名 read_book 读正文、count_word 拿数字，让模型稳定走“先读后统计”这条路
    result = agent.invoke(
        {"messages": [HumanMessage(content="先用 read_book 读取《最后一盏灯》全文，再用 count_word 统计「灯」字出现了几次，次数以工具返回为准。")]}
    )

    # 第三步：返回的是整个 state。messages 里存着全部历史（含工具调用记录），
    # 只把角色链打出来，就能看清“模型喊工具 -> 执行 -> 回传 -> 再喊结构化输出”这一圈
    print("消息链：" + " -> ".join(message.type for message in result["messages"]))

    # 结构化输出不在 messages 里，而是单独放在 structured_response 这个 key 下。
    # 它已经是 WordCount 实例，不是 dict：字段名写错会直接 AttributeError，类型也不对会校验失败
    counts: WordCount = result["structured_response"]
    print(f"「{counts.word}」出现了 {counts.count} 次")
