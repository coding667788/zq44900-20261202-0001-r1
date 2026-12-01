"""命令行入口：对测试声明执行发布前隐私复核并生成报告与 JSON 裁决包。

用法（在工作区根目录）：
    python -B -m privacy_review.cli review fixtures/declaration.json \
        --out output/privacy_review_report.md \
        --json output/privacy_review_result.json
    python -B -m privacy_review.cli acceptance
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .acceptance import run_acceptance
from .engine import analyze_declaration
from .model import FixtureError, load_declaration
from .report import render_markdown


def _cmd_review(args: argparse.Namespace) -> int:
    try:
        decl = load_declaration(args.fixture)
    except FixtureError as exc:
        print(f"[声明校验失败] {exc}", file=sys.stderr)
        return 2

    review = analyze_declaration(decl)
    acceptance = run_acceptance() if args.acceptance else None

    md = render_markdown(decl, review, acceptance)
    out_md = Path(args.out)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md, encoding="utf-8")

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print("=" * 72)
    print(f"复核声明：{decl.declaration_id}（{review['n_groups']} 群体 / "
          f"{review['n_existing']} 既有约束 / {review['n_fields']} 候选字段）")
    print("-" * 72)
    for d in review["differential"]:
        full = d["full_verdict"]
        status = "安全" if full and not full["violated"] else (
            f"违规：{full['reason'] if full else '矛盾'}"
        )
        print(f"  {d['gid']} {d['name']:<16} 基线域 {d['baseline_domain']} "
              f"-> 全表域 {d['full_domain']}  [{status}]")
    print("-" * 72)
    print("最小联合见证：")
    for i, w in enumerate(review["minimal_witnesses"], start=1):
        hits = "；".join(f"{f['gid']}={f['domain']}" for f in w["findings"]) or "矛盾"
        print(f"  W{i} {tuple(w['seqs'])} [{w['type']}] {hits}")
    print("-" * 72)
    print(f"安全子集 {review['safe_subset_count']}/64；最大保留 "
          f"{review['max_safe_field_count']} 字段；推荐编号序列 "
          f"{tuple(review['recommended_seqs'])} -> {review['recommended_field_ids']}")
    if acceptance is not None:
        print(f"独立验收：{acceptance['passed']}/{acceptance['total']} 通过 "
              f"(all_passed={acceptance['all_passed']})")
    print("-" * 72)
    print(f"Markdown 报告：{out_md.resolve()}")
    if args.json_out:
        print(f"JSON 裁决包：{Path(args.json_out).resolve()}")
    print("=" * 72)
    return 0 if (acceptance is None or acceptance["all_passed"]) else 1


def _cmd_acceptance(_args: argparse.Namespace) -> int:
    from .acceptance import main as acc_main
    return acc_main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="privacy_review",
        description="多份安全统计发布的群体隐私复核（离线虚构夹具）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_review = sub.add_parser("review", help="加载声明并生成复核报告")
    p_review.add_argument("fixture", help="测试声明 JSON 路径，如 fixtures/declaration.json")
    p_review.add_argument("--out", default="output/privacy_review_report.md", help="Markdown 报告输出路径")
    p_review.add_argument("--json", dest="json_out", default="output/privacy_review_result.json",
                          help="JSON 裁决包输出路径（传空串可禁用）")
    p_review.add_argument("--acceptance", action=argparse.BooleanOptionalAction, default=True,
                          help="生成报告时附带运行独立枚举验收（默认开启）")
    p_review.set_defaults(func=_cmd_review)

    p_acc = sub.add_parser("acceptance", help="运行独立枚举验收")
    p_acc.set_defaults(func=_cmd_acceptance)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "json_out", None) == "":
        args.json_out = None
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
