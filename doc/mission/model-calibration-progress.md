# AutoPipe 模型校准计划与资料

直接结构参数随 VULSim `8945055` 发布。后续提交 `061f22a` 更新了 G 的消费者接线提取规则，继续使用同一组发布系数。当前待办是下文的小算子已知位传播与常数算术校准。[现行模型合同](models.md) · [发布与接线回归验收](release-candidate-20261202.md)

## 小算子已知位传播与常数算术校准计划（2026-12-03）

**诊断已完成，修复与补测待实施。** 对照版本为 VULSim `061f22a`、RTLzz `e461d2c`，使用 `8945055` 接入的直接结构模型。先让编译器把能证明的恒定位、恒定结果和纯接线传到后继算子的评分输入，再测量其余动态逻辑的面积和时延。两种工艺的五族小算子均缺整侧数据输入为常数的训练结构。127 个训练源中仅 8 个有显式固定位，集中在普通 Add 和 Mul，37 个验证源和 18 个原独测源均未覆盖。固定进位、固定借位与不等宽输入的高位补零另计。[逐源覆盖表](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/coverage.csv)

### 1. 用编译器修复可证明的位信息

- 在 RTLzz 计算图上逐节点推导已知零、已知一和可证明的接线关系，让 VUL 与 Python 入口从同一份图构造后继算子的评分请求。按实际位宽、符号、截断位置及进借位语义处理加减法，按无符号乘积的尾零和上界处理乘法，按取值范围或固定位冲突推导比较结果，选择器保留两分支共同的固定位。对乘以零或二次幂、恒定选择端等可化简情况，零代价只用于确实消去的组合本体。仍需保留的流水寄存器、控制和负载按其原有归属计价。[RTLzz 位推导](../../rtlzz/src/backend/beir.cpp) · [单算子已知位规则](../../tools/autopipe/wide_arithmetic.py) · [后继请求构造](../../tools/autopipe/workload_demand.py)
- 用现有 8 位穷举用例同时核对真值、导出图和后继请求。两个低 2 位为零的数相加或相减，低 2 位仍为零。其中一个再乘 8，低 5 位为零。范围已知小于 64 的无符号数与 64 比较，后继 Mux 应收到恒真的选择端。另覆盖分段 ADC/SBB、溢出、切片、两个比较结果皆可出现的反例，以及原本已正确传递的 Mux 共同零位。[可复现的源和原始结果](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/bitpaths/README.md)
- 将位推导与评分规则的版本纳入缓存和生成记录。从 `vulrtlgen` 提取同一份源请求给 Python 入口，对照候选、流水位置、局部输入和功能仿真，并核查 Montgomery 曾发生的乘法结果由 64 位误缩为 32 位的回归。若推导影响算子实际生成或寄存器放置，记录新 RTL 指纹并验证功能，原物理标签只关联到相同 RTL、相同配方的候选。

### 2. 固定系数，量出软件修复后的剩余误差

先固定 RTL、寄存器放置、原局部等效周期及其他分项，用发布系数逐实例比较传播前后的输入与预测。随后恢复正常的局部预算、S/shared 联动和排序，对照整机结果。ASAP7 NTT8×64、16 级、800 ps 的掩码试算使整机面积高估从 50.51% 降至 36.05%，可作为第一步的复现依据。15 个 Mul 的原预测比逐实例综合面积高 8,747.78 µm²，整侧常数 Add、Sub、ULT 也各有高估。逐实例 Yosys 面积用于定位偏差，最终整机误差用同配方 GRT 核对。输出按族列出修复前后误差、绝对差额以及仍需实测的结构。[NTT 分阶段核对](../../../vulsim-artifacts/autopipe-model-calibration/ntt-area-diagnosis-20261203/findings.md) · [按常数输入分组的面积](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/ntt/summary.json)

### 3. 对仍有动态逻辑的常数运算分批补测

