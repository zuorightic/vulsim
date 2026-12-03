# AutoPipe 模型校准进度

2026-12-03。当前发布基线为 `8945055`。工作区已接入按引脚估算未登记消费者对 G 本体的负载，评分规则为 `compiled-g-pin-loads-v2`。用已有测点完成了重新拟合与分族留出验证，本轮选择沿用两个工艺的四组 G 发布系数。每个工艺的 G 时延和面积分别共享一组系数，局部等效周期 T 沿用平滑截断响应。[发布模型说明](models.md) · [原发布验收记录](release-candidate-20261202.md)

## 本轮执行结果

ASAP7 Montgomery256、32 级的两个请求均搜索登记的六种结构。按正式运行时复算每个候选池并对各自首选 RTL 做独立仿真，结果如下。周期与面积均为软件预测，功能仿真每次覆盖 96 周期、23 个有效整数结果。[1500 ps 全池排序](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/mont-parallel-replay/1500/ranking.json) · [3000 ps 全池排序](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/mont-parallel-replay/3000/ranking.json)

| 请求周期 | 已评分候选 | 首选 RTL 指纹前缀 | 预测最小周期 | 预测面积 | 选择与功能仿真 |
| ---: | ---: | --- | ---: | ---: | --- |
| 1500 ps | 23/23 | `4ba7a7d05dc5` | 1756.58 ps | 157833.22 µm² | 预测违约 256.58 ps，仿真通过 |
| 3000 ps | 23/23 | `488f32aa61cd` | 2351.32 ps | 111950.76 µm² | 预测达标，仿真通过 |

正式串行入口的两次完整生成均已结束，耗时分别为 38 分 59 秒和 34 分 27 秒。对照回放独立重算了 23 条优化轨迹，其余 23 条核验正式评分文件的指纹，两池首选均与正式选型一致。[正式验收摘要](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/acceptance.json) · [46 条轨迹核对](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/mont-parallel-replay/full-trace-equivalence.json) · [复现说明](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/README.md)

Montgomery256 末轮同级接线已逐位核对。一个实际候选中，G567 的第 32～289 位接到无符号比较器的左端，合计 258 个引脚。Sub 和 Mux 的数据端各使用第 32～287 位，合计各 256 个引脚。检查还覆盖了其他流水放置下的寄存器捕获。新建的 19 位三项和驱动 XOR 用例走通正式入口，19 个操作数引脚均能追溯，所选 RTL 通过 96 周期、192 项独立整数检查。[XOR 选型记录](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/xor19-verified/summary.json)

精确追踪只用于 G 的负载描述。早期试算把相同规则用于普通算子生成，导致 Montgomery 中 8 个乘法器的物化输出从 64 位缩窄到 32 位。最终实现保留原有算术物化，并加入了两个回归反例。4 位 G 经过 AND、XOR 后只取 bit 0 时，实际接到 AND 的引脚计 1 个。G 接入 8 位减法器的高半部、只取减法低 4 位时，该减法器的有效 G 引脚计 0 个。18 项软件测试通过。另核对 65 份计算图共 89,618 个节点的普通算子位需求和来源，全部与发布提交一致。[反例测试](../../tools/autopipe/tests/test_reduction_shift_wiring.py) · [逐节点对照](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/demand-audit/isolated/released-demand.json) · [固定池原生导出对照](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/demand-audit/isolated/fixed-native.json)

38 个历史固定池的 761 条候选已在当前运行时重新评分。103,844 个局部等效周期、4,489 条分级预测、整机时延和面积的最大数值差均为 0，38 个池的完整排序及首选全部复现。按请求与 RTL 指纹关联 101 个同配方已有后端测点，重算得到完整 RTL 的周期 WAPE 9.44%、面积 WAPE 8.46%。VUL 的额外入口检查在 Montgomery256、32 级、3000 ps 下保留原算术结构，4 个候选全部完成评分，选中核心装回顶层后通过 96 次 valid 和 23 次独立模算术结果核对。[固定池逐项核对](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/fixed-summary.json) · [完整 RTL 同点对照](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/whole-rtl-recheck.csv) · [VUL 顶层验收](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/vul-entry-verified/summary.json)

