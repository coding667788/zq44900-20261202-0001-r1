"""枚举求解、差分域推理、最小联合见证与候选字段集择优。

权威性说明：本引擎对声明中的全部群体变量做**穷举整数枚举**
（6 个群体、每变量 0—6，笛卡尔积至多 7^6 = 117649 个向量），
所有裁决都由“加入约束后仍存在的可行向量”投影得到，不使用任何
真实事件库，也不依赖采样或近似。
"""

from __future__ import annotations

from itertools import product
from typing import Any, Iterable

from .model import (
    Declaration,
    Record,
    VALUE_MAX,
    VALUE_MIN,
)

# ---------------------------------------------------------------------------
# 单条记录 / 并集重叠的形式化判定
# ---------------------------------------------------------------------------


def scalar_allowed(rec: Record, x: dict[str, int]) -> bool:
    """判定一条标量记录（exact / interval / suppressed）在向量 ``x`` 下是否成立。"""
    if rec.kind == "exact":
        return x[rec.target] == rec.value
    if rec.kind == "interval":
        return rec.lo <= x[rec.target] <= rec.hi
    if rec.kind == "suppressed":
        # 抑制标记表达“小于阈值”，必须作为严格不等式约束纳入。
        return x[rec.target] < rec.threshold
    raise ValueError(f"scalar_allowed 收到并集记录：{rec.rid}")


def scalar_domain_intersection(decl: Declaration, records: Iterable[Record]) -> dict[str, tuple[int, ...]]:
    """把所有一元标量记录翻译成各群体变量的候选值集合交。

    标量记录只约束单个群体，因此可以先做域交缩小枚举笛卡尔积；
    这只是枚举前的域裁剪，不改变穷举语义。
    """
    domains: dict[str, set[int]] = {g.gid: set(g.initial_values) for g in decl.groups}
    for rec in records:
        if rec.kind == "exact":
            domains[rec.target].intersection_update({rec.value})
        elif rec.kind == "interval":
            domains[rec.target].intersection_update(range(rec.lo, rec.hi + 1))
        elif rec.kind == "suppressed":
            domains[rec.target].intersection_update(range(VALUE_MIN, rec.threshold))
        # union_total 是多元约束，不在此裁剪。
    return {gid: tuple(sorted(vals)) for gid, vals in domains.items()}


def _union_need_and_corrections(
    rec: Record, x: dict[str, int], decl: Declaration
) -> tuple[int, list[tuple[Any, int]]]:
    """计算并集记录在向量 ``x`` 下的包含-排除校正需求。

    返回 ``(need, corrections)``：方程为 ``Σ o_e = need = Σ x[g] - value``；
    corrections 为 ``(重叠边, 共享计数上界 cap)``，其中
    ``0 <= o_e <= cap = min(x[a], x[b])``（共享事件同时计入两个群体）。
    """
    group_set = set(rec.groups)
    base = sum(x[g] for g in rec.groups)
    need = base - rec.value  # type: ignore[operator]
    corrections: list[tuple[Any, int]] = []
    for edge in decl.edges_within(group_set):
        cap = min(x[edge.a], x[edge.b])
        corrections.append((edge, cap))
    return need, corrections


def _union_record_feasible_fast(rec: Record, x: dict[str, int], decl: Declaration) -> tuple[bool, dict[str, int]]:
    """单条并集记录、其校正边不与其他并集记录共享时的 O(边数) 判定与分配证据。

    每个 ``o_e`` 的可取整数区间为 ``[0, cap_e]``，这些区间的和覆盖
    ``[0, Σ cap_e]`` 内所有整数，故可行性等价于 ``0 <= need <= Σ cap``。
    """
    need, corrections = _union_need_and_corrections(rec, x, decl)
    if need < 0:
        return False, {}
    caps_sum = sum(cap for _, cap in corrections)
    if need > caps_sum:
        return False, {}
    allocation: dict[str, int] = {}
    remaining = need
    for edge, cap in corrections:
        take = min(cap, remaining)
        allocation[edge.eid] = take
        remaining -= take
    return remaining == 0, allocation


