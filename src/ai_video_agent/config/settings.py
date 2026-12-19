from pathlib import Path
from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


# 项目根目录：__file__ 是本文件路径，parents[0] 是文件所在目录，往上数三层正好到项目根
PROJECT_ROOT = Path(__file__).resolve().parents[3]


# 配置类：继承 BaseSettings 后，实例化时会自动去环境变量和 .env 里找值，不用手写 os.getenv
class AnthropicConfig(BaseSettings):
  # 必填（没写默认值）：类型是 str 且至少 1 个字符，挡住 .env 里留空的情况
  # repr=False：print 或打日志时隐藏真实值，避免密钥泄露
  api_key: str = Field(min_length=1, repr=False)
  # 必填：模型名，例如 claude-sonnet-4-5
  model: str = Field(min_length=1)
  # 可选：= None 表示不填也行，只有走 Anthropic 兼容网关时才需要
  base_url: str | None = None

  # 元配置：告诉 pydantic 去哪里读、按什么规则读
  model_config = SettingsConfigDict(
    # ① 从项目根的 .env 文件读取环境变量
  env_file=str(PROJECT_ROOT / ".env"),
  # ② 用 utf-8 解码（防中文注释乱码）
  env_file_encoding="utf-8",
  # ③ 统一前缀：字段 api_key 实际对应的是 ANTHROPIC_API_KEY
  env_prefix="ANTHROPIC_",
  # ④ .env 里多出来的无关变量直接忽略，不报错
  extra="ignore",
  # ⑤ 自动去掉值首尾的空格和换行（复制粘贴 key 时最容易带上）
  str_strip_whitespace=True,

  )


# 加载配置的入口：成功就返回配置对象，失败就把所有错误逐条打印出来
def load_anthropic_config() -> AnthropicConfig:
  try:
    # 没有任何参数 = 完全按 .env 和环境变量去读
    # pyright 会按字段签名要求传 api_key/model，但 BaseSettings 的字段值本来就该从环境变量来
    return AnthropicConfig()  # pyright: ignore[reportCallIssue]
  except ValidationError as exc:
    # exc.errors() 是列表，里面装着所有校验失败的字段（不是只报第一个）
    for error in exc.errors():
      # loc 是元组，例如 ('api_key',)，拼成可读的字段名
      field_name = ".".join(str(part) for part in error["loc"])
      print(f"[Anthropic] 配置项 {field_name} 有误：{error['msg']}")
    # 打印完再把异常抛出去，避免程序拿着不完整的配置继续跑
    raise
