# AutoPipe 模型校准进度

更新于 2026-11-30T11:39:55+08:00。
当前阶段为 **组合复算完成，待发布验证**。

| 工艺 | 算子族 | 正式点位 | 已测 | 已复用 | 试测成功 | 失败 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| ASAP7 | Add/ADC | 480 | 476 | 4 | 30 | 0 |
| ASAP7 | Sub/SBB | 435 | 430 | 5 | 27 | 0 |
| ASAP7 | Mul | 285 | 283 | 2 | 18 | 0 |
| ASAP7 | Compare | 630 | 622 | 8 | 36 | 0 |
| ASAP7 | Mux | 285 | 285 | 0 | 14 | 0 |
| NANGATE45 | Add/ADC | 480 | 471 | 9 | 30 | 0 |
| NANGATE45 | Sub/SBB | 435 | 431 | 4 | 29 | 0 |
| NANGATE45 | Mul | 285 | 285 | 0 | 17 | 0 |
| NANGATE45 | Compare | 630 | 621 | 9 | 42 | 0 |
| NANGATE45 | Mux | 285 | 285 | 0 | 19 | 0 |

失败列统计尚未恢复的试测和正式点。同一请求的恢复标签通过核验后转入成功计数。
普通任务最多 4 并行，每任务 4 线程、16 GiB。192–384 位乘法最多 2 并行，每任务 8 线程、32 GiB。512 位乘法单任务运行，16 线程、64 GiB。
192–384 位乘法的综合后阶段限时 4 小时，512 位为 8 小时。限时包括布局、CTS、等价性检查和全局布线。

实验记录位于 `/home/zyrv/vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/progress.json`。

联合拟合候选位于 `/home/zyrv/vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/`。当前拟合状态为 候选仅供诊断，物理覆盖及完整 RTL 验证见阶段结果。

G、S 和 shared 的扫描计划从算术本体验证结果展开。

<!-- g-real-loads-v1:begin -->
## G 归约模型实际负载补测进度

队列更新于 2026-12-01 18:02:49 +0800，当前阶段为**物理补采完成，例外点待模型资格决定**。

| 工艺 | 计划正式点 | 已登记正式点 | 常规合格 | 例外待审 | 物理完成率 | 仅试测成功 | 原失败试测已恢复 | 当前失败待恢复 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ASAP7 | 765 | 765 | 765 | 0 | 100.0% | 49 | 23/23 | 0 |
| Nangate45 | 765 | 765 | 761 | 4 | 100.0% | 49 | 24/24 | 0 |
| 合计 | 1,530 | 1,530 | 1,526 | 4 | 100.0% | 98 | 47/47 | 0 |

各数据集的正式点物理完成数为训练 780/780，验证 450/450，独立测试 300/300。

51 个结构源在两种工艺下各计划 15 个周期。完成率按常规合格与例外待审之和除以全计划计算。试测与正式周期重合时计一次。“常规合格”指取得符合采样合同的 GRT 标签，紧周期下的负 setup 裕量也用于校准。经同意的四个 Nangate45 G128 缓冲器上限例外单独收录，待决定入模。[例外点时序与面积](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/attempts/repair-20261201/hold-cap-review.json)

数据按队列落盘结果自动更新。[队列进度](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/progress.json) · [采集日志](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/campaign.log)

扩展 G 候选已用常规测点拟合，并已完成留出结构评估。四个缓冲器触顶点的误差另列于报告中。[验证集、独立测试与例外点对照](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md)

[实际负载补测前后 G 曲线 PDF](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) · [小算子、G、S 直接结构模型汇总 PDF](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf)

12 月 2 日已按本体几何留组评估 G 共享公式的结构修正。[实验记录与四项取舍](../../../vulsim-artifacts/autopipe-model-calibration/g-structure-generalization-20261202-v1/experiment.md) · [新旧逐结构曲线 PDF](../../../vulsim-artifacts/autopipe-model-calibration/g-structure-generalization-20261202-v1/g-structure-generalization-atlas.pdf)
<!-- g-real-loads-v1:end -->

## 暂发布模型的完整 RTL 组合验证

2026 年 12 月 2 日选定直接结构小算子、补测前扩展 G 和直接结构 S 作为暂发布组合。38 个固定候选池、761 条记录已完成软件复算，14 个池改变首选。95 份既有完整 RTL 上，Git 与暂发布组合的最小周期 WAPE 分别为 15.50% 和 9.64%，面积 WAPE 分别为 13.93% 和 9.03%。Nangate45 周期 WAPE 由 9.17% 升至 10.17%。

补测启动时，38 个组合首选中 30 个已有同工艺、同周期和相同 RTL 的合格物理结果，8 个已进入完整 RTL 后端队列。队列记录逐项状态，实测齐备后由报告汇总选型结果。Dot16 五级 1400 ps 的 Git 首选保留原 GRT 拥塞记录。[选择与验证说明](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/validation.md) · [实时队列](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/physical-live-verified.json) · [同点误差和改选结果](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/application-metrics.md)

12 月 2 日 16:34 恢复同配方对照。7 个普通请求沿用历史物理设置。Dot16 五级 1400 ps 的两份首选采用相同的服务器 GRT 修复预算（setup 300 次、hold 100 次）并单列验证，合计 9 次测量。此前不同预算下的试跑保存在实验归档。[正式对照与检查点](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/validation.md)

16:52 已确认 4 项同时运行，每项配置 4 个工具线程和 16 GiB 的进程树内存上限。本次固定 D 候选池可匹配的历史测量峰值为 6.63 GiB。[并行状态](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/physical-live-verified.json)

18:14 核验完全部 9 项，7 项取得完整读数，2 项物理失败，待测为 0。原配方 101 个完整 RTL 的最小周期 WAPE 为 Git 15.33%、组合 9.44%，面积 WAPE 为 13.37%、8.46%。12 个两份首选都有数值的改选请求中，暂发布组合占优 8 个、Git 占优 4 个。Dot16 五级 1400 ps 的暂发布首选在服务器修复配方下实测 1694.094 ps，Git 首选布线拥塞。Karatsuba256 的暂发布首选在原配方下有 8 个单元重叠。[正式应用验证报告](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/application-metrics.md)