def _unions_feasible_dfs(
    union_records: list[Record], x: dict[str, int], decl: Declaration
) -> tuple[bool, dict[str, int]]:
    """多条并集记录共享重叠边时的小型整数 CSP 回溯判定（带和界剪枝）。"""
    # 每条并集记录对应的方程：need_r = Σ_{e∈E_r} o_e
    equations: list[tuple[Record, int, list[Any]]] = []
    edge_caps: dict[str, tuple[Any, int]] = {}
    for rec in union_records:
        need, corrections = _union_need_and_corrections(rec, x, decl)
        edges = [e for e, _ in corrections]
        for e, cap in corrections:
            edge_caps[e.eid] = (e, cap)
        equations.append((rec, need, edges))
    edge_ids = sorted(edge_caps, key=lambda eid: edge_caps[eid][1])
    assignment: dict[str, int] = {}

    def partial_ok() -> bool:
        for _rec, need, edges in equations:
            assigned_sum = sum(assignment[e.eid] for e in edges if e.eid in assignment)
            unassigned_cap = sum(
                edge_caps[e.eid][1] for e in edges if e.eid not in assignment
            )
            if assigned_sum > need or assigned_sum + unassigned_cap < need:
                return False
        return True

    def dfs(idx: int) -> bool:
        if idx == len(edge_ids):
            return all(
                sum(assignment[e.eid] for e in edges) == need
                for _rec, need, edges in equations
            )
        eid = edge_ids[idx]
        _edge, cap = edge_caps[eid]
        for o in range(cap + 1):
            assignment[eid] = o
            if partial_ok() and dfs(idx + 1):
                return True
            del assignment[eid]
        return False

    ok = dfs(0)
    return ok, dict(assignment) if ok else {}


def check_unions(
    union_records: list[Record], x: dict[str, int], decl: Declaration
) -> tuple[bool, dict[str, int]]:
    """判定全部并集记录在向量 ``x`` 下是否可同时满足，并给出重叠计数分配证据。"""
    if not union_records:
        return True, {}
    used_by: dict[str, int] = {}
    for rec in union_records:
        _need, corrections = _union_need_and_corrections(rec, x, decl)
        for edge, _cap in corrections:
            used_by[edge.eid] = used_by.get(edge.eid, 0) + 1
    shared = any(cnt > 1 for cnt in used_by.values())
    if not shared:
        allocation: dict[str, int] = {}
        for rec in union_records:
            ok, alloc = _union_record_feasible_fast(rec, x, decl)
            if not ok:
                return False, {}
            allocation.update(alloc)
        return True, allocation
    return _unions_feasible_dfs(union_records, x, decl)


# ---------------------------------------------------------------------------
# 穷举求解
# ---------------------------------------------------------------------------


def solve(
    decl: Declaration,
    extra_records: Iterable[Record] = (),
    *,
    max_examples: int = 6,
) -> dict[str, Any]:
    """穷举枚举群体变量，返回可行域投影与少量可行赋值见证。

    返回结构::

        {
          "sat": bool,
          "feasible_vectors": int,
          "domains": {gid: [可行整数...]},
          "examples": [{"groups": {gid: v}, "overlaps": {eid: o}}],
        }
    """
    records = tuple(decl.existing) + tuple(extra_records)
    scalar_records = [r for r in records if r.kind != "union_total"]
    union_records = [r for r in records if r.kind == "union_total"]

    domains_map = scalar_domain_intersection(decl, scalar_records)
    ordered_gids = decl.group_ids
    value_lists = [domains_map[gid] for gid in ordered_gids]

    domains: dict[str, set[int]] = {gid: set() for gid in ordered_gids}
    feasible_count = 0
    examples: list[dict[str, Any]] = []

    for values in product(*value_lists):
        x = dict(zip(ordered_gids, values))
        if not all(scalar_allowed(r, x) for r in scalar_records):
            continue
        ok, overlaps = check_unions(union_records, x, decl)
        if not ok:
            continue
        feasible_count += 1
        for gid, v in x.items():
            domains[gid].add(v)
        if len(examples) < max_examples:
            examples.append({"groups": dict(x), "overlaps": overlaps})

    return {
        "sat": feasible_count > 0,
        "feasible_vectors": feasible_count,
        "domains": {gid: sorted(vals) for gid, vals in domains.items()},
        "examples": examples,
    }


def group_verdict(decl: Declaration, gid: str, domain: list[int]) -> dict[str, Any]:
    g = decl.group(gid)
    size = len(domain)
    unique = size == 1
    below_floor = size < g.min_values
    return {
        "gid": gid,
        "name": g.name,
        "protected": g.protected,
        "declared_range": [g.lo, g.hi],
        "initial_cardinality": g.initial_cardinality,
        "min_possible_values": g.min_values,
        "domain": list(domain),
        "domain_size": size,
        "unique": unique,
        "below_floor": below_floor,
        "violated": g.protected and (unique or below_floor),
        "reason": (
            "唯一值泄漏" if unique
            else f"可行值数 {size} 小于规定可能值数 {g.min_values}" if below_floor
            else "满足保留要求"
        ),
    }


