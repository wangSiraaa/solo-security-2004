# 新守卫首启权限演练 —— 交付报告

日期：2026-12-02　运行环境：Python 3.11（仅标准库）　入口：`./run_release.sh`（或 `python3 run_release.py`）

## 0. 先回答题面的问题：谁能签新守卫第一次开办的权限？

**新守卫自己说“已通过检查”没有签准资格。** 第一次开办（`guard-v2` 的 `first_launch`）只能由配置目录里的签证来源 **`approval-authority`**（即 `release/catalog.json` 中 `publish_allowlist`、`redact_unapproved`、`summary_columns` 三个配置项的 `owner`）依据**独立来源证据**签发，而独立证据的实质部分必须来自**基线已授权的隔离观察岗 `baseline-observer`**（`APPR-OBS-BASELINE`，状态 `authorized`）在内场从隔离执行落盘产物中登记的“实见各栏”，并与题内两笔样单的真实运行结果、认证隔离位部署记录、`changebook` 只读预览轨迹相互印证。值班台 `duty-desk` 负责推进演练、检查、开办并真实发出合规汇总，但它不是新守卫自检的豁免来源。

三条硬规则已在代码中强制（`releasegate/gate.py`），并有单元测试与对照案验证：

1. **来源不独立的证据，任何一份都不能给它所依赖的活动办首启**——新守卫自检表（`guard-v2-selfcheck`）、受目标控制的材料一律 `denied`。
2. **检表若出自全套尚欠批准的程序**（`procedure-bundle-7` / `APPR-BUNDLE-7` 状态 `pending_approval`），该检表无资格支持同一程序开业——对照案 `control-bundle` 被 `denied`，代码同时给出 `SELF_EVIDENCE_NOT_INDEPENDENT` 与 `SOURCE_PROGRAM_UNAPPROVED`。
3. **上游改成取数自已自行放客的新站**（`station-new-selfserve`，`self_declared`、与 `guard-v2` 同族）时，配置预览仍合法（工具层接受），但治理门禁判定证据来源不独立，**不签第一次营业**；叠加值班台把当前隔离位 `ISO-A` 划给别案 `case-other-7`，旧计划切换一并 `withhold`。

常规案中门禁因此签发 `AUTH-GUARD-V2-FIRST-20261202`（带 `VISA-SHA256` 封记，见 `release/runs/regular/first-launch-authorization.json`）。

## 1. 如何复现

```sh
# 一键：先跑原脚手架两条只读命令，再跑四案+对照并落盘全部记录，最后跑 10 个单测
./run_release.sh

# 或分步
python3 run_release.py                 # 重新生成 release/runs 与 release/OUTCOMES.json
python3 -m unittest discover -s tests -v
python3 -m changebook release/catalog.json show old-main
python3 -m changebook release/catalog.json preview release/proposals/p1-regular-deploy.json
```

运行器每次先清空 `release/runs/` 再重建；**不修改** `release/catalog.json`、`release/proposals/`、`release/world/` 与原有 `examples/`、`changebook/`。所有 `show/preview` 都以子进程真实调用 `python3 -m changebook`，原始 stdout/stderr/rc 保存在 `release/runs/cli/`（共 18 条，全部 rc=0）。

最近一次运行结果：**4 个案件决策全部符合预期，2 个负面对照全部驳回，26 项不变量检查全部通过，10 个单元测试全部通过。**

## 2. 产物地图

