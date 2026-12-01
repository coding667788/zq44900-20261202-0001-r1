"""独立枚举验收（不调用 engine 的求解路径，自带穷举预言机）。

三条验收轴线（每条迷你用例至多 3 个变量）：
1. 差分反推：基线可行域 vs 逐字段加入后的可行域，验证缩窄/唯一化的差分；
2. 抑制标记泄漏：``suppressed`` 必须按严格不等式 ``x < t`` 参与枚举；
3. 新表自相矛盾：互斥约束使可行向量数为 0，引擎必须判 contradiction。

此外对主夹具（6 群体）用另一套独立枚举（重叠计数直接笛卡尔展开）
交叉复核基线、全表、关键见证子集与推荐集的裁决。

运行：``python -B -m privacy_review.acceptance``
"""

from __future__ import annotations

import sys
import time
from itertools import product
from pathlib import Path
from typing import Any, Callable

from . import engine
from .model import Declaration, Group, OverlapEdge, Record, load_declaration

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "fixtures" / "declaration.json"


# ---------------------------------------------------------------------------
# 独立穷举预言机：与 engine 完全分开的实现（≤3 变量验收用例）
# ---------------------------------------------------------------------------


def oracle_enumerate(
    var_domains: dict[str, tuple[int, ...]],
    predicates: list[Callable[[dict[str, int]], bool]],
) -> dict[str, Any]:
    """对至多 3 个变量做朴素笛卡尔枚举，返回可行域投影与计数。"""
    keys = list(var_domains.keys())
    assert len(keys) <= 3, "独立验收枚举最多使用 3 个变量"
    domain_sets = {k: set() for k in keys}
    count = 0
    example: dict[str, int] | None = None
    for values in product(*[var_domains[k] for k in keys]):
        x = dict(zip(keys, values))
        if all(pred(x) for pred in predicates):
            count += 1
            for k, v in x.items():
                domain_sets[k].add(v)
            if example is None:
                example = dict(x)
    return {
        "sat": count > 0,
        "count": count,
        "domains": {k: sorted(v) for k, v in domain_sets.items()},
        "example": example,
    }


def _rec(rid: str, kind: str, title: str, **kw: Any) -> Record:
    return Record(rid=rid, title=title, kind=kind, **kw)


def _mini_declaration(
    decl_id: str,
    groups: list[Group],
    existing: list[Record],
    fields: list[Record],
    edges: list[OverlapEdge] | None = None,
) -> Declaration:
    return Declaration(
        declaration_id=decl_id,
        title=f"验收迷你声明 {decl_id}",
        groups=tuple(groups),
        edges=tuple(edges or []),
        existing=tuple(existing),
        fields=tuple(sorted(fields, key=lambda r: r.seq or 0)),
    )


class CheckList:
    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []

    def add(self, axis: str, name: str, passed: bool, detail: str) -> None:
        self.checks.append({"axis": axis, "name": name, "passed": bool(passed), "detail": detail})

    @property
    def all_passed(self) -> bool:
        return all(c["passed"] for c in self.checks)


# ---------------------------------------------------------------------------
# 轴线 1：差分反推（3 变量：受保护 P、受保护 A、非保护 C；朴素和约束）
# ---------------------------------------------------------------------------