def analyze_subset(
    decl: Declaration, seqs: Iterable[int], cache: dict[tuple[int, ...], dict[str, Any]] | None = None
) -> dict[str, Any]:
    """分析“既有约束 + 编号集合 ``seqs`` 的候选字段”这一发布组合。"""
    key = tuple(sorted(int(s) for s in seqs))
    if cache is not None and key in cache:
        return cache[key]
    extra = [decl.field_by_seq(s) for s in key]
    result = solve(decl, extra)
    group_verdicts = {
        gid: group_verdict(decl, gid, result["domains"][gid]) for gid in decl.group_ids
    }
    protected_findings = [
        group_verdicts[g.gid] for g in decl.protected_groups if group_verdicts[g.gid]["violated"]
    ]
    contradiction = not result["sat"]
    safe = not contradiction and not protected_findings
    verdict = {
        "seqs": key,
        "field_ids": [decl.field_by_seq(s).rid for s in key],
        "sat": result["sat"],
        "contradiction": contradiction,
        "safe": safe,
        "groups": group_verdicts,
        "findings": protected_findings,
        "result": result,
    }
    if cache is not None:
        cache[key] = verdict
    return verdict


# ---------------------------------------------------------------------------
# 全量复核：差分、极小见证、择优
# ---------------------------------------------------------------------------


def _witness_evidence(decl: Declaration, verdict: dict[str, Any]) -> dict[str, Any]:
    """为一个极小违规子集收集枚举证据（可行域 + 具体赋值 + 重叠分配）。"""
    result = verdict["result"]
    violated_gids = [f["gid"] for f in verdict["findings"]]
    evidence_examples = result["examples"][:3]
    return {
        "feasible_vectors": result["feasible_vectors"],
        "domains": {gid: result["domains"][gid] for gid in decl.group_ids},
        "violated_gids": violated_gids,
        "examples": evidence_examples,
    }


def _ablation(decl: Declaration, witness_seqs: tuple[int, ...], cache: dict[tuple[int, ...], dict[str, Any]]) -> list[dict[str, Any]]:
    """逐条剔除见证中的字段，证明该见证是包含极小的（每一条都不可或缺）。"""
    rows = []
    for removed in witness_seqs:
        rest = tuple(s for s in witness_seqs if s != removed)
        v = analyze_subset(decl, rest, cache)
        rows.append(
            {
                "removed_seq": removed,
                "removed_field": decl.field_by_seq(removed).rid,
                "rest_seqs": list(rest),
                "safe": v["safe"],
                "sat": v["sat"],
                "protected_domain_sizes": {
                    g.gid: v["groups"][g.gid]["domain_size"] for g in decl.protected_groups
                },
                "protected_domains": {
                    g.gid: v["groups"][g.gid]["domain"] for g in decl.protected_groups
                },
                "findings": [f"{f['gid']}:{f['reason']}" for f in v["findings"]],
            }
        )
    return rows