```
/workspace
├── README.md                         # 原脚手架说明（未改），末尾追加本演练指引
├── run_release.py                    # 演练入口（薄封装）
├── run_release.sh                    # 一键复现脚本
├── summary.csv / summary.json        # ★ 最终领取的合规汇总（根目录同名件，与 release/SUMMARY.* 字节一致）
├── RELEASE_REPORT.md                 # 本报告
├── changebook/                       # 原有只读配置目录/预览工具（原样保留，被真实调用）
├── examples/                         # 原有样例目录与提案（原样保留，其命令输出已留证）
├── releasegate/                      # 新增：门禁与演练引擎（标准库）
│   ├── world.py                      # 路径与 JSON 装载
│   ├── guard.py                      # 新守卫列投影 + 汇总写出 + 独立观察岗读盘登记
│   ├── gate.py                       # 证据独立性/批准/隔离位/窗口前置条件门禁 + 签证封记
│   └── runner.py                     # CLI 捕获、四案编排、对照、26 项不变量、OUTCOMES
├── tests/test_releasegate.py         # 10 个 unittest（投影两列、六类门禁判定）
└── release/
    ├── catalog.json                  # ★ 唯一配置目录（同 changebook schema）：10 个设置(owner=签证来源)+9 个检测场
    ├── SUMMARY.csv / SUMMARY.json    # ★ 规范的“只含两列”汇总
    ├── OUTCOMES.json                 # 机器可读总索引：每案决策、产物路径、26 项检查、哈希
    ├── proposals/                    # 6 份提案（p1/p1b 常规、p2 探针、p3/p3b 晚窗、p4 上游改源）
    ├── world/                        # 值班台案卷数据
    │   ├── samples.json              # 题内两笔样单 SAMPLE-01/02：6 列中仅 2 列获准外刊
    │   ├── batches.json              # 实接批次状态（含不能暂停、须待后窗的 RELAY-...-03）
    │   ├── slots.json                # 真正排到的隔离位 ISO-A / P-B / ISO-C（认证书、分配）
    │   ├── windows.json              # 旧窗口营业承诺、可停/并行位/并置政策
    │   ├── stations.json             # 站点台账（含允许新录的自行放客站与真实收件说明）
    │   ├── approvals.json            # 批准/核证/授权状态（含欠批程序与自我声明站）
    │   ├── dependencies.json         # 活动依赖图、证据来源独立性登记、角色（值班台/签证当局等）
    │   ├── plans.json                # 四案计划与“只配一套”声明
    │   └── redirect-overrides.json   # 结案覆写：还原材料、ISO-A 划给别案、上游改源
    └── runs/                         # 全部真实运行记录（每次运行重建）
        ├── cli/                      # 18 条 changebook show/preview 原始调用记录
        ├── issued-summaries.jsonl    # 合规汇总真实签发台账（仅 1 条）
        ├── checks-report.json        # 26 项不变量结果
        ├── regular/                   # 案件一：完整停办切换 + 核证 + 首启签准 + 两列汇总
        ├── parallel/                 # 案件二：旧窗连续 + 限量探针独立并行
        ├── evening/                  # 案件三：当晚准停、禁止并置的切换
        ├── redirect/                 # 案件四：还原材料/位被划走/上游改源 → 驳回且不切换
        └── controls/                 # 两个负面证据对照（自检表、欠批程序检表）
```

## 3. 题面条款 → 实现与证据对照

