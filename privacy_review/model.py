"""测试声明的数据模型、JSON 加载与夹具限制校验。

夹具硬限制（来自任务书）：
- 至多 6 个基本群体；
- 至多 10 条既有发布约束；
- 每个群体变量取值 0—6（整数）；
- 至多 6 个候选字段；
- 独立枚举验收至多使用 3 个变量（见 ``privacy_review.acceptance``）。

记录语义（所有裁决都按这里的形式化解释对输入约束复核）：
- ``exact``       精确计数：``x[target] == value``；
- ``interval``    压缩区间：``lo <= x[target] <= hi``（闭区间）；
- ``suppressed``  阈值抑制标记：标记本身表达 ``x[target] < threshold``
                  （严格小于阈值，等价于 ``x <= threshold - 1``），必须作为约束；
- ``union_total`` 群体并集总数：``sum(x[g] for g in groups) - sum(o_e) == value``，
                  其中 ``o_e`` 是群体字典中两端都落在发布群体集合内的重叠边
                  ``e=(a,b)`` 的共享范围事件数，满足 ``0 <= o_e <= min(x[a], x[b])``。
                  字典声明不同重叠边的共享范围互不包含，因此成对包含-排除即为精确式。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---- 夹具限制常量 ---------------------------------------------------------
VALUE_MIN = 0
VALUE_MAX = 6
MAX_GROUPS = 6
MAX_EXISTING_CONSTRAINTS = 10
MAX_CANDIDATE_FIELDS = 6
ORACLE_MAX_VARS = 3

RECORD_KINDS = ("exact", "interval", "suppressed", "union_total")


class FixtureError(ValueError):
    """测试声明违反夹具限制或模式要求。"""


@dataclass(frozen=True)
class Group:
    gid: str
    name: str
    protected: bool
    lo: int
    hi: int
    min_values: int
    entity_scope: str = ""
    note: str = ""

    @property
    def initial_values(self) -> tuple[int, ...]:
        """声明给出的有限整数范围（初始可能值集合）。"""
        return tuple(range(self.lo, self.hi + 1))

    @property
    def initial_cardinality(self) -> int:
        return self.hi - self.lo + 1


@dataclass(frozen=True)
class OverlapEdge:
    """群体字典中的一条实体范围重叠关系（成对共享范围）。"""

    eid: str
    a: str
    b: str
    shared_scope: str = ""
    shared_variable: str = ""


@dataclass(frozen=True)
class Record:
    """一条发布记录；既有约束与新表候选字段共用同一形式。"""

    rid: str
    title: str
    kind: str
    table: str = ""
    seq: int | None = None
    target: str | None = None
    value: int | None = None
    lo: int | None = None
    hi: int | None = None
    threshold: int | None = None
    groups: tuple[str, ...] = ()

    def formal(self) -> str:
        """返回该记录的人读形式化约束串（报告/证据用）。"""
        if self.kind == "exact":
            return f"{self.target} = {self.value}"
        if self.kind == "interval":
            return f"{self.lo} ≤ {self.target} ≤ {self.hi}"
        if self.kind == "suppressed":
            return f"{self.target} < {self.threshold}（抑制标记，即 {self.target} ≤ {self.threshold - 1}）"
        if self.kind == "union_total":
            return f"∪{{{', '.join(self.groups)}}} 总数 = {self.value}（按字典重叠包含-排除）"
        return self.kind


@dataclass(frozen=True)
class Declaration:
    declaration_id: str
    title: str
    groups: tuple[Group, ...]
    edges: tuple[OverlapEdge, ...]
    existing: tuple[Record, ...]
    fields: tuple[Record, ...]
    policy_rule: str = ""
    tie_break: str = ""
    raw: dict[str, Any] = field(default_factory=dict, compare=False)

    def group(self, gid: str) -> Group:
        for g in self.groups:
            if g.gid == gid:
                return g
        raise FixtureError(f"未知群体编号：{gid}")

    @property
    def group_ids(self) -> tuple[str, ...]:
        return tuple(g.gid for g in self.groups)

    @property
    def protected_groups(self) -> tuple[Group, ...]:
        return tuple(g for g in self.groups if g.protected)

    def field_by_seq(self, seq: int) -> Record:
        for f in self.fields:
            if f.seq == seq:
                return f
        raise FixtureError(f"未知候选字段编号：{seq}")

    def edges_within(self, group_set: set[str]) -> tuple[OverlapEdge, ...]:
        """两端群体都在 ``group_set`` 内的重叠边（并集包含-排除需要校正的边）。"""
        return tuple(e for e in self.edges if e.a in group_set and e.b in group_set)


def _as_int(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FixtureError(f"{what} 必须是整数，实际为 {value!r}")
    return value


def _check_bounded(v: int, what: str, *, lo: int = VALUE_MIN, hi: int = VALUE_MAX) -> None:
    if not (lo <= v <= hi):
        raise FixtureError(f"{what}={v} 超出夹具允许的整数范围 [{lo}, {hi}]")


def _parse_group(raw: dict[str, Any]) -> Group:
    gid = str(raw.get("id", "")).strip()
    if not gid:
        raise FixtureError("群体缺少 id")
    name = str(raw.get("name", gid))
    rng = raw.get("range")
    if not isinstance(rng, list) or len(rng) != 2:
        raise FixtureError(f"群体 {gid} 的 range 必须是 [lo, hi]")
    lo, hi = _as_int(rng[0], f"群体 {gid} range.lo"), _as_int(rng[1], f"群体 {gid} range.hi")
    if lo > hi:
        raise FixtureError(f"群体 {gid} 的 range 下界大于上界：[{lo}, {hi}]")
    _check_bounded(lo, f"群体 {gid} range.lo")
    _check_bounded(hi, f"群体 {gid} range.hi")
    protected = bool(raw.get("protected", False))
    min_values = raw.get("min_possible_values")
    if protected:
        if min_values is None:
            raise FixtureError(f"保护群体 {gid} 必须声明 min_possible_values（规定的可能值数）")
        min_values = _as_int(min_values, f"群体 {gid} min_possible_values")
        if min_values < 1:
            raise FixtureError(f"保护群体 {gid} min_possible_values 必须 ≥ 1")
    else:
        min_values = _as_int(min_values, f"群体 {gid} min_possible_values") if min_values is not None else 1
    return Group(
        gid=gid,
        name=name,
        protected=protected,
        lo=lo,
        hi=hi,
        min_values=min_values,
        entity_scope=str(raw.get("entity_scope", "")),
        note=str(raw.get("note", "")),
    )


def _parse_record(raw: dict[str, Any], *, rid_default: str, table: str, seq: int | None) -> Record:
    rec_raw = raw.get("record", raw)  # 允许 {"id":..,"table":..,"record":{...}} 或直接就是记录
    kind = str(rec_raw.get("kind", "")).strip()
    if kind not in RECORD_KINDS:
        raise FixtureError(f"记录 {rid_default} 的 kind={kind!r} 不受支持，允许：{RECORD_KINDS}")
    rid = str(raw.get("id", rec_raw.get("id", rid_default)))
    title = str(raw.get("title", rec_raw.get("title", rid)))
    table_label = str(raw.get("table") or rec_raw.get("table") or table)
    rec = Record(rid=rid, title=title, kind=kind, table=table_label, seq=seq)

    if kind in ("exact", "interval", "suppressed"):
        target = rec_raw.get("target")
        if not isinstance(target, str) or not target:
            raise FixtureError(f"记录 {rid}（{kind}）缺少 target 群体编号")
        object.__setattr__(rec, "target", target)  # frozen dataclass 内部补字段
    if kind == "exact":
        value = _as_int(rec_raw.get("value"), f"记录 {rid} value")
        _check_bounded(value, f"记录 {rid} value")
        object.__setattr__(rec, "value", value)
    elif kind == "interval":
        lo = _as_int(rec_raw.get("lo"), f"记录 {rid} lo")
        hi = _as_int(rec_raw.get("hi"), f"记录 {rid} hi")
        if lo > hi:
            raise FixtureError(f"记录 {rid} 区间下界大于上界")
        _check_bounded(lo, f"记录 {rid} lo")
        _check_bounded(hi, f"记录 {rid} hi")
        object.__setattr__(rec, "lo", lo)
        object.__setattr__(rec, "hi", hi)
    elif kind == "suppressed":
        threshold = _as_int(rec_raw.get("threshold"), f"记录 {rid} threshold")
        # 阈值是“小于阈值”的分界：阈值本身可取 1..7（t=7 等价于域内全部被抑制）。
        if not (1 <= threshold <= VALUE_MAX + 1):
            raise FixtureError(f"记录 {rid} threshold={threshold} 超出 [1, 7]")
        object.__setattr__(rec, "threshold", threshold)
    elif kind == "union_total":
        groups = rec_raw.get("groups")
        if not isinstance(groups, list) or not groups:
            raise FixtureError(f"并集记录 {rid} 必须给出非空 groups 列表")
        gids = tuple(str(g) for g in groups)
        if len(set(gids)) != len(gids):
            raise FixtureError(f"并集记录 {rid} groups 重复：{gids}")
        value = _as_int(rec_raw.get("value"), f"记录 {rid} union value")
        if value < 0:
            raise FixtureError(f"并集记录 {rid} value 不能为负")
        object.__setattr__(rec, "groups", gids)
        object.__setattr__(rec, "value", value)
    return rec


def load_declaration(path: str | Path) -> Declaration:
    """读取并校验测试声明 JSON，返回 :class:`Declaration`。"""
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FixtureError(f"找不到声明文件：{p}") from exc
    except json.JSONDecodeError as exc:
        raise FixtureError(f"声明 JSON 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise FixtureError("声明顶层必须是 JSON 对象")

    decl_id = str(data.get("declaration_id", p.stem))
    title = str(data.get("title", decl_id))

    groups_raw = data.get("groups")
    if not isinstance(groups_raw, list) or not groups_raw:
        raise FixtureError("声明必须包含非空 groups 列表")
    if len(groups_raw) > MAX_GROUPS:
        raise FixtureError(f"基本群体数 {len(groups_raw)} 超过夹具限制 {MAX_GROUPS}")
    groups = tuple(_parse_group(g) for g in groups_raw)
    gids = {g.gid for g in groups}
    if len(gids) != len(groups):
        raise FixtureError("群体 id 必须唯一")

    dictionary = data.get("group_dictionary", {}) or {}
    overlaps_raw = dictionary.get("overlaps", []) or []
    if not isinstance(overlaps_raw, list):
        raise FixtureError("group_dictionary.overlaps 必须是列表")
    edges: list[OverlapEdge] = []
    edge_pairs: set[tuple[str, str]] = set()
    for i, e in enumerate(overlaps_raw, start=1):
        eid = str(e.get("id", f"E{i}"))
        a, b = str(e.get("a", "")), str(e.get("b", ""))
        if a not in gids or b not in gids:
            raise FixtureError(f"重叠边 {eid} 引用了未知群体：{a}, {b}")
        if a == b:
            raise FixtureError(f"重叠边 {eid} 不能是自环")
        pair = tuple(sorted((a, b)))
        if pair in edge_pairs:
            raise FixtureError(f"重叠边 {eid} 与已有边重复：{pair}")
        edge_pairs.add(pair)
        edges.append(
            OverlapEdge(
                eid=eid,
                a=a,
                b=b,
                shared_scope=str(e.get("shared_scope", "")),
                shared_variable=str(e.get("shared_variable", "")),
            )
        )

    existing_raw = data.get("existing_releases", []) or []
    if not isinstance(existing_raw, list):
        raise FixtureError("existing_releases 必须是列表")
    if len(existing_raw) > MAX_EXISTING_CONSTRAINTS:
        raise FixtureError(
            f"既有发布约束 {len(existing_raw)} 条超过夹具限制 {MAX_EXISTING_CONSTRAINTS}"
        )
    existing = tuple(
        _parse_record(r, rid_default=f"B{i}", table="既有公开表", seq=None)
        for i, r in enumerate(existing_raw, start=1)
    )

    new_table = data.get("new_public_table", {}) or {}
    fields_raw = new_table.get("fields", []) or []
    if not isinstance(fields_raw, list) or not fields_raw:
        raise FixtureError("new_public_table.fields 必须是非空列表")
    if len(fields_raw) > MAX_CANDIDATE_FIELDS:
        raise FixtureError(f"候选字段 {len(fields_raw)} 个超过夹具限制 {MAX_CANDIDATE_FIELDS}")
    fields: list[Record] = []
    seen_seqs: set[int] = set()
    for i, r in enumerate(fields_raw, start=1):
        seq = _as_int(r.get("seq", i), f"候选字段第 {i} 个 seq")
        if not (1 <= seq <= MAX_CANDIDATE_FIELDS):
            raise FixtureError(f"候选字段 seq={seq} 超出 1..{MAX_CANDIDATE_FIELDS}")
        if seq in seen_seqs:
            raise FixtureError(f"候选字段编号 seq={seq} 重复")
        seen_seqs.add(seq)
        new_table_label = str(
            new_table.get("title") or new_table.get("table_id") or "新公开表"
        )
        fields.append(
            _parse_record(r, rid_default=f"F{seq}", table=new_table_label, seq=seq)
        )
    fields = tuple(sorted(fields, key=lambda f: f.seq or 0))
    for rec in (*existing, *fields):
        if rec.kind in ("exact", "interval", "suppressed") and rec.target not in gids:
            raise FixtureError(f"记录 {rec.rid} 引用未知群体 {rec.target}")
        if rec.kind == "union_total":
            missing = [g for g in rec.groups if g not in gids]
            if missing:
                raise FixtureError(f"并集记录 {rec.rid} 引用未知群体：{missing}")

    policy = data.get("policy", {}) or {}
    return Declaration(
        declaration_id=decl_id,
        title=title,
        groups=groups,
        edges=tuple(edges),
        existing=existing,
        fields=fields,
        policy_rule=str(policy.get("rule", "")),
        tie_break=str(policy.get("tie_break", "")),
        raw=data,
    )
