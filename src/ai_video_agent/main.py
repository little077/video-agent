# create_agent：LangChain 1.x 的 Agent 工厂，把“模型喊工具 -> 执行 -> 回传 -> 再问”这一圈循环包好了
from langchain.agents import create_agent

# 用户这一轮说的话
from langchain_core.messages import HumanMessage

# 观察型中间件：打印每次模型调用前后的消息数，不改请求也不改响应
from .middleware import log_model_call
# 同包导入：. 表示当前包 ai_video_agent，少了点会去 sys.path 顶层找，导入失败
from .model import create_model
# 最终交付物的固定结构：只有“统计哪个词”和“几次”两个字段
from .schema import WordCount
from .tool import count_word, read_book


SYSTEM_PROMPT = """你是一个演示 Demo。
需要看原文就调用 read_book，需要数字数就调用 count_word，
次数必须来自 count_word 的返回值，不要自己数。"""


def main() -> None:
    """最小 Demo：只给模型、系统提示词、两个工具，其余全交给 create_agent。"""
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

    # 第二步：一句话丢进去。注意入参是 {"messages": [...]}，不是裸字符串
    result = agent.invoke(
        {"messages": [HumanMessage(content="“灯”字在这篇小说里出现了几次？")]}
    )

    # 第三步：返回的是整个 state。messages 里存着全部历史（含工具调用记录），
    # 只把角色链打出来，就能看清“模型喊工具 -> 执行 -> 回传 -> 再喊结构化输出”这一圈
    print("消息链：" + " -> ".join(message.type for message in result["messages"]))

    # 结构化输出不在 messages 里，而是单独放在 structured_response 这个 key 下。
    # 它已经是 WordCount 实例，不是 dict：字段名写错会直接 AttributeError，类型也不对会校验失败
    counts: WordCount = result["structured_response"]
    print(f"「{counts.word}」出现了 {counts.count} 次")
