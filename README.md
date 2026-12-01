# 多份安全统计发布的群体隐私复核（离线虚构夹具）

给「安全事件汇报台」的发布前群体隐私复核工具与测试声明。全部数据为虚构，
**不连接任何真实事件库**；裁决由对输入约束的穷举整数枚举产生，并由独立
≤3 变量枚举预言机验收。

## 任务对应关系

| 任务要求 | 本仓库实现 |
|---|---|
| 少量虚构群体，计数只知有限整数范围 | `fixtures/declaration.json` 的 `groups[].range`（6 群体，域 ⊆ 0—6） |
| 既有公开表：并集总数 / 压缩区间 / 阈值抑制标记 | `existing_releases`：B1–B8，含 `interval`、`suppressed`、`union_total` |
| 抑制标记表达“小于阈值”，必须纳入约束 | 引擎把 `suppressed` 编译为严格不等式 `x < threshold`（即 `x ≤ t-1`） |
| 群体字典说明实体范围重叠 | `group_dictionary.overlaps`（E12/E34/E26），并集按包含-排除 + 共享计数有界存在性核对 |
| 新表是否把保护群体缩到唯一值或小于规定可能值数 | `engine.analyze_declaration` 对每个保护群体投影可行域，判 `size==1` 或 `size < min_possible_values` |
| 输出最少的联合发布记录见证，区间记录可一起核对 | 枚举 2^6 子集求**包含极小违规见证**，附可行域、赋值、逐条消融证据（报告第五节、JSON `minimal_witnesses`） |
| 多个安全候选字段集时取字段最多、编号序列最小 | 全部安全子集按 `(-字段数, seq元组)` 取最小；本次结果 `(2,4,6)` |
| 所有裁决对输入约束复核 | 报告由引擎从 JSON 重新生成；`acceptance.py` 用独立枚举交叉复核 64 子集关键裁决 |
| 夹具限制 6 群体 / 10 约束 / 变量 0—6 / 6 字段 | `model.py` 加载时强制校验；主夹具为 6 群体、8 既有约束、6 候选字段 |
| ≤3 变量独立枚举验收三轴线 | `privacy_review/acceptance.py`：差分反推、抑制标记泄漏、新表自相矛盾（39 项检查） |

## 目录

```
privacy_review/
  model.py        声明 schema、夹具限制校验、记录语义形式化
  engine.py       穷举枚举求解、域投影、极小见证、子集择优、差分
  acceptance.py   独立 ≤3 变量枚举预言机 + 三轴线 + 主夹具交叉复核
  report.py       中文 Markdown 复核报告渲染
  cli.py          命令行入口（review / acceptance）
fixtures/
  declaration.json  主测试声明（PRIV-REVIEW-FIX-001）
tests/
  run_acceptance.py  验收入口
output/
  privacy_review_report.md    生成的发布前隐私复核报告（交付物）
  privacy_review_result.json  机器可读裁决包
```

## 运行（Python 3.12，仅标准库）

```powershell
# 1) 独立枚举验收（39 项，全部应 PASS，退出码 0）
python -B -m privacy_review.acceptance
# 或：python -B tests/run_acceptance.py

# 2) 重新生成复核报告与 JSON 裁决包（默认附带运行验收）
python -B -m privacy_review.cli review fixtures/declaration.json `
  --out output/privacy_review_report.md `
  --json output/privacy_review_result.json

# 3) 只跑验收子命令
python -B -m privacy_review.cli acceptance
```

## 本次夹具的裁决摘要（由枚举得出，非手工填写）

- 既有 8 条约束的基线可行域：G1={2,3,4,5}（K=3，安全）、G2={3,4,5,6}（K=3，安全）、
  G3={2,3,4,5}（K=2，安全）——既有发布恰好把保护群体压在政策边界附近。
- 新表全量 F1–F6：**不可整体发布**，三个包含极小见证：
  - **W1={F1}**：F1 精确发布 G1=4 → G1 唯一值 {4}；
  - **W2={F2,F3}**：区间 G3∈[4,5] 与抑制标记 G3<5 联合取交 → G3={4} 唯一
    （单字段分别留下 {4,5}、{2,3,4}，均不违规，故为极小联合见证）；
  - **W3={F4,F5}**：重叠并集 G2∪G6=9（E26）与区间 G2∈[3,5] 联合 → G2={4,5}，
    2 个可能值 < 规定 K2=3（非唯一但不足）；F5 还经 E12 重叠耦合把 G1 收到 {3,4,5}（恰为 K1）。
- 全表可满足（36 个可行向量），**无自相矛盾**；矛盾检测由验收轴线 3 的互斥迷你用例证明。
- 64 个子集中 18 个安全；最大可保留 3 字段；4 个最大集为
  `(2,4,6)、(2,5,6)、(3,4,6)、(3,5,6)`，按编号序列字典序选定 **S\*=(2,4,6)**
  （发布 F2、F4、F6；F2/F4 处于 K 边界，报告中已标注人工二次确认）。

## 语义与假设

- 所有变量为整数且范围在 0—6；枚举是权威方法（6 变量上界 7⁶=117,649 向量），无采样、无外部依赖。
- 重叠按**成对共享范围、不同边共享范围互不包含**建模，包含-排除式精确；
  共享计数 `o_e` 满足 `0 ≤ o_e ≤ min(x_a, x_b)` 并在枚举中做有界存在性核对。
  若真实字典存在三元重叠，需扩展原子范围变量（引擎已留回溯 CSP 路径）。
- 政策参数 `min_possible_values` 为发布后可行计数域的最小基数；等于 K 判安全（边界），
  小于 K 或域大小为 1 判违规。是否接受边界风险由汇报台政策责任人决定。
- 替换 `fixtures/declaration.json` 即可对新的虚构/真实声明复用同一流程；
  按任务要求本仓库不内置、不连接任何真实事件库。