| G 本体指标 | 实际负载验证 WAPE | 历史域验证 WAPE | 原独测的实际负载 WAPE | 选定参数 |
| --- | ---: | ---: | ---: | --- |
| ASAP7 时延 | 13.03% | 3.75% | 8.74% | 发布版 |
| ASAP7 面积 | 9.41% | 3.90% | 7.47% | 发布版 |
| Nangate45 时延 | 8.88% | 5.46% | 7.01% | 发布版 |
| Nangate45 面积 | 9.47% | 3.19% | 10.68% | 发布版 |

每工艺的实际负载验证集有 15 个源、6 组几何、225 个测点。六种重拟合候选中，ASAP7 时延的通用引脚方案将实际域误差降至 12.55%，历史域升至 5.09%。ASAP7 面积在保留类型项并加入门负载后分别为 9.35% 和 3.99%。按一域改善、另一域至少持平的准则，四项均保留原参数。逐族留出的 7 组实验重新训练整套系数，包含该族的历史与混合源一并剔除。比较器仍缺 G 本体实测，已列出用两个 G 几何区分扇出效应与比较器对侧动态位效应的 12 个 Nangate45 诊断点，以及 12 个 ASAP7 复核点。[逐响应决策与分族误差](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/experiment.md) · [验证曲线 PDF](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/g-consumer-validation.pdf) · [拟议配对测点](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/comparison-pairs.json)

## 已发布与备用模型索引

| 用途 | 模型 | 参数与曲线 |
| --- | --- | --- |
| 已发布 | ASAP7、Nangate45 的直接结构小算子、补测前扩展 G、直接结构 S 的输入服务和输出捕获面积 | [发布清单](../../vullib/models/autopipe/manifest.json) · [组件来源及指纹](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/selection.json) |
| 已发布组件的实验对照 | 小算子与 S 的直接结构曲线；G 以“补测前扩展 G”一列为本轮对照 | [直接结构模型曲线集](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf) · [补测前后 G 曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) |
| 备用 | 小算子 v5 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/candidate.json) · [曲线集](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/autopipe-smooth-plateaus-v5-atlas.pdf) |
| 备用 | G/S 早期周期截断模型 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/candidate.json) · [三版曲线对照](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/autopipe-g-s-smooth-period-three-models.pdf) |

## 本轮 G 修补计划

### 1. 按实际接线预测未登记负载，验收 Montgomery256

当前 AutoPipe 计算图能具名导出 21 种计算操作，覆盖算术、比较、位与逻辑运算、移位和选择。把扩展 G 识别出的嵌套归约也算作一个消费者标签，共 22 个。输入节点、纯接线和直接捕获寄存器另计。G 已登记其中 8 个，即 `add`、`adc`、`sub`、`mul`、`not`、`shl`、`mux` 和 `reduction`。除法与取模在 RTLzz 中有操作码，当前 AutoPipe 图将二者导出为 `unsupported_binary`。要分别识别这两类，需先补齐导出。位宽、接线和消费者组合均通过特征表达。哪些族需要专属系数由留出实测决定。[计算图导出](../../rtlzz/main/arithmetic_workload.cpp) · [RTLzz 操作码](../../rtlzz/src/backend/beir.hpp) · [正式 G 特征](../../tools/autopipe/direct_structure.py)

第一步使用发布系数。同级每个消费者保留原操作名和操作数端口，沿有效接线记录 G 的哪个输出位接到了哪个引脚。汇总有负载的不同输出位数、引脚总数、逐位扇出及其峰值，跨级另记直接捕获位。同一位接两个引脚计两次引脚、一次受载位。混合负载的通用统计包括所有可解析的连接，已登记类型同时使用原有类型特征。冻结公式能直接用到受载位比例、峰值、捕获位比例和消费者数；全体引脚总数先记录，第二阶段再检验其独立作用。一个 G 区域在每个候选中只计一次本体。[逐位接线提取](../../tools/autopipe/reduction_loads.py) · [发布 G 的通用特征与类型特征](../../tools/autopipe/direct_structure.py)