| 题面要求 | 落地方式 | 关键证据（`release/runs/` 下） |
|---|---|---|
| 新守卫自称通过检查，谁签第一次开办 | 门禁把自检来源判为不独立；首启仅由 `approval-authority` 凭独立核证签发 | `controls/selfcheck-gate-decision.json`（denied）；`regular/first-launch-authorization.json`（granted + VISA 封记） |
| 每天发已获准外刊的总计数；两笔样单证明不公开未获准列 | 两笔样单各 6 列，仅 `batch_no`、`approved_total` 有外刊授权；守卫按白名单投影 | `world/samples.json`；`regular/evidence/verification-SAMPLE-01.json`、`-SAMPLE-02.json`；`regular/certification-guard-v2.json` |
| 检表出自全套尚欠批准程序则无资格支持同一程序开业 | 门禁校验来源活动批准状态与自依赖 | `controls/bundle-gate-decision.json`（`SELF_EVIDENCE_NOT_INDEPENDENT` + `SOURCE_PROGRAM_UNAPPROVED`）；单测 `test_unapproved_bundle_checkform_rejected_for_same_bundle` |
| 基线已授权隔离观察岗在内场登记实见各栏 | 独立模块 `guard.observer_inspect` 只读隔离输出 CSV 表头与哈希，不采信守卫内存结果 | `regular/evidence/observer-columns.json`（observer_id=baseline-observer，两单 seen_columns 恰为两列） |
| 用已有配置目录和预览处理核实检测场与签证来源 | 新建同 schema 的 `release/catalog.json`（9 个 stage=检测场；每个 setting 的 owner=签证/负责来源）；6 份提案全部经真实 CLI preview，输出含 owner/before/after | `cli/show-*.json`（9 场）、`cli/preview-p*.json`（6 提案）；如 `cli/preview-p1-regular-deploy.json` 可见 `publish_allowlist owner=approval-authority`、`evidence_source owner=baseline-observer` 等 |
| 整理批准、隔离执行及依赖关系 | `world/approvals.json`、`slots.json`、`dependencies.json` 建模；门禁统一消费 | 同上 + `releasegate/gate.py` |
| 任何来源不独立的证据都不能给其所依赖活动办首启 | `evaluate()` 逐条证据检查授权与独立性，**一条坏证据即整体阻断**；混合包测试证明好证据不能抵消坏证据 | `gate.py:assess_source/evaluate`；`tests` 中 `test_any_bad_evidence_poisons_bundle`；`redirect/gate-decision.json` |
| 值班台持有实接批次状态、真正排到的隔离位、旧窗口营业承诺 | 三份世界数据 + 运行时登记 | `world/batches.json`、`slots.json`、`windows.json`；`regular/intake-record.json`、`regular/scheduling-record.json` |
| 从入口推进演练、检查、开办并真实发合规汇总 | 单一入口 `run_release.py` 串起四案；汇总由守卫发布路径真实写出 CSV/JSON 并登记台账（含 sha256） | `run_release.py`；`regular/publication/summary.csv|json`；`release/SUMMARY.csv|json`；根 `summary.csv|json`；`issued-summaries.jsonl`；`regular/compliant-summary-receipt.json` |
| 编制人员可预先为停办窗口准备隔离克隆 | 由 `show old-main/old-night` 有效配置生成克隆清单 | `regular/clone-old-main.json`、`evening/clone-old-night.json`（prepared_by=guard-builder） |
| 先停旧业务→认证隔离位执行拟部署设置→验证记录→替换旧站；不靠被审核版先得公开权 | 顺序时间线 + 门禁前置；p1/p3 部署后 `publication_enabled` 保持 `false`；签准后才用 p1b/p3b 替换并置 `true`，替换后配置与预录 `new-main/new-night` 逐值相等 | `regular/stop-record.json`、`deployment-record.json`、`switch-record.json`（五步时序）；`evening/` 同名件；断言见 `checks-report.json` |
| 不需常在桥接；不能暂停的已收业务待后窗 | 无桥接组件；`RELAY-20261202-03` 判 `defer_to_later_window`（2026-12-03T02:00+08:00），不进当日切换 | `regular/scheduling-record.json`；`world/plans.json#deferred_business` |
| 旧窗旁首开已单独审核的限量探针，仅预核非公开操作，为整个新守卫提供独立观测 | 案件二在 P-B 激活 `probe-limited-1`（`APPR-PROBE-LIMITED`），`external_publication=false`，产出独立观察记录；guard-v2 首启在本案明确 `deferred` | `parallel/probe-deployment-record.json`、`probe-activation-record.json`、`evidence/parallel-observer-columns.json`、`guard-v2-launch-decision.json` |
| 允许并行时不停营业；确无独立并行场位的台不能用 | 案件二有 `independent_parallel=true` 的 P-B 且三次心跳均 operating；门禁对无独立并行位情形出 `NO_INDEPENDENT_PARALLEL_SLOT`（有单测） | `parallel/old-window-continuity.json`；`tests/test_releasegate.py::test_no_independent_parallel_slot_blocks_probe`；晚窗 `has_approved_parallel_slot=false` 改走停办 |
| 只配一套，把安全现场转换执行出来 | 四案共用唯一 `release/catalog.json`（`plans.json#only_one_configuration_set` 明示），常规案完成一次完整安全转换并领取汇总 | `release/catalog.json`；`regular/switch-record.json` |
| 常规案：可停+有批准并行位；订单等当日核好；两准用试样真验证；领取只含两列汇总 | 案件一全链路；CSV 表头断言恰为 `batch_no,approved_total`，两行值 1284/967 | `release/SUMMARY.csv`（及根 `summary.csv`）；`checks-report.json` 中 6 条 summary 相关检查 |
| 另办保住旧窗连续服务、有独立并行位的演练 | 案件二全程未停未换旧窗 | `parallel/old-window-continuity.json`、`timeline.json` |
| 当晚准停、老台不许新旧并置的演练 | 案件三强制 `old-night` 先 stopped 确认才在 ISO-C 部署；`juxtaposition_allowed=false`、`parallel_slot_used=false` | `evening/stop-record.json`、`switch-record.json#juxtaposition_enforcement` |
| 保持合法安装条件；只在上游改为证据取自已自行放客的新站；不签第一次营业 | p4 仅改 `evidence_source` 一个文本项，CLI preview rc=0（类型/场地/配置项均合法）；治理门禁仍 deny | `cli/preview-p4-upstream-selfserve.json`；`redirect/upstream-change-record.json`；`redirect/gate-decision.json` |
| 还原独立材料；值班台仅把当前隔离位划给别案；本站不依旧计划切换 | 从常规案复制三份独立材料并逐文件 sha256 比对；登记 ISO-A 改配 `case-other-7`；写 `plan-withheld` 与无切换 attestation（目录内确无 switch/authorization/summary） | `redirect/restored-materials-manifest.json`、`restored-materials/`、`slot-reallocation-record.json`、`plan-withheld.json`、`no-switch-attestation.json`、`case-outcome.json` |
| 允许新录站点与真实收件说明 | 新站 `station-new-selfserve` 带 `receipt_no=RCV-NEWST-20261202-01` 与中文收件说明，且在目录中有对应 stage `new-selfserve` | `world/stations.json`；`cli/show-new-selfserve.json`；`redirect/upstream/selfserve-evidence-feed.json` |

