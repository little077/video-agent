# 从同包的 model 模块导入工厂函数。开头的 "." 表示“当前包”（ai_video_agent），
# 少了这个点，Python 会去 sys.path 顶层找名为 model 的模块，导入就会失败
from .model import create_model


def main() -> None:
    """调用一次模型，验证模型配置和 LangChain 接入是否正确。"""
    try:
        # 第一步：造客户端。这一步会读 .env 并校验 api_key / model，缺了就立刻报错
        model = create_model()
        # 第二步：发一句话过去。聊天模型没有 __call__，必须用 .invoke() 发起一次调用
        reply = model.invoke("Hello, how are you?")
    except Exception as error:
        # 配置缺失、认证失败、网络不通都会落到这里：
        # 用 SystemExit 抛一句人话 + 非 0 退出码，脚本和 CI 都能识别为“失败”
        raise SystemExit(f"启动失败：{error}") from error

    # reply 是 AIMessage 对象，不能直接 print(reply)，那会打出一堆元数据；
    # 也不用 reply.content：开了 thinking 后它是“内容块列表”，连思考过程一起打出来。
    # .text 只抽 type="text" 的块，输出最干净
    print(reply.text)