| 优先级 | 算子 | 对照实验与扩测依据 |
| --- | --- | --- |
| 首批正式补采 | Mul | 固定动态输入位宽、常数位宽、置一位数及输出范围，只改变连续或交错的位排列。首对可复用节点 305 的 65 位、33 个一的两个常数作诊断，同一组内比较相同周期。这一对在现有全宽模型中得到相同特征，独立同配方综合面积却相差 43.34%，仅重拟合系数仍会给出相同预测。单独考察全宽输出与只取高位。按部分积列的分布、化简后仍需相加的项数等提取共享特征，并用其他常数和未见位宽检验。 |
| 第二批成对试测 | Add/ADC、Sub/SBB、ULT/ULE | 在同宽、同负载下改变常数低位的固定位段，或改变比较阈值。加减法分别控制进位、借位，并区分 `x-C` 与 `C-x`。检验剩余进借位传播范围和实际参与比较的位数。按第二步的剩余误差排序，出现可重复的面积或时延偏差再扩为正式扫描。 |
| 小规模核验 | EQ、数据 Mux | EQ 测动态数据与常数的相等比较。Mux 固定选择端为动态，比较双动态分支、一侧常数分支及两侧部分位相同的结构。原固定池没有可单独计价的常数 EQ 或常数数据 Mux 实例。先取得可归属的本体标签，再决定是否需要增加结构特征和训练样本。 |

成对实验控制工艺、位宽、保留输出、驱动、负载、寄存器外壳和后端配方，复用相容的全动态或部分已知位样本作对照。各批先登记结构、待检验的差异、数据分组与点数。每个正式结构每种工艺取紧凑、适合、宽松各 5 个不同周期，用实测 setup WNS 核查覆盖。完整覆盖两种工艺的一个正式结构共 30 点，一对共 60 点，按实际入选结构和可复用点计算新增量。训练标签采用可归属的 GRT 本体面积和时延，完全折叠成常数或接线的样例进入软件回归。沿用现有采样外壳、标签合同和资源配置。[成对常数乘法综合结果](../../../vulsim-artifacts/autopipe-model-calibration/ntt-area-diagnosis-20261203/physical/paired/adder-lib-result.json) · [正式测点与历史复用口径](#采样与有效标签)

### 4. 验证共享公式与发布条件

采集前按结构分组，同一结构的全部周期、等价 RTL 和用于对照的一对常数放在同一集合。训练与验证使用相容历史样本和新样本，按结构源平衡权重，预留新的位宽和位型组做独测。NTT 已查看的反例和原独测回放用作版本回归。沿用现有平滑截断周期响应，依次对照发布模型、仅修位传播、修传播后用新增训练样本重拟合原公式、在同一训练集上加入新结构特征四种结果。这样可以分别量出位信息、样本覆盖和特征表达带来的变化。每种工艺、每个算子族的时延和面积各用一套共享系数，面向新的位宽及常数直接从编译输入计算。

分别报告常数域和原动态域的 WAPE、逐结构误差、紧松端同周期有符号误差及平台是否实测可辨认。对冻结候选回放 38 个固定池的 761 条候选及 101 个同配方完整 RTL 测点，核对局部预算、各级预测、总面积、排序及首选。若新增特征在未见结构上的收益可复现，且原动态域和整机选型均通过回归，再按工艺、算子族和指标采用。若某一响应退化，单列受影响结构并保留该项发布系数。实验数据、候选、曲线和回归结果存入仓库旁的 `vulsim-artifacts`。[发布前验收要求](#拟合与发布验收) · [现有完整 RTL 同点对照](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/whole-rtl-recheck.csv)

## 已发布与备用模型索引

| 用途 | 模型 | 参数与曲线 |
| --- | --- | --- |
| 已发布 | ASAP7、Nangate45 的直接结构小算子、补测前扩展 G、直接结构 S 的输入服务和输出捕获面积 | [发布清单](../../vullib/models/autopipe/manifest.json) · [组件来源及指纹](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/selection.json) |
| 已发布组件的实验对照 | 小算子与 S 的直接结构曲线；G 以“补测前扩展 G”一列为本轮对照 | [直接结构模型曲线集](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf) · [补测前后 G 曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) |
| 备用 | 小算子 v5 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/candidate.json) · [曲线集](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/autopipe-smooth-plateaus-v5-atlas.pdf) |
| 备用 | G/S 早期周期截断模型 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/candidate.json) · [三版曲线对照](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/autopipe-g-s-smooth-period-three-models.pdf) |