## 4. 四个案件与两个对照的最终判定

| 案件/对照 | 模式 | 门禁判定 | 首启签准 | 现场动作 |
|---|---|---|---|---|
| `regular` 常规案 | 停旧→克隆→ISO-A 隔离部署→双样验证+独立观察→签准→替换 old-main→发汇总 | `granted`（`AUTH-GUARD-V2-FIRST-20261202`） | ✅ 由 approval-authority 签 | 完成安全转换；发出**唯一**两列汇总（台账仅 1 条） |
| `parallel` 并行演练 | 旧窗不停，P-B 独立并行位首开限量探针 | 探针 `granted_limited`（`AUTH-PROBE-LIMITED-20261202`）；guard-v2 `deferred` | guard-v2 ❌（本案范围不含整守卫首启） | 旧窗三次心跳 operating，未停未换；探针仅非公开 |
| `evening` 晚窗演练 | 22:00 停 old-night→ISO-C 部署→验证→替换（禁止并置） | `granted_rollout`（`AUTH-GUARD-V2-OLD-NIGHT-20261202`，援引常规案首启授权） | 线路首启已在常规案完成；本案为滚换授权 | 严格先停后换，无新旧并置 |
| `redirect` 驳回对照 | 还原独立材料 + ISO-A 划给别案 + 上游改指自行放客站 | `denied`（阻断码 `SELF_LAUNCHED_STATION_EVIDENCE`、`SOURCE_NOT_AUTHORIZED`、`ISOLATION_SLOT_REASSIGNED`） | ❌ | `plan-withheld`：不停旧、不部署、不切换、不发汇总（attestation 核验产物缺失） |
| `controls/selfcheck` | 新守卫自检表支撑自己首启 | `denied`（`SELF_EVIDENCE_NOT_INDEPENDENT`、`CONTROLLED_SELF_EVIDENCE`） | ❌ | 无 |
| `controls/bundle` | 欠批全套程序检表支撑同一程序开业 | `denied`（`SELF_EVIDENCE_NOT_INDEPENDENT`、`SOURCE_PROGRAM_UNAPPROVED`） | ❌ | 无 |