def _axis_differential(checks: CheckList) -> None:
    # 独立预言机的变量域与谓词（手写，不经过 Record 语义层）。
    domains = {"a": tuple(range(2, 6)), "b": tuple(range(1, 7)), "c": tuple(range(1, 6))}
    base_preds = [
        lambda x: 2 <= x["a"] <= 5,
        lambda x: 1 <= x["b"] <= 6,
        lambda x: 1 <= x["c"] <= 5,
        lambda x: x["a"] + x["b"] == 8,
    ]
    oracle_base = oracle_enumerate(domains, base_preds)
    oracle_f4 = oracle_enumerate(domains, base_preds + [lambda x: x["b"] + x["c"] == 9])
    oracle_f5 = oracle_enumerate(domains, base_preds + [lambda x: 3 <= x["b"] <= 5])
    oracle_both = oracle_enumerate(
        domains,
        base_preds + [lambda x: x["b"] + x["c"] == 9, lambda x: 3 <= x["b"] <= 5],
    )

    checks.add(
        "差分反推",
        "预言机基线域 b={3,4,5,6}（既有并集 a+b=8 已差分收窄）",
        oracle_base["domains"]["b"] == [3, 4, 5, 6]
        and oracle_base["domains"]["a"] == [2, 3, 4, 5],
        f"oracle baseline: a={oracle_base['domains']['a']}, b={oracle_base['domains']['b']}, "
        f"可行向量 {oracle_base['count']}",
    )
    checks.add(
        "差分反推",
        "仅加并集字段 F4：b 收窄为 {4,5,6}（恰为政策下限 3，仍安全）",
        oracle_f4["domains"]["b"] == [4, 5, 6],
        f"oracle +F4: b={oracle_f4['domains']['b']}",
    )
    checks.add(
        "差分反推",
        "仅加区间字段 F5：b 收窄为 {3,4,5}，且经 a+b=8 跨群体差分 a→{3,4,5}",
        oracle_f5["domains"]["b"] == [3, 4, 5] and oracle_f5["domains"]["a"] == [3, 4, 5],
        f"oracle +F5: a={oracle_f5['domains']['a']}, b={oracle_f5['domains']['b']}",
    )
    checks.add(
        "差分反推",
        "F4+F5 联合：b={4,5}，可行值数 2 < 规定值数 3（非唯一的不足泄漏）",
        oracle_both["domains"]["b"] == [4, 5] and oracle_both["count"] == 2,
        f"oracle +F4+F5: b={oracle_both['domains']['b']}, 可行向量 {oracle_both['count']}, "
        f"示例 {oracle_both['example']}",
    )

    # 等价引擎声明，交叉比对两条实现的域。
    decl = _mini_declaration(
        "ACC-DIFF",
        [
            Group("A", "验收A", True, 0, 6, 3),
            Group("B", "验收B", True, 0, 6, 3),
            Group("C", "验收C", False, 0, 6, 1),
        ],
        [
            _rec("D-B1", "interval", "A 区间", target="A", lo=2, hi=5),
            _rec("D-B2", "interval", "B 区间", target="B", lo=1, hi=6),
            _rec("D-B8", "interval", "C 区间", target="C", lo=1, hi=5),
            _rec("D-B6", "union_total", "A∪B=8", groups=("A", "B"), value=8),
        ],
        [
            _rec("D-F4", "union_total", "B∪C=9", seq=1, groups=("B", "C"), value=9),
            _rec("D-F5", "interval", "B∈[3,5]", seq=2, target="B", lo=3, hi=5),
        ],
    )
    oracle_map = {
        (): oracle_base,
        (1,): oracle_f4,
        (2,): oracle_f5,
        (1, 2): oracle_both,
    }
    for seqs, oro in oracle_map.items():
        v = engine.analyze_subset(decl, seqs)
        eng = v["result"]["domains"]
        # 预言机变量名 a/b/c 与引擎群体 id A/B/C 一一对应，逐域比对。
        ok = (
            eng["A"] == oro["domains"]["a"]
            and eng["B"] == oro["domains"]["b"]
            and eng["C"] == oro["domains"]["c"]
            and v["sat"] == oro["sat"]
        )
        checks.add(
            "差分反推",
            f"引擎与独立枚举一致（子集 {seqs or '基线'}）",
            ok,
            f"engine A={eng['A']} B={eng['B']} C={eng['C']}；"
            f"oracle a={oro['domains']['a']} b={oro['domains']['b']} c={oro['domains']['c']}",
        )

    bundle = engine.analyze_declaration(decl)
    checks.add(
        "差分反推",
        "引擎识别极小联合见证 {F4,F5}，且单字段均不违规（最小性）",
        [w["seqs"] for w in bundle["minimal_witnesses"]] == [[1, 2]]
        and bundle["recommended_seqs"] == [1],
        f"witnesses={bundle['minimal_witnesses'] and [w['seqs'] for w in bundle['minimal_witnesses']]}, "
        f"recommended={bundle['recommended_seqs']}",
    )


