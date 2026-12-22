import httpx
import json
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parents[1]

DATASET_PATH = BASE_DIR / "evals" / "question.jsonl"
API_URL = "http://127.0.0.1:8001/api/ask"
RESULT_DIR = Path("E:/Codex/outputs/rag-eval")

def load_questions() -> list[dict]:
    questions = []

    with DATASET_PATH.open("r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            question = json.loads(line)
            questions.append(question)

    return questions


def ask_question(question: str) -> dict:
    response = httpx.post(
        API_URL,
        json={"question": question},
        timeout=60.0,
    )

    response.raise_for_status()

    return response.json()

def run_eval(questions, f):
    for item in questions:
        row = item.copy()

        try:
            result = ask_question(item["question"])

            row.update(result)
            row["error"] = None

        except httpx.HTTPStatusError as exc:
            row["error"] = f"HTTP {exc.response.status_code}"

        except (httpx.RequestError, ValueError) as exc:
            row["error"] = type(exc).__name__

        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()

        print(item["id"], row["error"] or "OK")

if __name__ == "__main__":
    questions = load_questions()

    RESULT_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    output_path = RESULT_DIR / f"result_{timestamp}.jsonl"

    print(f"开始评测，共 {len(questions)} 道题")

    with output_path.open("x", encoding="utf-8") as f:
        run_eval(questions, f)

    print(f"评测完成，结果保存在：{output_path}")