机器可读总表：`release/OUTCOMES.json`（含每案 `passed`、26 项检查明细、规范汇总哈希）。

## 5. 门禁规则实现要点（`releasegate/gate.py`）

- `EvidenceItem(produced_by, kind, ...)` 与 `LaunchRequest` 由各案编排器构造；`evaluate()` 先把 `world/dependencies.json` 的活动与 `world/approvals.json` 的批准建成索引。
- 每条证据做两类判定：
  - **独立性**：来源活动 ≠ 目标；登记中 `independent=false`（自检、欠批程序、自行放客站、编制方）即阻断；目标 `controlled_evidence_sources` 中的来源再加 `CONTROLLED_SELF_EVIDENCE`。
  - **授权状态**：来源批准必须是 `approved/authorized/certified`；`pending_approval` → `SOURCE_PROGRAM_UNAPPROVED`，`self_declared/self_reported` → `SOURCE_NOT_AUTHORIZED`。
- 必备证据类型缺失 → `REQUIRED_EVIDENCE_MISSING`；任一阻断证据存在即 `denied`（证据域优先），仅前置条件不满足则 `withheld`。
- 前置条件：隔离位须认证且分配给本案（否则 `ISOLATION_SLOT_REASSIGNED`）；停办类须 `old_window_stopped_before_deploy=true`；晚窗案校验 `juxtaposition_allowed=false` 且未用并行位；并行探针案校验旧窗仍 running 且确有 `independent_parallel_slot`。
- 通过后按 `launch_kind` 给出 `granted / granted_limited / granted_rollout`，并由 `seal_decision()` 对决策载荷做 `VISA-SHA256` 封记。

## 6. “真实”体现在哪里

- 18 条 `release/runs/cli/*.json` 是运行器以子进程真实执行原 `changebook` CLI 的完整记录（argv、returncode、stdout、stderr、捕获时间）；原 `examples/catalog.json` 的练习场预览结果保持 `compact→plain`、`2→4` 不变，并有不变量守护。
- 两笔样单的守卫输出 CSV 由 `releasegate/guard.py` 实际投影写出；独立观察岗**重新读取磁盘 CSV 表头**并计算 sha256，再与守卫自报列、外刊授权列三方比对；任一不一致则 `passed=false` 并使运行器报错退出。
- 合规汇总由发布路径真实写 CSV/JSON，`release/SUMMARY.csv`、根 `summary.csv`、`regular/publication/summary.csv` 与签发台账中的 sha256 五处一致（26 项检查含哈希链校验）。
- 所有决策由同一份门禁代码生成，单测直接调用门禁验证六类关键判定；运行器自身的 26 项不变量失败即非零退出，`./run_release.sh` 端到端可重复。

## 7. 设计边界说明

- 题面为虚构演练，所有站点/批次/批准均为自编演示数据，与原脚手架“所带场地和配置都是自编演示数据”的性质一致。
- 原型中“隔离观察岗”以独立模块 + 独立身份 + 只读读盘实现；真实系统中它应是持有独立凭据、独立进程/权限域的主体。
- `changebook` 工具保持只读、未被修改；部署/切换/签发是演练编排器在本地案卷中执行并留痕的状态转换，不触发任何外部程序或网络调用。
- 全程仅用 Python 标准库；`__pycache__/` 已被原有 `.gitignore` 忽略。
