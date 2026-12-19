# init_chat_model 是 LangChain 的统一入口：按模型名自动选对应厂商的实现（claude 开头的会走 Anthropic）
from langchain.chat_models import init_chat_model
# 配置在 config 包，模型适配器在 infrastructure 包，跨包一律用绝对导入
from ai_video_agent.config.settings import load_anthropic_config


def create_model():
    # 读取并校验配置：key 缺失或为空时在这一步就报错，不会拖到调 API 才失败
    setting = load_anthropic_config()
    # 参数名要和 init_chat_model 对齐（model_provider / api_key / model / base_url）
    # model_provider 必须显式写：库只会按模型名前缀猜厂商（claude-* 猜 anthropic），
    # 而我们的模型名是网关自定义的，猜不出来就会去装别的厂商包
    # 没配 base_url 就用官方地址兜底；注意结尾不要带 /v1，SDK 会自己拼成 {base_url}/v1/messages
    # 直接传关键字参数而不是先塞 dict 再 ** 解包：字面量 dict 会被推断成 dict[str, str | None]，类型检查器无法匹配重载
    return init_chat_model(
        model=setting.model,
        model_provider="anthropic",
        api_key=setting.api_key,
        base_url=setting.base_url or "https://api.anthropic.com",
        # 思考型模型内部推理会占用输出额度，默认 4096 会被 thinking 耗尽导致截断
        max_tokens=16384,
    )