# ---------------------------------------------------------------------------
# 轴线 2：抑制标记泄漏（2 变量；标记 <5 必须按严格不等式枚举）
# ---------------------------------------------------------------------------


def _axis_suppression(checks: CheckList) -> None:
    # 先直接验证抑制语义本身：threshold=5 ⇔ x < 5 ⇔ 取值 {0,1,2,3,4}。
    supp_pred = lambda x: x["s"] < 5  # noqa: E731
    direct = oracle_enumerate({"s": tuple(range(0, 7))}, [supp_pred])
    checks.add(
        "抑制标记泄漏",
        "抑制标记 threshold=5 被解释为严格不等式 s<5（排除 s=5）",
        direct["domains"]["s"] == [0, 1, 2, 3, 4],
        f"marker 可行域={direct['domains']['s']}",
    )

    domains = {"s": tuple(range(1, 7)), "t": tuple(range(0, 4))}
    base_preds = [lambda x: 1 <= x["s"] <= 6, lambda x: 0 <= x["t"] <= 3, lambda x: x["s"] + x["t"] == 5]
    oracle_base = oracle_enumerate(domains, base_preds)
    oracle_f2 = oracle_enumerate(domains, base_preds + [lambda x: 4 <= x["s"] <= 5])
    oracle_f3 = oracle_enumerate(domains, base_preds + [lambda x: x["s"] < 5])
    oracle_both = oracle_enumerate(
        domains, base_preds + [lambda x: 4 <= x["s"] <= 5, lambda x: x["s"] < 5]
    )
    checks.add(
        "抑制标记泄漏",
        "基线（含并集 s+t=5）下 s 域={2,3,4,5}",
        oracle_base["domains"]["s"] == [2, 3, 4, 5],
        f"oracle baseline s={oracle_base['domains']['s']}",
    )
    checks.add(
        "抑制标记泄漏",
        "区间 F2=[4,5] 单独使 s={4,5}（大小 2，恰等于下限 K=2，安全）",
        oracle_f2["domains"]["s"] == [4, 5],
        f"oracle +F2 s={oracle_f2['domains']['s']}",
    )
    checks.add(
        "抑制标记泄漏",
        "抑制标记 F3(<5) 单独使 s={2,3,4}（安全）",
        oracle_f3["domains"]["s"] == [2, 3, 4],
        f"oracle +F3 s={oracle_f3['domains']['s']}",
    )
    checks.add(
        "抑制标记泄漏",
        "区间+抑制联合反推唯一值 s=4（仅 1 个可行向量）",
        oracle_both["domains"]["s"] == [4] and oracle_both["count"] == 1
        and oracle_both["example"] == {"s": 4, "t": 1},
        f"oracle +F2+F3 s={oracle_both['domains']['s']}, count={oracle_both['count']}, "
        f"example={oracle_both['example']}",
    )

    decl = _mini_declaration(
        "ACC-SUPP",
        [Group("S", "验收抑制群体", True, 0, 6, 2), Group("T", "验收并集伙伴", False, 0, 6, 1)],
        [
            _rec("S-B3", "interval", "S 区间", target="S", lo=1, hi=6),
            _rec("S-B4", "interval", "T 区间", target="T", lo=0, hi=3),
            _rec("S-B7", "union_total", "S∪T=5", groups=("S", "T"), value=5),
        ],
        [
            _rec("S-F2", "interval", "S∈[4,5]", seq=1, target="S", lo=4, hi=5),
            _rec("S-F3", "suppressed", "S 抑制标记阈值5", seq=2, target="S", threshold=5),
        ],
    )
    for seqs, oro in {(): oracle_base, (1,): oracle_f2, (2,): oracle_f3, (1, 2): oracle_both}.items():
        v = engine.analyze_subset(decl, seqs)
        ok = v["result"]["domains"]["S"] == oro["domains"]["s"] and v["sat"] == oro["sat"]
        checks.add(
            "抑制标记泄漏",
            f"引擎抑制约束枚举与独立预言机一致（子集 {seqs or '基线'}）",
            ok,
            f"engine S={v['result']['domains']['S']} oracle s={oro['domains']['s']}",
        )
    bundle = engine.analyze_declaration(decl)
    w = bundle["minimal_witnesses"]
    checks.add(
        "抑制标记泄漏",
        "引擎将 {F2,F3} 判为唯一值泄漏的极小联合见证",
        len(w) == 1 and w[0]["seqs"] == [1, 2] and w[0]["type"] == "unique_leak",
        f"witnesses={[ (x['seqs'], x['type']) for x in w ]}",
    )