## 采样与有效标签

- **结构和周期。** 记录算子族、输入位宽、运算位宽、实际保留位和连接关系。对每个登记结构分别在 ASAP7、Nangate45 试测时序边界，再登记紧凑、适合、宽松各 5 个不同请求周期。紧凑档覆盖时序压力，适合档覆盖临界区，宽松档覆盖有余量的平台。保留原请求和预设档位，用实测 setup WNS 与请求周期的比值另行报告三档覆盖。首轮 ASAP7 的 512 位全宽乘法在 3805 ps、4075 ps 分别取得 −1.69 ps、+17.37 ps 的 WNS，达标边界落在预设紧凑档末端。[算术采样矩阵](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/matrix.json)
- **测量身份与计数。** 核对 RTL、工艺、流程版本和配方、驱动与负载、采样外壳、周期、标签阶段及提取合同，用可归属的 GRT 报告建立标签。有完整标签的 setup 违约点也参加拟合。正式覆盖按结构、工艺和请求周期去重，与正式点重合的试测、历史样本和恢复成功的尝试只计一次。保存原报告、失败尝试和恢复出处，物理设置例外单列评估。[标签归属](models.md#数据与标签) · [计数回归](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/test_campaign_accounting.py)
- **采集资源。** 普通任务最多 4 项并行，每项 4 线程、16 GiB。192–384 位乘法最多 2 项并行，每项 8 线程、32 GiB，综合后限时 4 小时。512 位乘法单项运行，16 线程、64 GiB，综合后限时 8 小时。恢复任务从已验证的同配方检查点接续，记录各阶段用时与峰值内存。[首轮控制器与资源配置](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/campaign.py)

## 拟合与发布验收

1. 相容历史样本与新样本一起按结构源分组，同源的各周期和等价 RTL 放在同一集合。检验 G 对未见本体的预测时，按归约本体几何留组，将同一本体的不同负载一起留出。用训练集拟合共享系数，按结构源平衡权重，用验证集选择公式及参数，再冻结候选并回放独立测试。已用于分析和选择的旧留出样本要注明复用记录。
2. 分工艺、算子族和指标报告留出误差。除整体 WAPE 外，逐结构核对紧端、松端预测与同一实测周期的有符号误差，以及端点是否有稳定平台的测量支撑。采样外壳和可归属标签随指标变化，G 计归约本体，S 计独占状态与控制，shared 计共享开销。[分项职责与采样窗口](models.md#采样窗口与等效周期)
3. 在同一固定候选池核对局部等效周期、各级预测、总面积、排序与首选。按 RTL 指纹和后端配方关联完整 RTL 的 STA、面积和选型结果。发布时保留模型资源身份、已验证范围和外推标记，并验证正式入口的模型加载、缓存及 RTL 功能。[运行入口与验证](../autopipe.md#软件验证)

## 已完成实验的原始记录

以下链接指向仓库旁的 `vulsim-artifacts`。

| 实验 | 归档 |
| --- | --- |
| 小算子首轮周期扫描 | [登记的结构与周期](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/matrix.json) · [测量标签与来源](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/progress.json) |
| 首轮 G 归约与 S／shared | [G 归约评价](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/reduction/evaluation.json) · [S 与 shared 评价](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/state-shared/evaluation.json) |
| G 消费者、S 接口与流水深度补采 | [采样合同](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/README.md) · [实测覆盖](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/coverage-summary.json) |
| G 实际负载补采 | [1,526 个常规点及 4 个例外点的拟合评估](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md) |
