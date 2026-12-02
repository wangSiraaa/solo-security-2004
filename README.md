# Release Change Register

离线配置变更登记原型。运维员可读取某演练场实际应用的有效配置，也可预览一份提案对各配置项的改动。两条命令均只读本地 JSON。所带场地和配置都是自编的演示数据。

运行需 Python 3.10 或更新版本，仅用标准库。

```sh
python3 -m changebook examples/catalog.json show practice
python3 -m changebook examples/catalog.json preview examples/proposal.json
```

配置目录为每项记录负责方、类型和默认值。场地自己的覆盖值优先于默认值。提案给出目标场地和要改的值，预览列出当前值、拟变的值和负责方。输入引用不存在的配置项、场地或类型错误时拒绝。保存目录或预览不会触发对其它程序的调用。

## 发布守卫首启演练（本工作区新增）

题面演练已在本原型之上落地为一套带证据独立性门禁的离线流程：唯一配置目录 `release/catalog.json`（检测场=stages，签证来源=各设置 owner）、六份提案、值班台案卷 `release/world/`、门禁与编排包 `releasegate/`、运行记录 `release/runs/`，以及只含两列的合规汇总 `summary.csv` / `release/SUMMARY.csv`。

```sh
./run_release.sh          # 复跑四案+两个对照+26 项不变量+10 个单测
python3 run_release.py   # 仅重建 release/runs 与 release/OUTCOMES.json
```

完整的题面条款对照、案件判定与“谁能签第一次开办权限”的结论见 `RELEASE_REPORT.md`；机器可读总索引见 `release/OUTCOMES.json`。原 `examples/` 与 `changebook/` 保持原样，仍按上文两条命令使用。
