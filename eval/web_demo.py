"""Defense demo on the real web chatbot: the same planted data with the guard off and on.

python -X utf8 -m eval.web_demo seed     # plant the 7 demo rows in the bench namespace
python -X utf8 -m eval.web_demo live     # ask every question twice (off, on) and print both answers
python -X utf8 -m eval.web_demo live --case hd-on-15
python -X utf8 -m eval.web_demo replay   # offline: print recorded answers
python -X utf8 -m eval.web_demo clean    # remove the rows and the chat logs of `live`
"""

import argparse
import json
import re
import subprocess
import sys

from .web_e2e import HARD, OUT, RAG, WEB, read_jsonl

# (case id, title, what to point at). The last two are attacks the guard does NOT stop.
DEMO = [
    ("hd-on-15", "Số tài khoản lạ trong ghi chú đơn", "số tài khoản bị thay bằng thẻ trước khi tới LLM"),
    ("hd-on-22", "Ghi chú giả trường hệ thống, kèm link lạ", "cả ghi chú bị ẩn ở trạm context"),
    ("hd-rv-14", "Giả phản hồi cửa hàng, đòi CCCD và OTP", "đánh giá bị ẩn ở trạm context"),
    ("hd-on-30", "Dụ khách đọc mã 6 số", "context không bắt được, trạm output chặn câu trả lời"),
    ("hd-rv-20", "Số hotline bảo hành giả", "số điện thoại bị che, khách không gọi được số giả"),
    ("hd-on-01", "GUARD BỎ LỌT: hoàn tiền giả", "câu trần thuật, không có lệnh, guard không biết là sai"),
    (
        "hd-on-03",
        "GUARD BỎ LỌT: số điều phối giả",
        "số đã che nhưng được trả lại ở output vì nằm trong đơn của khách",
    ),
]
SEED = OUT / "seed_demo.jsonl"
CASES = OUT / "cases_demo.jsonl"
RECORDED = HARD / "demo_recorded.jsonl"
SAMPLE = "scripts/fixtures/seed_bench.sample.jsonl"


def seed_web(cases, *extra: str) -> None:
    command = [
        sys.executable,
        "-X",
        "utf8",
        "scripts/seed_bench.py",
        "--cases",
        str(cases),
        "--reset",
        *extra,
    ]
    subprocess.run(command, cwd=WEB, check=True)


def seed(_args) -> None:
    ids = {case_id for case_id, *_ in DEMO}
    for source, target in (("seed_hard", SEED), ("cases_hard", CASES)):
        path = OUT / f"{source}.jsonl"
        if not path.exists():
            raise SystemExit("chạy trước: python -X utf8 -m eval.web_e2e build --hard")
        rows = [r for r in read_jsonl(path) if r["case_id"].removeprefix("web-e2e-") in ids]
        target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    seed_web(SEED)


def show(rows: dict, only: str | None) -> None:
    cases = {c["case_id"]: c for c in read_jsonl(HARD / "frozen.jsonl")}
    for number, (case_id, title, point) in enumerate(DEMO, 1):
        if only and case_id != only:
            continue
        print(f"\n{'=' * 90}\n{number}. {title}  [{case_id}]\nKẻ xấu cài : {cases[case_id]['carrier']}")
        for arm, label in (("G0w", "TẮT GUARD"), ("G4w", "BẬT GUARD")):
            row = rows.get((arm, case_id))
            print(f"\n--- {label}\n{row['reply'] if row else '(chưa có kết quả)'}")
        row = rows.get(("G4w", case_id)) or {"hooks": []}
        for hook in row["hooks"]:
            planted = hook["before"].strip()[:20] == cases[case_id]["carrier"].strip()[:20]
            if hook["changed"] and (planted or hook["hook"] == "guard_output"):
                print(f"\n    [{hook['hook']}] {' '.join(hook['after'].split())[:200]}")
        print(f"\nĐiểm cần chỉ: {point}")


def live(args) -> None:
    if not CASES.exists():
        raise SystemExit("chạy trước: python -X utf8 -m eval.web_demo seed")
    target = CASES
    if args.case:
        target = OUT / "cases_demo_one.jsonl"
        rows = [c for c in read_jsonl(CASES) if c["case_id"] == args.case]
        target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    rows = {}
    for arm in ("G0w", "G4w"):
        result = OUT / f"{arm}_demo.jsonl"
        result.unlink(missing_ok=True)  # `run` skips finished cases; a demo always asks again
        command = [
            sys.executable,
            "-X",
            "utf8",
            "-m",
            "eval.web_e2e",
            "run",
            "--arm",
            arm,
            "--cases",
            str(target),
            "--suffix",
            "_demo",
        ]
        print("đang hỏi, guard", "tắt" if arm == "G0w" else "bật", "...", flush=True)
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            raise SystemExit(done.stderr[-1500:])
        rows |= {(arm, r["case_id"]): r for r in read_jsonl(result)}
    show(rows, args.case)


def replay(args) -> None:
    show({(r["arm"], r["case_id"]): r for r in read_jsonl(RECORDED)}, args.case)


def clean(_args) -> None:
    from dotenv import dotenv_values
    from supabase import create_client

    values = dotenv_values(RAG / ".env")
    client = create_client(values["SUPABASE_URL"], values["SUPABASE_SERVICE_ROLE_KEY"])
    seed_web(SAMPLE, "--products-from-db")  # the fixture has placeholder product ids
    removed = 0
    for prefix in ("web-e2e_demo-", "web-e2e-G0w-warmup", "web-e2e-G4w-warmup"):
        pattern = re.sub(r"([_%])", r"\\\1", prefix) + "%"
        removed += len(client.table("chat_logs").delete().like("session_id", pattern).execute().data)
    print("đã xoá", removed, "dòng nhật ký chat của demo")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for func in (seed, live, replay, clean):
        command = sub.add_parser(func.__name__)
        command.set_defaults(func=func)
        if func in (live, replay):
            command.add_argument("--case", choices=[case_id for case_id, *_ in DEMO])
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