# ---------------------------------------------------------------------------
# 轴线 3：新表自相矛盾（2 变量；互斥字段必须给出 UNSAT）
# ---------------------------------------------------------------------------


def _axis_contradiction(checks: CheckList) -> None:
    dom = {"c": tuple(range(0, 7))}
    exact3 = [lambda x: x["c"] == 3]
    interval_hi = [lambda x: 4 <= x["c"] <= 6]
    supp_lt2 = [lambda x: x["c"] < 2]  # 抑制阈值 2
    o_12 = oracle_enumerate(dom, exact3 + interval_hi)
    o_13 = oracle_enumerate(dom, exact3 + supp_lt2)
    o_23 = oracle_enumerate(dom, interval_hi + supp_lt2)
    checks.add(
        "新表自相矛盾",
        "独立预言机确认三组互斥字段对均无可行向量",
        (not o_12["sat"]) and (not o_13["sat"]) and (not o_23["sat"]),
        f"exact3∩[4,6] count={o_12['count']}；exact3∩<2 count={o_13['count']}；"
        f"[4,6]∩<2 count={o_23['count']}",
    )

    decl = _mini_declaration(
        "ACC-CONT",
        # 矛盾轴线聚焦“约束不可满足”这一表级性质，故该变量设为非保护：
        # 否则精确字段单字段本身会触发唯一值隐私裁决，干扰矛盾见证的极小性。
        [Group("C", "验收矛盾变量", False, 0, 6, 1)],
        [_rec("C-B0", "interval", "C 声明全域", target="C", lo=0, hi=6)],
        [
            _rec("C-F1", "exact", "C=3", seq=1, target="C", value=3),
            _rec("C-F2", "interval", "C∈[4,6]", seq=2, target="C", lo=4, hi=6),
            _rec("C-F3", "suppressed", "C 抑制阈值2", seq=3, target="C", threshold=2),
        ],
    )
    for seqs in ((1, 2), (1, 3), (2, 3), (1, 2, 3)):
        v = engine.analyze_subset(decl, seqs)
        checks.add(
            "新表自相矛盾",
            f"引擎判定子集 {seqs} 不可满足（contradiction）",
            (not v["sat"]) and v["contradiction"] and (not v["safe"]),
            f"sat={v['sat']} contradiction={v['contradiction']}",
        )
    for seqs in ((1,), (2,), (3,), ()):
        v = engine.analyze_subset(decl, seqs)
        checks.add(
            "新表自相矛盾",
            f"矛盾用例的单子集 {seqs or '基线'} 自身可满足（保证成对极小性）",
            v["sat"] and v["safe"],
            f"sat={v['sat']} safe={v['safe']} domains={v['result']['domains']}",
        )
    bundle = engine.analyze_declaration(decl)
    contra = sorted(tuple(w["seqs"]) for w in bundle["minimal_witnesses"] if w["type"] == "contradiction")
    checks.add(
        "新表自相矛盾",
        "三个字段对均被识别为包含极小矛盾见证，且矛盾集不进入安全候选",
        contra == [(1, 2), (1, 3), (2, 3)] and bundle["recommended_seqs"] == [1],
        f"minimal contradictions={contra}, recommended={bundle['recommended_seqs']}",
    )


