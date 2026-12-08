# wrap_model_call：LangChain 1.x 的中间件装饰器，专门包住「调用模型」这一步：
# 在真正请求模型前后各插入一段自己的代码，模型请求本身仍由 handler 发出
from langchain.agents.middleware import wrap_model_call


# 观察型中间件：只看不动。request 是这次要发给模型的全部信息（message 列表、工具、system prompt 等），
# handler(request) 才是真正打 API 的那一下；返回值必须原样交回去，否则就等于改掉了 Agent 的流程
@wrap_model_call
def log_model_call(request, handler):
    """打印每次模型调用前后的消息数，不修改请求和响应。"""
    # request.messages 就是即将发给模型的消息列表；
    # system_prompt 不在这里，它单独放在 request.system_message 里，由底层拼到最前面
    print(f"[模型调用] 即将调用模型，当前消息数：{len(request.messages)}")

    # 到这一行才真的发出请求。这里不写 try/except：异常继续往上抛，Agent 才能按原有逻辑报错
    response = handler(request)

    # response.result 是模型这一轮返回的消息列表，通常只有 1 条 AIMessage；
    # 走 ToolStrategy 做结构化输出时，还会多带 1 条 ToolMessage
    print(f"[模型调用] 调用完成，返回消息数：{len(response.result)}")

    # 原样返回：不重新组装 ModelResponse、不改 content，请求和响应都不被改动
    return response
