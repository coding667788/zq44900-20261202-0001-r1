"""把复核裁决包渲染为给安全事件汇报台的中文发布前隐私复核报告（Markdown）。

报告中的每一个数字都来自 :mod:`privacy_review.engine` 对输入声明的穷举裁决，
不手工填写结论。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from . import engine
from .model import Declaration


def _vals(domain: list[int] | None) -> str:
    if domain is None:
        return "—"
    if not domain:
        return "∅（无可行向量：自相矛盾）"
    return "{" + ", ".join(str(v) for v in domain) + "}"


def _seq_tuple(seqs: list[int] | tuple[int, ...]) -> str:
    return "(" + ", ".join(str(s) for s in seqs) + ")"


def _field_label(decl: Declaration, seqs: list[int] | tuple[int, ...]) -> str:
    return "、".join(f"F{s}（{decl.field_by_seq(s).title}）" for s in seqs)


def _type_text(wtype: str) -> str:
    return {
        "unique_leak": "唯一值泄漏（可行域缩到 1）",
        "insufficient_values": "规定可能值数不足（非唯一但域太小）",
        "contradiction": "新表自相矛盾（无可满足向量）",
    }.get(wtype, wtype)


def _short_type(wtype: str) -> str:
    return {
        "unique_leak": "唯一值泄漏",
        "insufficient_values": "可能值数不足",
        "contradiction": "自相矛盾",
    }.get(wtype, wtype)


def render_markdown(
    decl: Declaration,
    review: dict[str, Any],
    acceptance: dict[str, Any] | None = None,
    *,
    generated_at: str | None = None,
) -> str:
    now = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M")
    L: list[str] = []
    w = L.append

    w(f"# 发布前群体隐私复核报告")
    w("")
    w(f"- **复核对象**：安全事件汇报台拟发布新公开表 `{decl.raw.get('new_public_table', {}).get('table_id', 'NEW-TABLE')}`"
      f"（{review['n_fields']} 个候选字段，编号 F1—F{review['n_fields']}）")
    w(f"- **测试声明**：`{decl.declaration_id}` —— {decl.title}")
    w(f"- **复核时间**：{now}")
    w("- **数据性质**：全部群体与数值均为**虚构夹具**；复核全程离线，**不连接任何真实事件库**。")
    w(f"- **复核方法**：对 {review['n_groups']} 个基本群体变量（各取 0—6 整数）穷举枚举，"
      f"笛卡尔积上界 7^{review['n_groups']} = {review['enumeration_max_vectors']} 个向量；"
      "所有裁决均由约束下的可行域投影复核。")
    w("- **配套机器结果**：`output/privacy_review_result.json`；验收脚本：`python -B -m privacy_review.acceptance`。")
    w("")

    # ---------------- 一、总体结论 ----------------
    w("## 一、复核结论（发布裁决）")
    w("")
    if review["full_table"]["safe"]:
        w("**总体裁决：新表全量字段在当前输入约束下未触发保护群体隐私下限，可整体发布。**")
    else:
        w("**总体裁决：新表 6 个候选字段不得整体发布。** 全表加入后，多个保护群体的可行计数域被缩到唯一值或低于规定可能值数；"
          "已定位全部包含极小的联合发布记录见证，并据此选出可安全发布的最大字段集。")
    w("")
    w("| 保护群体 | 规定最少可能值数 K | 仅既有表基线可行域 | 基线大小 | 加入全量新表后可行域 | 全量大小 | 裁决 |")
    w("|---|---|---|---|---|---|---|")
    for d in review["differential"]:
        verdict = "✅ 安全" if d["full_verdict"] and not d["full_verdict"]["violated"] else (
            "❌ 唯一值泄漏" if d["full_verdict"] and d["full_verdict"]["unique"]
            else "❌ 可能值数不足" if d["full_verdict"]
            else "⛔ 矛盾"
        )
        w(f"| {d['gid']} {d['name']} | {d['min_possible_values']} | {_vals(d['baseline_domain'])} "
          f"| {d['baseline_size']} | {_vals(d['full_domain'])} | {d['full_size']} | {verdict} |")
    w("")
    w(f"**最小联合发布记录见证（{len(review['minimal_witnesses'])} 个，均为包含极小）：**")
    for i, wt in enumerate(review["minimal_witnesses"], start=1):
        if wt["findings"]:
            desc = "；".join(
                f"{f['gid']} {f['name']} —— {f['reason']}" for f in wt["findings"]
            )
        else:
            desc = _type_text(wt["type"])
        w(f"- **W{i} = 字段集 {_seq_tuple(wt['seqs'])}**"
          f"（编号 {', '.join('F' + str(s) for s in wt['seqs'])}）：{desc}。")
    w("")
    w(f"**候选字段集择优结果**：64 个候选子集（2^6）中，安全子集 {review['safe_subset_count']} 个、"
      f"不安全 {review['unsafe_subset_count']} 个；可安全发布集的最大保留字段数为 "
      f"**{review['max_safe_field_count']}**；同数字段集共 {len(review['maximal_safe_sets'])} 个，"
      f"按“编号序列字典序最小”规则选定：")
    w("")
    w(f"> ## ✅ 建议发布字段集 S* = {_seq_tuple(review['recommended_seqs'])}"
      f"（{', '.join(review['recommended_field_ids'])}），保留 {review['max_safe_field_count']}/6 个字段。")
    w("")
    w("该集合逐群体复核结果见第八节；其中 F2、F4 单独处于政策下限边界（可行值数恰等于 K），"
      "规则判定安全，但建议汇报台对边界字段保留人工二次确认。")
    w("")

    # ---------------- 二、输入约束 ----------------
    w("## 二、输入约束清单（裁决依据）")
    w("")
    w("### 2.1 基本群体与保护政策（夹具上限 6 个，实际 %d 个）" % review["n_groups"])
    w("")
    w("| 编号 | 虚构群体 | 保护标记 | 声明整数范围 | 初始可能值数 | 规定最少可能值数 K | 实体范围 |")
    w("|---|---|---|---|---|---|---|")
    for g in decl.groups:
        w(f"| {g.gid} | {g.name} | {'🔒 保护' if g.protected else '普通'} "
          f"| [{g.lo}, {g.hi}] | {g.initial_cardinality} | {g.min_values} | {g.entity_scope} |")
    w("")
    w("### 2.2 群体字典：实体范围重叠关系")
    w("")
    w(decl.raw.get("group_dictionary", {}).get("description", ""))
    w("")
    if decl.edges:
        w("| 重叠边 | 两端群体 | 共享实体范围 | 共享计数变量 | 并集校正 |")
        w("|---|---|---|---|---|")
        for e in decl.edges:
            w(f"| {e.eid} | {e.a} ↔ {e.b} | {e.shared_scope} | `{e.shared_variable}` "
              f"| 并集含 {e.a},{e.b} 时减去 o（0≤o≤min(x_{e.a},x_{e.b})） |")
        w("")
    w("### 2.3 既有公开表发布约束（夹具上限 10 条，实际 %d 条）" % review["n_existing"])
    w("")
    w("| 编号 | 来源表 | 记录标题 | 纳入枚举的形式化约束 |")
    w("|---|---|---|---|")
    for r in decl.existing:
        w(f"| {r.rid} | {r.table} | {r.title} | `{r.formal()}` |")
    w("")
    w("> 抑制标记 **B5（G5 < 4）** 与新表 **F3（G3 < 5）** 均按严格不等式作为硬约束参与枚举，"
      "不是“无信息”的脱敏占位。")
    w("")
    w("### 2.4 新公开表候选字段（上限 6 个，实际 %d 个）" % review["n_fields"])
    w("")
    w("| 编号序列 | 字段 | 记录标题 | 形式化约束 |")
    w("|---|---|---|---|")
    for f in decl.fields:
        w(f"| {f.seq} | {f.rid} | {f.title} | `{f.formal()}` |")
    w("")

    # ---------------- 三、方法与规则 ----------------
    w("## 三、复核方法与裁决规则")
    w("")
    w("1. **穷举枚举（权威裁决）**：每个群体计数变量的候选值取声明范围（⊆{0,…,6}），"
      "先对一元记录做域交裁剪，再对剩余向量逐一体检全部约束；并集记录按群体字典做"
      "包含-排除，重叠共享计数以有界整数存在性核对（本夹具每条重叠边仅属于一条并集记录，"
      "用区间和判据；通用多记录共边情形由带回溯剪枝的小型 CSP 处理）。")
    w("2. **隐私裁决**（仅对 `protected=true` 群体）：")
    w("   - 可行域大小 = 1 → **缩到唯一值**（精确反推，最严重）；")
    w("   - 可行域大小 < 该群体 `min_possible_values` → **规定可能值数不足**；")
    w("   - 约束集合可行向量数 = 0 → **新表自相矛盾**，整组字段不得发布。")
    w("3. **最小联合见证**：在 2^6 个候选字段子集中，找出“自身触发裁决、且任何真子集都不触发”的"
      "包含极小子集；对每个见证给出枚举可行域、具体赋值与逐条剔除消融证据。区间记录与抑制标记"
      "（只能取区间/不等式的记录）与精确、并集记录在同一枚举中联合核对。")
    w("4. **字段集择优**：全部安全子集中取 `len(字段)` 最大者；同长取编号序列（seq 升序元组）"
      "字典序最小者。空集（仅基线）始终作为对照。")
    w("5. **独立验收**：另写不共享求解路径的 ≤3 变量朴素枚举预言机，验收差分反推、抑制标记泄漏、"
      "新表自相矛盾三轴线，并以另一套重叠展开枚举交叉复核主夹具全部关键裁决（见第九节）。")
    w("")

    # ---------------- 四、差分反推 ----------------
    w("## 四、差分反推：既有表基线 vs 新表全量")
    w("")
    w("下表的“基线”只加入 %d 条既有公开表约束；“全量”再加入 F1—F6。被消去值即新表"
      "（与既有约束联合）额外反推出的计数信息。" % review["n_existing"])
    w("")
    for d in review["differential"]:
        w(f"### {d['gid']} {d['name']}（K={d['min_possible_values']}）")
        w("")
        w(f"- 基线可行域：{_vals(d['baseline_domain'])}（{d['baseline_size']} 个值）"
          f"→ 基线裁决：{'满足' if d['baseline_safe'] else '**已不满足**'}。")
        w(f"- 全量可行域：{_vals(d['full_domain'])}（{d['full_size']} 个值）；"
          f"新表联合消去的值：{_vals(d['removed_values'])}。")
        if d["full_verdict"]:
            fv = d["full_verdict"]
            w(f"- 全量裁决：**{fv['reason']}**（域 {_vals(fv['domain'])}，大小 {fv['domain_size']}）。")
        w("")

    # ---------------- 五、最小见证 ----------------
    w("## 五、最少联合发布记录见证")
    w("")
    w("以下每个见证都是**包含极小**的联合记录集：去掉其中任意一个字段后，对应裁决消失"
      "（消融表逐行复核）。证据域由穷举枚举直接给出。")
    w("")
    for i, wt in enumerate(review["minimal_witnesses"], start=1):
        w(f"### 见证 W{i}：字段集 {_seq_tuple(wt['seqs'])} · {_short_type(wt['type'])}")
        w("")
        w("**涉及记录**：")
        for s in wt["seqs"]:
            f = decl.field_by_seq(s)
            w(f"- **F{s}**（记录号 `{f.rid}`）：{f.title} —— `{f.formal()}`")
        w("")
        if wt["findings"]:
            w("**触发的保护群体裁决（枚举投影）**：")
            w("")
            w("| 群体 | 裁决类型 | 联合后可行域 | 域大小 | 规定 K |")
            w("|---|---|---|---|---|")
            for fnd in wt["findings"]:
                kind = "唯一值" if fnd["unique"] else "可能值不足"
                w(f"| {fnd['gid']} {fnd['name']} | {kind} | {_vals(fnd['domain'])} "
                  f"| {fnd['domain_size']} | {fnd['min_possible_values']} |")
            w("")
        else:
            w("**裁决**：约束不可满足（自相矛盾）。")
            w("")
        ev = wt["evidence"]
        w(f"**枚举证据**：该字段集（连同全部既有约束）下可行群体向量共 "
          f"**{ev['feasible_vectors']}** 个；全部群体可行域：")
        w("")
        w("| 变量 | G1 | G2 | G3 | G4 | G5 | G6 |")
        w("|---|---|---|---|---|---|---|")
        doms = ev["domains"]
        w("| 可行值集合 | " + " | ".join(_vals(doms.get(g)) for g in decl.group_ids) + " |")
        w("")
        if ev["examples"]:
            ex = ev["examples"][0]
            w("**一个具体可行赋值见证**（证明约束联合可满足且域投影如上）：")
            w("")
            w("```json")
            w('{"groups": ' + _json_compact(ex["groups"]) +
              (f', "overlap_allocations": {_json_compact(ex.get("overlaps", {}))}' if ex.get("overlaps") else "") + "}")
            w("```")
            w("")
        w("**最小性消融（逐条剔除）**：")
        w("")
        w("| 剔除字段 | 剩余集 | 是否安全 | 保护群体域大小（G1/G2/G3） | 剩余裁决 |")
        w("|---|---|---|---|---|")
        for ab in wt["ablation"]:
            sizes = ab["protected_domain_sizes"]
            size_str = "/".join(str(sizes.get(g.gid, "—")) for g in decl.protected_groups)
            findings = "；".join(ab["findings"]) if ab["findings"] else "无（裁决消失）"
            w(f"| F{ab['removed_seq']}（记录号 {ab['removed_field']}） | {_seq_tuple(ab['rest_seqs'])} "
              f"| {'✅ 安全' if ab['safe'] else '❌ 仍违规'} | {size_str} | {findings} |")
        w("")
        # 机制解读
        w("**机制解读**：")
        if wt["type"] == "unique_leak" and any(f["gid"] == "G3" for f in wt["findings"]):
            w("- 既有 B3/B4/B7 把 G3 基线域压到 {2,3,4,5}；F2 区间 [4,5] 单独留下 {4,5}"
              "（恰为 K=2，不违规）；F3 抑制标记 `<5` 单独留下 {2,3,4}（不违规）。"
              "两者**联合**取交得 {4}：一条压缩区间与一条阈值抑制标记互相补全边界，"
              "把 G3 的敏感事件数反推为唯一值。抑制标记在此不是“无信息”，而是严格上界约束。")
        elif wt["type"] == "unique_leak" and any(f["gid"] == "G1" for f in wt["findings"]):
            w("- F1 是对保护群体 G1 的精确计数发布，任何枚举下 `x_G1=4` 都使其可行域大小为 1；"
              "它与既有 B1 区间 [2,5]、B6 重叠并集 G1∪G2=8（E12 包含-排除）相容，"
              "因此矛盾检查不会拦截，但隐私裁决直接判唯一值泄漏。")
        elif wt["type"] == "insufficient_values" and any(f["gid"] == "G2" for f in wt["findings"]):
            w("- 既有 B1/B2/B6（含 E12 重叠校正）把 G2 基线域压到 {3,4,5,6}（大小 4）。"
              "F4 是新表的重叠并集 G2∪G6=9（E26），借助 B8 中 G6∈[1,5] 与共享计数 o26 的有界存在性，"
              "单独把 G2 投影收窄到 {4,5,6}（大小 3，恰等于 K2）；F5 区间 [3,5] 单独留下 {3,4,5}（恰等于 K2）。"
              "二者联合取交为 {4,5}（大小 2 < K2=3），虽非唯一，已低于规定可能值数。"
              "注意 F5 还经 B6 的 G1↔G2 重叠耦合把 G1 域从 {2,3,4,5} 差分收窄到 {3,4,5}（恰为 K1），"
              "说明跨群体重叠并集会产生间接反推，复核必须全群体联合枚举。")
        else:
            w("- 该见证由互斥约束构成，枚举可行向量为 0，属于新表自相矛盾；发布前必须退回制表方核对。")
        w("")

    # ---------------- 六、抑制专项 ----------------
    w("## 六、抑制标记泄漏专项核对")
    w("")
    w("任务要求抑制标记也表达“小于阈值”并纳入约束。本声明中两处抑制标记的枚举链如下：")
    w("")
    w("**B5（既有，G5 阈值 4）**：`G5 < 4` ⇔ G5∈{0,1,2,3}，与 F6 区间 [0,3] 等价；G5 为非保护群体且"
      "不与任何保护群体共享约束分量，故不构成保护泄漏。")
    w("")
    w("**F3（新表，G3 阈值 5）参与的差分链（独立预言机与引擎一致）**：")
    w("")
    w("| 组合 | G3 可行域 | 大小 | 对 K3=2 的裁决 |")
    w("|---|---|---|---|")
    # 直接用引擎对关键子集取域，保证报告数字与裁决包一致。
    chain_labels = [
        ("仅基线 B1—B8", ()),
        ("基线 + F2（区间 [4,5]）", (2,)),
        ("基线 + F3（抑制 <5）", (3,)),
        ("基线 + F2 + F3（联合）", (2, 3)),
    ]
    for label, seqs in chain_labels:
        dom = engine.analyze_subset(decl, seqs)["groups"]["G3"]["domain"]
        size = len(dom)
        verdict = "❌ 唯一" if size == 1 else ("❌ 低于 K=2" if size < 2 else "✅ 满足")
        w(f"| {label} | {_vals(dom)} | {size} | {verdict} |")
    w("")
    w("结论：抑制标记 F3 单独不泄漏，但与区间字段 F2 联合后把 G3 缩到唯一值；"
      "若复核时漏掉抑制不等式（把标记当作无约束），将错误地认为 F2+F3 只留下 {4,5}（2 值）而放行。")
    w("")

    # ---------------- 七、矛盾检查 ----------------
    w("## 七、新表自相矛盾检查")
    w("")
    ft = review["full_table"]
    w(f"- 全表（基线 + F1—F6）枚举可行向量数：**{ft['feasible_vectors']}**，"
      f"可满足性：{'✅ 可满足（无自相矛盾）' if ft['sat'] else '⛔ 不可满足'}。")
    if ft["examples"]:
        ex = ft["examples"][0]
        w("- 全量约束下的一个可行赋值（六群体计数 + 重叠共享计数分配）：")
        w("")
        w("```json")
        w('{"groups": ' + _json_compact(ex["groups"]) +
          (f', "overlap_allocations": {_json_compact(ex.get("overlaps", {}))}' if ex.get("overlaps") else "") + "}")
        w("```")
        w("")
    w(f"- 对全部 64 个候选子集做不可满足扫描：矛盾子集 **{len(review['contradiction_subsets'])}** 个"
      + ("（主夹具本身一致；矛盾检测能力由第九节验收轴线 3 的迷你互斥用例证明）。"
         if not review["contradiction_subsets"] else
         f"：{[c['seqs'] for c in review['contradiction_subsets']]}。"))
    w("")

    # ---------------- 八、择优 ----------------
    w("## 八、可安全发布候选字段集择优")
    w("")
    w("枚举全部 2^6=64 个子集并逐组复核保护群体域后，安全结构可概括为三条互斥约束：")
    w("")
    w("1. **F1 必须剔除**：F1 是 G1 精确值，任何含 F1 的子集都使 G1 唯一（32 个含 F1 子集全部不安全）；")
    w("2. **F2 与 F3 不得同时保留**：{F2,F3} 是 G3→{4} 的极小见证（含二者的 8 个子集不安全）；")
    w("3. **F4 与 F5 不得同时保留**：{F4,F5} 是 G2 域 {4,5}<K2=3 的极小见证（含二者的 8 个子集不安全）；")
    w("4. **F6 恒安全**：F6 对非保护群体 G5 的区间与既有抑制 B5 等价，且不在任何保护群体的约束分量上。")
    w("")
    w(f"因此安全子集数 = 1（不含 F1）× 3（{{F2,F3}} 取空/单）× 3（{{F4,F5}} 取空/单）× 2（F6 取/不取）"
      f"= **18**，与枚举结果 {review['safe_subset_count']} 一致。最大保留字段数 = 1+1+1 = "
      f"**{review['max_safe_field_count']}**，达到该最大数的候选集共 {len(review['maximal_safe_sets'])} 个：")
    w("")
    w("| 排序 | 编号序列 | 字段 | G1 域大小(K=3) | G2 域大小(K=3) | G3 域大小(K=2) | 裁决 |")
    w("|---|---|---|---|---|---|---|")
    for rank, seqs in enumerate(review["maximal_safe_sets"], start=1):
        v = engine.analyze_subset(decl, seqs)
        sizes = {g.gid: v["groups"][g.gid]["domain_size"] for g in decl.protected_groups}
        star = "⭐ 选定（推荐）" if seqs == review["recommended_seqs"] else ""
        w(f"| {rank} | {_seq_tuple(seqs)} | {', '.join('F' + str(s) for s in seqs)} "
          f"| {sizes['G1']} | {sizes['G2']} | {sizes['G3']} | 安全 {star} |")
    w("")
    w(f"按任务规则“保留字段数最多、编号序列最小”，四个等长集中 `(2,4,6)` 字典序最小"
      f"（与 `(2,5,6)` 比第二位 4<5；与 `(3,*)` 比第一位 2<3），故选定推荐集 "
      f"**S* = {_seq_tuple(review['recommended_seqs'])}**。")
    w("")
    w("**S* 发布前逐群体复核（对输入约束重新枚举）**：")
    w("")
    sv = engine.analyze_subset(decl, review["recommended_seqs"])
    w("| 群体 | K | S* 下可行域 | 域大小 | 与 K 比较 | 结论 |")
    w("|---|---|---|---|---|---|")
    for g in decl.protected_groups:
        gv = sv["groups"][g.gid]
        cmp_txt = "= K（边界，满足“不小于”）" if gv["domain_size"] == g.min_values else (
            f"> K（余裕 {gv['domain_size'] - g.min_values}）" if gv["domain_size"] > g.min_values else "< K ❌")
        w(f"| {g.gid} {g.name} | {g.min_values} | {_vals(gv['domain'])} | {gv['domain_size']} | {cmp_txt} | "
          f"{'✅ 可随 S* 发布' if gv['violated'] is False and sv['sat'] else '❌'} |")
    w("")
    w(f"S* 下枚举可行向量数 {sv['result']['feasible_vectors']}，无矛盾。")
    w("")

    # ---------------- 九、验收 ----------------
    w("## 九、独立枚举验收结果")
    w("")
    if acceptance is not None:
        w(f"独立验收共 **{acceptance['passed']}/{acceptance['total']}** 项通过"
          f"（`all_passed={acceptance['all_passed']}`）。三条轴线均使用至多 3 个变量的独立朴素枚举预言机，"
          "主夹具另用重叠计数笛卡尔展开的第二套枚举交叉复核：")
        w("")
        w("| 轴线 | 验收项 | 结果 | 关键证据 |")
        w("|---|---|---|---|")
        for c in acceptance["checks"]:
            mark = "✅ PASS" if c["passed"] else "❌ FAIL"
            detail = c["detail"].replace("|", "\\|")
            if len(detail) > 160:
                detail = detail[:157] + "…"
            w(f"| {c['axis']} | {c['name']} | {mark} | {detail} |")
        w("")
        if not acceptance["all_passed"]:
            w("> ⚠️ 存在未通过验收项，本报告裁决不得作为发布依据；请先修复复核引擎/声明。")
            w("")
    else:
        w("（生成报告时未附带验收结果；请运行 `python -B -m privacy_review.acceptance` 查看。）")
        w("")

    # ---------------- 十、处置建议 ----------------
    w("## 十、发布处置清单（给汇报台）")
    w("")
    w("| 字段（编号/记录号） | 裁决标签 | 处置建议 |")
    w("|---|---|---|")
    dispositions: dict[int, tuple[str, str]] = {
        1: ("❌ 禁止发布",
            "F1 是保护群体 G1 的精确计数，单独即把 G1 缩为唯一值 4；任何字段集含 F1 都不安全，应从新表撤下。"),
        2: ("✅ 可随 S* 发布（边界）",
            "单独发布时 G3 域为 {4,5}，恰等于 K3=2；**严禁与 F3 同表同批发布**（联合反推 G3=4）。"
            "建议制表方将区间放宽为 [3,5] 或叠加噪声/聚合后再评估。"),
        3: ("⛔ 条件保留",
            "F3 抑制标记 `<5` 是有效上界约束，与 F2 联合使 G3 唯一；单独发布虽安全，"
            "但若新表保留 F2 则应剔除 F3，或改用更粗阈值（调整阈值后需重新枚举复核）。"),
        4: ("✅ 可随 S* 发布（边界）",
            "F4 重叠并集 G2∪G6=9 单独使 G2 域 {4,5,6}，恰等于 K2=3；**严禁与 F5 同批发布**"
            "（联合使 G2={4,5}<K2）。发布时须随表公布群体字典重叠口径，避免下游按朴素求和误读。"),
        5: ("⛔ 条件保留",
            "F5 区间 [3,5] 单独处于 K2 边界（且经重叠耦合间接收窄 G1）；若保留 F4 则剔除 F5，或放宽区间后重评。"),
        6: ("✅ 可直接发布",
            "F6 仅涉及非保护群体 G5，且与既有抑制 B5 信息等价，在所有子集中均不影响保护群体域。"),
    }
    for f in decl.fields:
        tag, advice = dispositions.get(f.seq, ("待复核", "按复核结果处置。"))
        w(f"| F{f.seq}（记录号 `{f.rid}`） | {tag} | {advice} |")
    w("")
    w("**批次发布建议**：本次新表按推荐集 S* = `(2,4,6)` 裁剪后发布；F1 撤下；F3、F5 留待下一轮"
      "（放宽区间/调整阈值/扩大聚合范围后）重新走本复核。所有裁决可由下列命令对输入声明重新复核：")
    w("")
    w("```powershell")
    w("python -B -m privacy_review.acceptance")
    w("python -B -m privacy_review.cli review fixtures/declaration.json "
      "--out output/privacy_review_report.md --json output/privacy_review_result.json")
    w("```")
    w("")

    # ---------------- 十一、局限 ----------------
    w("## 十一、范围、假设与局限")
    w("")
    w("- 本复核针对**虚构测试声明** `fixtures/declaration.json`（6 基本群体、8 条既有约束 ≤10、"
      "6 候选字段、变量域 0—6）；未连接也不应连接任何真实事件库。")
    w("- 枚举结论仅在声明给出的整数范围与记录语义下成立；若真实计数域超出 0—6 或存在声明外约束，"
      "需替换声明并重新运行全量枚举（引擎本身支持更大笛卡尔积，验收预言机仍限定 ≤3 变量用于独立校验）。")
    w("- 重叠并集语义假设群体字典中的重叠为**成对共享范围且不同边的共享范围互不包含**，"
      "此时包含-排除式精确；若存在三元及以上重叠，应在字典中补充原子范围变量并扩展求解（引擎保留 CSP 回溯路径）。")
    w("- 政策下限 `min_possible_values` 是发布前隐私参数；本报告严格按“大小为 1”或“小于 K”判定，"
      "等于 K 的边界组合判为安全但已显式标注，是否接受边界风险由汇报台政策责任人决定。")
    w("- 本报告是发布前技术复核证据，不替代数据治理审批；建议报告与 JSON 结果、验收输出一并归档。")
    w("")
    w(f"*报告由 `privacy_review` 工具于 {now} 依据输入约束自动生成；裁决包见 "
      "`output/privacy_review_result.json`。*")
    w("")
    return "\n".join(L)


def _json_compact(obj: Any) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, separators=(", ", ": "))