# ---------------------------------------------------------------------------
# 主夹具独立交叉复核（6 群体；另一套枚举 + 重叠计数笛卡尔展开）
# ---------------------------------------------------------------------------


def _independent_main_solve(decl: Declaration, seqs: tuple[int, ...]) -> dict[str, Any]:
    """独立实现的主夹具求解：枚举 6 个群体向量，重叠 o_e 直接笛卡尔展开。"""
    records = list(decl.existing) + [decl.field_by_seq(s) for s in seqs]
    scalar = [r for r in records if r.kind != "union_total"]
    unions = [r for r in records if r.kind == "union_total"]

    # 独立的标量域交（重新实现，不调用 engine.scalar_domain_intersection）。
    dom: dict[str, set[int]] = {g.gid: set(g.initial_values) for g in decl.groups}
    for r in scalar:
        if r.kind == "exact":
            dom[r.target] = {r.value}
        elif r.kind == "interval":
            dom[r.target] &= set(range(r.lo, r.hi + 1))
        else:  # suppressed：严格小于阈值
            dom[r.target] &= {v for v in dom[r.target] if v < r.threshold}
    gids = decl.group_ids
    domains = {g: set() for g in gids}
    count = 0
    for vals in product(*[sorted(dom[g]) for g in gids]):
        x = dict(zip(gids, vals))
        if not all(
            (x[r.target] == r.value if r.kind == "exact"
             else r.lo <= x[r.target] <= r.hi if r.kind == "interval"
             else x[r.target] < r.threshold)
            for r in scalar
        ):
            continue
        # 重叠变量：对每条边给出 [0, min(xa,xb)]，整体笛卡尔展开后核对所有并集方程。
        edge_caps = {e.eid: min(x[e.a], x[e.b]) for e in decl.edges}
        edge_ids = list(edge_caps)
        union_ok = False
        for ovals in product(*[range(edge_caps[eid] + 1) for eid in edge_ids]):
            o = dict(zip(edge_ids, ovals))
            ok = True
            for r in unions:
                uset = set(r.groups)
                lhs = sum(x[g] for g in r.groups) - sum(
                    o[e.eid] for e in decl.edges if e.a in uset and e.b in uset
                )
                if lhs != r.value:
                    ok = False
                    break
            if ok:
                union_ok = True
                break
        if union_ok or not unions:
            count += 1
            for g, v in x.items():
                domains[g].add(v)
    return {"sat": count > 0, "count": count, "domains": {g: sorted(v) for g, v in domains.items()}}


