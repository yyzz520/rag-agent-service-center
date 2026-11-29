"""从模型输出里提取第一个合法 JSON 对象。

比 `re.search(r"\\{.*\\}")` 稳：不会从第一个 `{` 贪婪吃到最后一个 `}` 把多个 JSON/尾随文本
一起吞掉；遇到坏片段会继续找下一个 `{`。
"""
import json


def extract_json(text: str):
    if not isinstance(text, str):
        return None
    start = text.find("{")
    decoder = json.JSONDecoder()
    while start != -1:
        try:
            data, _ = decoder.raw_decode(text, start)
            return data
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
    return None
