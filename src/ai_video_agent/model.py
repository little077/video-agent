# init_chat_model 是 LangChain 的统一入口：按模型名自动选对应厂商的实现（claude 开头的会走 Anthropic）
from langchain.chat_models import init_chat_model
# 相对导入：开头的 "." 表示“当前这个包”，即 ai_video_agent 自己；写 from config import 在包被导入时会找不到模块
from .config import load_anthropic_config


def create_model():
    # 读取并校验配置：key 缺失或为空时在这一步就报错，不会拖到调 API 才失败
    setting = load_anthropic_config()
    # 键名要和 init_chat_model 的参数名对齐（model_provider / api_key / model / base_url）
    # model_provider 必须显式写：库只会按模型名前缀猜厂商（claude-* 猜 anthropic），
    # 而我们的模型名是网关自定义的，猜不出来就会去装别的厂商包
    model_config = {"model_provider": "anthropic",
                    "api_key": setting.api_key,
                    "model": setting.model,
                    "base_url": setting.base_url}
    # 没配 base_url 就用官方地址兜底；注意结尾不要带 /v1，SDK 会自己拼成 {base_url}/v1/messages
    if(setting.base_url is None):
        model_config["base_url"] = "https://api.anthropic.com"
    # ** 是字典解包，等价于 init_chat_model(api_key=..., model=..., base_url=...)
    return init_chat_model(**model_config)
