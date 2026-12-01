---
name: privacy-review-desk-task
description: 安全汇报台群体隐私复核任务的交付结构、关键裁决与复现命令
metadata:
  type: project
---

工作区 `zq44900-20261202-0001-r1-work`（任务日期 2026-12-02）按 `task/PROMPT.txt` 构建了纯离线的「多份安全统计发布群体隐私复核」工具与虚构夹具，未连接任何真实事件库。

- 代码在 `privacy_review/`：`model.py`（声明 schema 与夹具硬限制校验：6 群体 / 10 既有约束 / 变量 0—6 / 6 候选字段）、`engine.py`（对 6 群体变量穷举枚举 ≤7^6；exact/interval/suppressed 严格不等式 `<t>`；union_total 按群体字典重叠做包含-排除 + 共享计数有界存在性；包含极小违规见证；安全子集按“字段数最多、seq 元组字典序最小”择优）、`acceptance.py`（不共享求解路径的 ≤3 变量朴素枚举预言机，三轴线 + 主夹具第二套重叠展开交叉复核，共 39 项检查）、`report.py`（中文报告渲染）、`cli.py`。验收入口另有 `tests/run_acceptance.py`。
- 夹具 `fixtures/declaration.json`：6 群体（G1/G2/G3 保护，K=3/3/2）、8 条既有约束 B1–B8、3 条重叠边 E12/E34/E26、6 候选字段 F1–F6。
- 已验证裁决：全表不可整体发布；极小见证 W1={F1}→G1={4} 唯一；W2={F2,F3}（区间[4,5] ∩ 抑制 G3<5）→G3={4} 唯一；W3={F4,F5}（重叠并集 G2∪G6=9 + 区间[3,5]）→G2={4,5}，2 值<K2=3。64 子集中 18 安全；4 个最大安全集 `(2,4,6)/(2,5,6)/(3,4,6)/(3,5,6)`，选定 **S*=(2,4,6)**（F2/F4 处于 K 边界）。全表可满足（36 向量），主夹具无矛盾；矛盾检测由验收迷你用例证明。
- 交付物：`output/privacy_review_report.md`（正式复核报告）、`output/privacy_review_result.json`（裁决包）、`output/acceptance_evidence.json`（验收证据）、`README.md`。
- 复现（工作区根目录， assigned Python 3.12：`D:\Zhongqiang-20261202-vsi0wxz6\runtime\python\python.exe`）：`python -B -m privacy_review.acceptance`（应 39/39）；`python -B -m privacy_review.cli review fixtures/declaration.json --out output/privacy_review_report.md --json output/privacy_review_result.json`。注意该 harness 下 `python -I -m privacy_review.cli` 会因 cwd 不入 path 而 ModuleNotFoundError，普通 `-B` 即可。

**Why:** 报告数字全部由引擎从 JSON 生成，后续改夹具或语义时应重跑命令再交付，不要手改报告。
**How to apply:** 迭代时改 `fixtures/declaration.json` 或引擎/报告代码，重跑两条命令并保持验收全绿；若新增验收轴线，在 `acceptance.py` 的 CheckList 中追加。