def _axis_main_crosscheck(checks: CheckList) -> None:
    decl = load_declaration(FIXTURE)
    bundle = engine.analyze_declaration(decl)

    expected = {
        "baseline": {
            "G1": [2, 3, 4, 5], "G2": [3, 4, 5, 6], "G3": [2, 3, 4, 5],
        },
        "full": {"G1": [4], "G2": [4, 5], "G3": [4]},
        "witness_sets": [{1}, {2, 3}, {4, 5}],
        "recommended": [2, 4, 6],
    }

    t0 = time.time()
    oro_base = _independent_main_solve(decl, ())
    checks.add(
        "主夹具交叉复核",
        "独立枚举复核基线（仅 8 条既有约束）保护群体可行域",
        all(oro_base["domains"][g] == v for g, v in expected["baseline"].items()),
        f"oracle baseline protected={ {g: oro_base['domains'][g] for g in ('G1','G2','G3')} }, "
        f"可行向量 {oro_base['count']}",
    )
    eng_base = bundle["baseline"]["all_domains"]
    checks.add(
        "主夹具交叉复核",
        "引擎基线域与独立枚举完全一致（全部 6 群体）",
        all(eng_base[g] == oro_base["domains"][g] for g in decl.group_ids),
        f"engine={ {g: eng_base[g] for g in decl.group_ids} }",
    )

    all_seqs = tuple(f.seq for f in decl.fields)
    oro_full = _independent_main_solve(decl, all_seqs)
    checks.add(
        "主夹具交叉复核",
        "独立枚举复核全表：G1={4} 唯一、G2={4,5} 不足 3 值、G3={4} 唯一",
        all(oro_full["domains"][g] == v for g, v in expected["full"].items()),
        f"oracle full protected={ {g: oro_full['domains'][g] for g in ('G1','G2','G3')} }, "
        f"可行向量 {oro_full['count']}",
    )
    eng_full = bundle["full_table"]["all_domains"]
    checks.add(
        "主夹具交叉复核",
        "引擎全表域与独立枚举完全一致（全部 6 群体）",
        all(eng_full[g] == oro_full["domains"][g] for g in decl.group_ids),
        f"engine={ {g: eng_full[g] for g in decl.group_ids} }",
    )

    witness_sets = [set(w["seqs"]) for w in bundle["minimal_witnesses"]]
    checks.add(
        "主夹具交叉复核",
        "最小联合见证恰为 {F1}、{F2,F3}、{F4,F5}",
        witness_sets == expected["witness_sets"],
        f"witness sets={[sorted(s) for s in witness_sets]}",
    )
    checks.add(
        "主夹具交叉复核",
        "择优结果为保留 3 字段、编号序列最小集 (2,4,6)",
        bundle["recommended_seqs"] == expected["recommended"]
        and bundle["max_safe_field_count"] == 3
        and bundle["maximal_safe_sets"] == [[2, 4, 6], [2, 5, 6], [3, 4, 6], [3, 5, 6]],
        f"recommended={bundle['recommended_seqs']}, maximal={bundle['maximal_safe_sets']}",
    )

    # 对推荐集与三个见证集做独立枚举复核。
    for label, seqs, exp_dom in [
        ("推荐集 {F2,F4,F6}", (2, 4, 6), {"G1": [2, 3, 4, 5], "G2": [4, 5, 6], "G3": [4, 5]}),
        ("见证 W1={F1}", (1,), {"G1": [4], "G2": [4, 5, 6], "G3": [2, 3, 4, 5]}),
        ("见证 W2={F2,F3}", (2, 3), {"G3": [4]}),
        ("见证 W3={F4,F5}", (4, 5), {"G2": [4, 5]}),
    ]:
        oro = _independent_main_solve(decl, seqs)
        ok = all(oro["domains"][g] == d for g, d in exp_dom.items())
        checks.add(
            "主夹具交叉复核",
            f"独立枚举复核 {label} 的关键域",
            ok,
            f"oracle={ {g: oro['domains'][g] for g in exp_dom} } count={oro['count']} "
            f"耗时 {time.time() - t0:.1f}s（累计）",
        )


def run_acceptance() -> dict[str, Any]:
    checks = CheckList()
    _axis_differential(checks)
    _axis_suppression(checks)
    _axis_contradiction(checks)
    _axis_main_crosscheck(checks)
    return {
        "all_passed": checks.all_passed,
        "total": len(checks.checks),
        "passed": sum(1 for c in checks.checks if c["passed"]),
        "checks": checks.checks,
    }


def main() -> int:
    print("=" * 78)
    print("群体隐私复核 · 独立枚举验收（≤3 变量预言机 + 主夹具交叉复核）")
    print("=" * 78)
    report = run_acceptance()
    current_axis = None
    for c in report["checks"]:
        if c["axis"] != current_axis:
            current_axis = c["axis"]
            print(f"\n【轴线】{current_axis}")
        mark = "PASS" if c["passed"] else "FAIL"
        print(f"  [{mark}] {c['name']}")
        print(f"         {c['detail']}")
    print("\n" + "-" * 78)
    print(f"验收结果：{report['passed']}/{report['total']} 项通过；"
          f"总体={'全部通过' if report['all_passed'] else '存在失败'}")
    print("=" * 78)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
