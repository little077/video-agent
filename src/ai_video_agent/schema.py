# BaseModel：Pydantic 的数据模型基类，继承它才能用"类属性 + 类型注解"的写法声明字段
# Field：给字段补元信息，这里只用到一个参数 description —— 它会进 JSON Schema 交给模型，
# 模型就是靠这句话判断该往这个字段里填什么
# field_validator：Pydantic v2 的字段校验器装饰器，用它把一个方法注册成"某个字段每次赋值都要过一遍的检查"
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class WordCount(BaseModel):
    """统计结果的固定结构：统计的是哪个词，出现了几次。"""

    # min_length=1：空字符串是非法值，写进 schema 的 minLength；模型漏填会被校验退回重填
    word: str = Field(min_length=1, description="要统计的那个字或词，例如“灯”")
    # ge=0：大于等于 0。次数不可能是负数，这条会写进 schema 的 minimum
    count: int = Field(ge=0, description="该字或词在全文出现的次数，必须取自 count_word 的返回结果")


class VideoRequest(BaseModel):
    """视频生成请求：脚本内容 + 视频设计来源。"""

    # min_length / max_length 会写进 schema 的 minLength / maxLength，超长超短都会被校验退回
    script: str = Field(
        min_length=1,
        max_length=20000,
        description="视频脚本内容",
    )
    # Literal 限定只能取这两个值，default 表示默认设计，custom 表示自定义；默认走 default
    source: Literal["default", "custom"] = Field(
        default="default",
        description="视频设计来源，default 表示默认设计，custom 表示自定义",
    )
    # ===== 下面两个装饰器叠加，是在把 clean_text 注册成 script 字段的「自动校验器」=====
    #
    # ① @field_validator("script")
    #    作用：告诉 Pydantic「以后每次构造 VideoRequest 时（不管是 VideoRequest(script=...)
    #    还是从 dict/JSON 解析），都要把 script 的值先丢进下面这个方法跑一遍」。
    #    返回什么，字段就被赋成什么；方法里 raise ValueError，Pydantic 会把它包成
    #    ValidationError 抛出，整个构造直接失败。
    #    为什么非加它不可：光靠 Field(min_length=1) 挡不住「全是空格」的脚本——
    #    "   " 的长度是 3，不算 0，能混过 min_length 校验。加上这个校验器后，
    #    先 strip 成 "" 再判空，空白脚本才会被真正拒绝。
    #
    # ② @classmethod
    #    作用：把下面的方法变成「绑到类上」而不是「绑到实例上」的方法，第一个参数是 cls（类本身）
    #    而不是 self。Pydantic v2 要求字段校验器必须是 classmethod 这种形态，
    #    它内部调校验器时不需要先有实例。顺带好处：可以不经实例直接调用
    #    VideoRequest.clean_text("  x  ")，当作普通工具函数用。
    #
    # 顺序不能反：Python 装饰器是「从下往上」依次套用——
    #    先 @classmethod 把函数变成类方法，再 @field_validator 把它登记为校验器。
    #    所以 @field_validator 必须在最上面，@classmethod 紧贴 def 上面。
    @field_validator("script")
    @classmethod
    def clean_text(cls, value: str) -> str:
        """去除字符串首尾空白；若去空后为空字符串则拒绝。

        在构造 VideoRequest 时，Pydantic 会自动把 script 的值传进这里；
        必须返回「处理后的值」（这里是 strip 后的字符串），否则字段拿到的是 None。
        空串抛 ValueError → Pydantic 转成 ValidationError。

        另外它也是个普通类方法，可直接调用：VideoRequest.clean_text("  x  ") → "x"。
        """
        stripped = value.strip()
        if not stripped:
            raise ValueError("文本内容不能为空")
        return stripped
