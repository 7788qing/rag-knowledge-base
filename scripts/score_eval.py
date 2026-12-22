import json
from pathlib import Path
from collections import Counter

path = Path("E:/Codex/outputs/rag-eval/result_20261222_203436.jsonl")

def score(row):
    if row["error"] is not None:
        return "请求失败"

    text = "".join(row["answer"].split()).replace("*", "")

    if row["should_refuse"]:
        if "资料中没有相关信息" in text:
            return "拒答命中"
        return "待复核"
    rules = {
        "Q001": ("生日当月", "200元"),
        "Q002": ("口头提醒", "不计扣薪"),
        "Q005": ("生日当月", "200元", "并非500元"),
    }

    words = rules.get(row["id"])

    if not words or not all(word in text for word in words):
        return "待复核"

    if not any(
        c["doc_name"] == row["expected_source"]
        for c in row["citations"]
    ):
        return "来源待复核"

    return "答案和来源命中"
results = []
times = []

with path.open(encoding="utf-8") as f:
    for line in f:
        if not line.strip():
            continue

        row = json.loads(line)
        result = score(row)

        results.append(result)

        if row["error"] is None:
            times.append(row["elapsed_ms"])

        print(row["id"], result)

counts = Counter(results)

total = len(results)

matched = counts["答案和来源命中"] + counts["拒答命中"]

review = counts["待复核"] + counts["来源待复核"]

avg_time = sum(times) / len(times) if times else None
match_rate = matched / total * 100 if total > 0 else None

print("\n========== RAG 评测报告 ==========")

print(f"评测总数：{total}")
print(f"接口调用成功：{total - counts['请求失败']}")
print(f"接口调用失败：{counts['请求失败']}")
print(f"答案和来源命中：{counts['答案和来源命中']}")
print(f"拒答命中：{counts['拒答命中']}")
print(f"待人工复核：{review}")

if avg_time is not None:
    print(f"平均响应耗时：{avg_time:.2f} ms")

if match_rate is not None:
    print(f"规则命中率：{match_rate:.2f}%")

print("==================================")