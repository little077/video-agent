from pathlib import Path

from langchain_core.tools import tool

# 项目根目录：tool.py 在 src/ai_video_agent/ 下，往上数两层正好到项目根
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 小说原文在 docs/test/ 下；注意要带 docs 这一层，少一层就会 FileNotFoundError
BOOK_PATH = PROJECT_ROOT / "docs" / "test" / "最后一盏灯.txt"


# @tool 把普通函数包装成 StructuredTool 对象：
# 函数名 -> 模型看到的 name，docstring -> 模型看到的 description，类型注解 -> 参数 schema
# 所以 docstring 要写成“什么时候该用它”，这是模型判断是否调用的唯一依据
def _load_text() -> str:
    """把原文读出来；读不到就换成一句人话抛出去。"""
    try:
        return BOOK_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError as error:
        # 换成人话再抛；from error 把原始错误挂在 __cause__ 上，排错时根因不会丢
        raise RuntimeError(f"小说文件未找到: {BOOK_PATH}") from error


@tool
def read_book() -> str:
    """读取小说《最后一盏灯》的全文。

    当用户要求阅读、介绍或总结这本小说时，必须先调用本工具拿到原文，
    不允许凭记忆编造内容。
    """
    return _load_text()


@tool
def count_word(word: str) -> str:
    """统计某个字或词在小说《最后一盏灯》里出现的次数。

    当用户问“某个字/词出现了几次”时调用本工具。

    Args:
        word: 要统计的字或词，例如“灯”“老周”。
    """
    times = _load_text().count(word)
    return f"「{word}」在这篇小说里一共出现 {times} 次。"