遇到接线可解析、缺少类型标定的负载，G 继续评分，在候选评分记录中标明「通用接线估价，类型精度待验证」，附区域、操作名、端口、受载位及引脚数。位来源不明、索引越界或流水捕获与放置矛盾时，报告具体节点。通用估价只负责上游 G 本体，消费者自身的时延和面积仍由其所属模型计价。将提取规则版本纳入评分缓存身份，避免复用旧评分。

第一批处理无符号常量右移和无符号小于比较 `ult`。沿常量移位、切片及拼接追踪有效位，到同级真实消费者引脚或下一级捕获寄存器为止。对 Montgomery256 末轮，290 位归约结果右移 32 位后，比较器一侧应接到 G 的第 32～289 位，共 258 位；同时核查 Sub、Mux 的扇出和其他流水位置的直接捕获。运行时可变的移位另有选择逻辑，按数据端和移位量端记录。[Montgomery256 末轮运算](../../example/autopipe/montgomery256/source.cpp) · [原九例软件结果](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/nine/results.json)

用 Montgomery256 的 `ult` 验收通用估价，包括同一 G 同时驱动比较器与已登记消费者的情况。再选一种非比较器的未登记操作和一个错误位映射，分别核对通用估价记录与错误定位。验收 32 级、1500 ps 和 3000 ps 两个请求的完整搜索、选型及功能仿真，并复算原 38 池的 761 个候选，核对局部等效周期、分级预测、总面积、排序和首选。原池中如有因新位映射产生的差异，记录具体区域、位段和影响。[原固定池验收基准](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/fixed-summary.json)

### 2. 在已有测量上检验门负载与端口特征

从编译期化简后的布尔图，逐个 G 输出位统计直接驱动的有效门输入数和寄存器数据输入数，再汇总总量、峰值和负载所在位的归约路径深度。若仅能取得操作数引脚，则保留引脚统计并标记门输入数缺失。对有物理区别的端口分别提取特征，例如 Sub 的两侧、Mux 的选择端与数据端。下游门和寄存器的本体面积仍按各自的所有者计价。

用两个 129 位 G→Sub 作为检验：两例的第一层门输入总数均为 129，峰值均为 1，但在 930 ps 的 Nangate45 测量中，G 本体时延分别为 856.39 ps 和 807.96 ps。比较对侧动态位与 G 输出的重叠区间是否能解释剩余差异。这对结构属于既有验证集，系数由训练几何决定。[逐位门负载试算](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-extension-20261203/sub_pin_probe.json) · [同周期实测](../../../vulsim-artifacts/autopipe-model-calibration/g-structure-generalization-20261202-v1/paired-evidence.md)

### 3. 拟合、补测与发布判定

- 复用历史相容样本和 51 个实际负载源的 1,526 个常规点，四个物理设置例外继续单列。按 G 本体几何隔离训练、验证和原独测，比较发布 G、通用接线估价、通用接线加门负载、再加端口修正的结果。分别报告两种工艺的时延与面积 WAPE、紧松端同周期有符号误差及退化最大的几何组。[数据口径与分组](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md)
- 单独检验新类型的预测精度。从有实测的消费者族中轮流留出一族，训练时剔除含该族的结构源，预测时该族只用通用特征，在训练未见的 G 本体几何上对照实测。列出各族可用的独立几何数、结构源数和误差；样本不足的族单列。仅对通用估价出现可复现偏差、且端口修正在留出几何上有稳定收益的工艺和指标采用专属项。
- 当前 G 实际负载源缺少比较器。需要估计比较器专属修正时，先设计最小成对补测，固定工艺、G 本体和 T，只改变下游比较器连接，读取 G 本体的面积和时延。根据留出几何的结果，决定是否给这类端口增加系数。
- 候选定型后回放原独测，用同配方的 101 个完整 RTL 测点对照时序与面积，并在固定池上核对排序、首选和实测选型。跟踪 ASAP7 Mul128 四级、1200 ps 的 G1798 平台低估反例。按四个响应分别记录采用或保留发布基线的结论，实验候选和测量保存在仓库旁的 vulsim-artifacts 中。[完整 RTL 对照](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/application-metrics.md) · [Mul128 路径与消融](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/mul128/findings.md)

<details>
<summary>已完成的 G 实际负载补测记录（2026-12-01）</summary>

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

</details>
