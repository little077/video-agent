# BaseModel：Pydantic 的数据模型基类，继承它才能用"类属性 + 类型注解"的写法声明字段
# Field：给字段补元信息，这里只用到一个参数 description —— 它会进 JSON Schema 交给模型，
# 模型就是靠这句话判断该往这个字段里填什么
from pydantic import BaseModel, Field


class WordCount(BaseModel):
    """统计结果的固定结构：统计的是哪个词，出现了几次。"""

    # min_length=1：空字符串是非法值，写进 schema 的 minLength；模型漏填会被校验退回重填
    word: str = Field(min_length=1, description="要统计的那个字或词，例如“灯”")
    # ge=0：大于等于 0。次数不可能是负数，这条会写进 schema 的 minimum
    count: int = Field(ge=0, description="该字或词在全文出现的次数，必须取自 count_word 的返回结果")
