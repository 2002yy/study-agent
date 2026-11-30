"""Classify a mid-run steering message before it is stored.

Only the retired deep executor consumed steering, so this is now a validator
for old runs: unsupported semantics are refused instead of acknowledged.
"""

from __future__ import annotations

import re

def steering_intent(content: str) -> dict[str, str]:
    if re.search(
        r"只[看用查].*官方|仅.*官方|official.only|别再搜|不要搜", content, re.I
    ):
        raise ValueError("来源限制尚未接入当前执行器，请停止后按新范围提问或排队下一轮")
    if re.search(r"python|代码|脚本", content, re.I):
        # Arbitrary code execution stays closed; only the bounded compute tools
        # run, and only through the isolated executor.
        raise ValueError("当前不支持提交可执行代码；如需计算请给出参数并说“按新配置重算”")
    if re.search(r"重新计算|重算|重新画|重画|recompute", content, re.I):
        # A recompute is now a legal supplement target: it supersedes prior
        # results and lets the bounded compute decision run again.
        return {"kind": "recompute"}
    if re.search(r"先放下|换个问题|换一个|停止研究|取消研究|回答完再", content):
        raise ValueError("请使用停止或排队下一轮，任务替换不属于增量转向")
    if re.search(r"解释.*简单|简短一点|简洁一点|少写一点", content):
        raise ValueError("措辞调整不属于检索目标，请排队为下一轮回答要求")
    match = re.search(
        r"不是\s*([^，,；;。]+?)[，,；;\s]*(?:而)?是\s*([^，,；;。]+)", content
    )
    if not match:
        match = re.search(r"not\s+(.+?)\s+but\s+(.+)", content, re.I)
    if match:
        return {"kind": "correction", "old": match[1].strip(), "new": match[2].strip()}
    reversed_match = re.search(
        r"(?:刚才|应该)?是\s*([^，,；;。]+?)[，,；;\s]+不是\s*([^，,；;。]+)", content
    )
    if reversed_match:
        return {
            "kind": "correction",
            "old": reversed_match[2].strip(),
            "new": reversed_match[1].strip(),
        }
    if re.search(r"不是|改成|换成|instead.of|replace", content, re.I):
        raise ValueError("这条约束替换还不够明确，请写成“不是 X，是 Y”或排队下一轮")
    return {"kind": "addition"}