def analyze_declaration(decl: Declaration) -> dict[str, Any]:
    """对整张新表做发布前复核，返回可直接渲染/序列化的完整裁决包。"""
    n = len(decl.fields)
    cache: dict[tuple[int, ...], dict[str, Any]] = {}

    baseline = analyze_subset(decl, (), cache)

    # 枚举全部 2^n 个候选字段集（夹具上限 6 → 64）。
    all_verdicts: dict[tuple[int, ...], dict[str, Any]] = {}
    for mask in range(1 << n):
        seqs = tuple(decl.fields[i].seq for i in range(n) if mask & (1 << i))
        all_verdicts[seqs] = analyze_subset(decl, seqs, cache)

    full = all_verdicts[tuple(f.seq for f in decl.fields)]

    bad_keys = [k for k, v in all_verdicts.items() if not v["safe"]]
    safe_keys = [k for k, v in all_verdicts.items() if v["safe"]]

    # 包含极小违规子集：自身违规且没有任何真子集违规。
    bad_set = set(bad_keys)
    minimal_witness_keys: list[tuple[int, ...]] = []
    for key in sorted(bad_keys, key=lambda k: (len(k), k)):
        is_minimal = True
        for other in bad_keys:
            if len(other) < len(key) and all(s in key for s in other):
                is_minimal = False
                break
        if is_minimal:
            minimal_witness_keys.append(key)

    witnesses: list[dict[str, Any]] = []
    for wkey in minimal_witness_keys:
        v = all_verdicts[wkey]
        if v["contradiction"]:
            wtype = "contradiction"
        elif any(f["unique"] for f in v["findings"]):
            wtype = "unique_leak"
        else:
            wtype = "insufficient_values"
        witnesses.append(
            {
                "seqs": list(wkey),
                "field_ids": list(v["field_ids"]),
                "type": wtype,
                "findings": [
                    {
                        "gid": f["gid"],
                        "name": f["name"],
                        "reason": f["reason"],
                        "domain": f["domain"],
                        "domain_size": f["domain_size"],
                        "min_possible_values": f["min_possible_values"],
                        "unique": f["unique"],
                        "below_floor": f["below_floor"],
                    }
                    for f in v["findings"]
                ],
                "contradiction": v["contradiction"],
                "evidence": _witness_evidence(decl, v),
                "ablation": _ablation(decl, wkey, cache),
            }
        )

    # 逐保护群体的包含极小见证（差分反推定位到群体）。
    per_group_witnesses: dict[str, list[list[int]]] = {g.gid: [] for g in decl.protected_groups}
    for g in decl.protected_groups:
        g_bad = [
            k
            for k, v in all_verdicts.items()
            if v["contradiction"] or v["groups"][g.gid]["violated"]
        ]
        g_bad_set = set(g_bad)
        for key in sorted(g_bad, key=lambda k: (len(k), k)):
            if not any(len(o) < len(key) and all(s in key for s in o) for o in g_bad_set):
                per_group_witnesses[g.gid].append(list(key))

    # 择优：可安全发布集 → 保留字段数最多 → 编号序列（seq 升序元组）字典序最小。
    recommended = min(safe_keys, key=lambda k: (-len(k), k))
    max_safe_size = len(recommended)
    maximal_safe_sets = sorted(
        (k for k in safe_keys if len(k) == max_safe_size),
        key=lambda k: k,
    )

    # 差分反推：基线（仅既有公开表）→ 加上整张新表。
    differential = []
    for g in decl.protected_groups:
        bdom = baseline["groups"][g.gid]["domain"]
        fdom = full["groups"][g.gid]["domain"] if full["sat"] else []
        bset, fset = set(bdom), set(fdom)
        differential.append(
            {
                "gid": g.gid,
                "name": g.name,
                "min_possible_values": g.min_values,
                "baseline_domain": bdom,
                "baseline_size": len(bdom),
                "baseline_safe": not baseline["groups"][g.gid]["violated"],
                "full_domain": fdom,
                "full_size": len(fdom),
                "removed_values": sorted(bset - fset),
                "full_verdict": full["groups"][g.gid] if full["sat"] else None,
            }
        )

    # 全表自相矛盾扫描：是否存在不可满足子集，以及全表是否可满足。
    contradiction_subsets = [
        {"seqs": list(k), "field_ids": list(v["field_ids"])}
        for k, v in all_verdicts.items() if v["contradiction"]
    ]

    safe_ranking = sorted(safe_keys, key=lambda k: (-len(k), k))
    subset_table = [
        {
            "seqs": list(k),
            "field_ids": list(v["field_ids"]),
            "safe": v["safe"],
            "sat": v["sat"],
            "protected_sizes": {g.gid: v["groups"][g.gid]["domain_size"] for g in decl.protected_groups},
            "findings": [f"{f['gid']} {f['reason']}" for f in v["findings"]],
        }
        for k, v in sorted(all_verdicts.items(), key=lambda kv: (len(kv[0]), kv[0]))
    ]

    return {
        "declaration_id": decl.declaration_id,
        "title": decl.title,
        "n_groups": len(decl.groups),
        "n_existing": len(decl.existing),
        "n_fields": len(decl.fields),
        "enumeration_max_vectors": 7 ** len(decl.groups),
        "baseline": {
            "safe": baseline["safe"],
            "sat": baseline["sat"],
            "protected": [baseline["groups"][g.gid] for g in decl.protected_groups],
            "all_domains": baseline["result"]["domains"],
            "feasible_vectors": baseline["result"]["feasible_vectors"],
        },
        "full_table": {
            "safe": full["safe"],
            "sat": full["sat"],
            "protected": [full["groups"][g.gid] for g in decl.protected_groups],
            "all_domains": full["result"]["domains"],
            "examples": full["result"]["examples"][:3],
            "feasible_vectors": full["result"]["feasible_vectors"],
        },
        "differential": differential,
        "minimal_witnesses": witnesses,
        "per_group_witnesses": per_group_witnesses,
        "safe_subset_count": len(safe_keys),
        "unsafe_subset_count": len(bad_keys),
        "max_safe_field_count": max_safe_size,
        "maximal_safe_sets": [list(k) for k in maximal_safe_sets],
        "recommended_seqs": list(recommended),
        "recommended_field_ids": [decl.field_by_seq(s).rid for s in recommended],
        "contradiction_subsets": contradiction_subsets,
        "contradiction_minimal_witnesses": [
            w["seqs"] for w in witnesses if w["type"] == "contradiction"
        ],
        "safe_ranking_top": [list(k) for k in safe_ranking[:12]],
        "subset_table": subset_table,
    }
