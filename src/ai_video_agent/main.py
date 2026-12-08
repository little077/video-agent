# create_agent：LangChain 1.x 的 Agent 工厂，把“模型喊工具 -> 执行 -> 回传 -> 再问”这一圈循环包好了
from langchain.agents import create_agent

# 用户这一轮说的话
from langchain_core.messages import HumanMessage

# 同包导入：. 表示当前包 ai_video_agent，少了点会去 sys.path 顶层找，导入失败
from .model import create_model
from .tool import count_word, read_book


SYSTEM_PROMPT = """你是一个演示 Demo。
需要看原文就调用 read_book，需要数字数或词频就调用 count_word，
拿到工具结果后用自己的话总结，再回答我。"""


def main() -> None:
    """最小 Demo：只给模型、系统提示词、两个工具，其余全交给 create_agent。"""
    # 第一步：建 Agent。三个参数就是全部配置：
    # model=模型，tools=工具清单（模型能看到 name/description/参数），system_prompt=人设与规矩
    agent = create_agent(
        model=create_model(),
        tools=[read_book, count_word],
        system_prompt=SYSTEM_PROMPT,
    )

    # 第二步：一句话丢进去。注意入参是 {"messages": [...]}，不是裸字符串
    result = agent.invoke(
        {"messages": [HumanMessage(content="“灯”字在这篇小说里出现了几次？顺便说说这本书讲了什么。")]}
    )

    # 第三步：返回的是整个 state，messages 里存着全部历史（含工具调用记录），
    # 取最后一条就是模型的最终回复；.text 只抽文本块，不要 print 整个对象
    print(result["messages"][-1].text)
