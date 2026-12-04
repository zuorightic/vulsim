# AutoPipe 模型校准计划与资料

直接结构参数随 VULSim `8945055` 发布。后续提交 `061f22a` 更新了 G 的消费者接线提取规则。交接基线为 VULSim `d8f2344` 和 RTLzz `e461d2c`。下一轮以已知位评分修复后的发布模型为对照，冻结发布参数和 `diagnostic_only`、`full_D_ready=false` 资格标记。ASAP7 `Mul` 校准计划待审阅。[现行模型合同](models.md) · [发布与接线回归验收](release-candidate-20261202.md)

## 下一轮 ASAP7 Mul 校准计划（2026-12-04）

### 面积公式和输入特征

先沿用发布模型的紧端、松端及周期过渡形式，将 `Mul` 面积工作量中重复的 `gates` 和 `retained_terms` 合为一项，再分别计数动态位相乘形成的部分积和动态位与已知 `1` 形成的移位副本。两类计数在同一公式中各用紧端、松端经验系数。位宽、有效输出、捕获和负载继续参与预测。以发布的动态项系数为初始对照，用历史动态样本和新混合结构检验是否需要共同重拟合。完全化简为常数或接线的算子进入软件回归，寄存器、控制和负载按其实际归属计价。[发布特征提取](../../tools/autopipe/direct_structure.py) · [直接分项试算](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct_work_experiment.py)

用已有综合网表核对常量位排列改变了哪些部分积列、归约和信号扇出。优先试验少量可以从编译图提取的量，例如保留输出所依赖的列高、相邻列的重叠和归约后的分支负载。多个量在对照结构中同步变化时，先检验系数对训练组的敏感度，再决定是否合并或补一组能区分它们的结构。现有归约估计中的全加器数和分支负载在六个常量训练结构上的相关系数约为 0.99998，暂用作实验对照。[系数核查](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/mul-design-audit.json) · [综合网表的面积归属](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/sealed-pair-summary.json)

按工艺、算子族和指标共享系数。生成时从编译图计算位宽、已知位掩码、输出需求及连接关系，直接预测新的位宽、常量和接线。应用名和 RTL 指纹用于识别和复现实验，每个常量以它的位掩码和所形成的图结构参与同一套计算。普通连乘按编译图中的二输入 `Mul` 逐节点计价，可用作组合验证。新结构的精度通过整组留出检验，并按实测覆盖报告适用范围和外推标记。[现行模型合同](models.md)

### 补测矩阵

| 用途 | 结构和对照 | ASAP7 新增正式点 |
| --- | --- | ---: |
| 开发混合输入 | 复用已有的两份 `128×65`、取乘积高 65 位的常量结构。各将右侧 33 个置一位中的 16 个改为动态位，保持可能非零的位位置和输出切片。总数仍为 4,224 个可能参与归约的位项，其中 2,048 个为动态位相乘，2,176 个为移位副本。 | 30 |
| 独测新位宽与位型 | 两个 `112×57` 结构取高 57 位。两常量各有 23 个置一位，连续段长度相同，段间距不同。冻结候选后，比较绝对面积和同周期成对差。 | 30 |
| 备选窗口对照 | 若已有窗口组的误差仍集中于有效动态位宽，在同一对 `112×57` 结构上把左侧低 32 位固定为零，保留高 80 位动态输入和原输出切片。 | 30 |

首轮 4 个新结构、60 个正式 GRT 点，另预留上表的窗口对照。沿用同配方的驱动、负载、寄存器外壳和本体标签。每结构紧凑、适合、宽松各 5 个不同周期，先导测量按实测 setup WNS 检查覆盖，成对比较使用共同的周期。结构、分组和 RTL 指纹已登记，周期等先导测量后确定。[测点清单](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/next-mul-panel.json) · [采样与有效标签](#采样与有效标签)

### 拟合顺序和采用条件

1. 用相容历史样本和开发结构拟合面积。按结构组平衡权重，把同一结构的所有周期、等价 RTL 和同一对照组放在同一集合。以发布系数加已知位评分为基线，同一训练集上比较重拟合原公式、直接区分两类部分积、增加归约特征三种结果。已有的窄位宽、动态窗口、段间距对照和 NTT 整机记录可用于开发和版本回归。候选冻结后才读取新独测对的标签。若用独测结果改了公式，后续另取独立结构确认。[拟合与发布验收](#拟合与发布验收)
2. 逐结构比较紧端和松端误差，报告动态、部分固定位和整侧常量的面积 WAPE，以及同周期成对差的方向和幅度。用新独测对检验特征能否迁移到新位宽和位型。新结构的绝对面积和成对差都有可复现收益，且原动态域通过回归后，再考虑替换相应的发布响应。
3. 回放 38 个固定池的 761 个候选和 101 个同配方整机测点，比较局部等效周期、各级预测、总面积、排序和首选。发生改选时记录评分项及预算的变化，用相同 RTL 与配方的实测核对达标和面积取舍，并通过功能回归。新旧首选缺配对物理读数时，记录实测缺口。正式接入时再验证模型加载、缓存、双入口和关闭 AutoPipe 的生成基线。[完整 RTL 回放](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct-work-replay.json) · [发布验收口径](release-candidate-20261202.md)
4. 用同一批 GRT 标签单独校准时延。先对照原公式重拟合能消除多少偏差，再根据逐结构路径和误差判断是否增加归约深度或扇出特征。分别核对本体时延、整机周期和选型。面积和时延各自满足验收条件后再采用对应系数。Nangate45 的覆盖和系数由本工艺数据独立验证。[ASAP7 首批测点](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-asap7-20261204/measurements.csv)

实验限于 AutoPipe 评分路径，实验数据、候选模型和回归结果保存在仓库旁的 `vulsim-artifacts`。若实验指向公共位宽推导、算术语义、候选覆盖、采样合同或发布参数的变更，先给出反例、影响范围和取舍供审阅。

## 已完成的已知位修复与 Mul 校准实验

- **评分修复。** 已知位传播限定在 AutoPipe 评分，VUL 和 Python 都从 RTLzz 无符号计算图更新后继输入掩码和消费者规格。8 位的 128 组输入覆盖加减、分段进借位、乘法、比较和 Mux。10 组双入口请求的 95 个候选匹配，三种关闭 AutoPipe 的路径比较了 11 份 RTL，Montgomery 的相关乘积继续按 64 位评分。历史发布训练集中两种工艺都缺整侧常量样本，127 个训练结构仅有 8 个带显式固定位。[评分代码](../../tools/autopipe/operator_known_bits.py) · [软件回归及复现](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/README.md) · [历史训练覆盖](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/coverage.csv)
- **NTT 固定 RTL 复算。** ASAP7 NTT8×64、16 级、800 ps 的整机面积高估从 50.51% 降至 35.43%，恢复预算联动后为 35.19%。950 ps 亦已完成复算。800 ps 的 15 个 `Mul` 修复后预测仍比逐实例 Yosys 映射面积多 6,045.23 µm²，整机误差使用同配方 GRT 面积。重新生成时压力调度替换了部分候选，前后首选均通过功能仿真。[逐实例差额表](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/ntt-operators-fixed-period.csv) · [预算、排序与重新生成结果](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/README.md)
- **物理补测。** ASAP7 已完成五对常量结构的 150 个正式点，以及一对固定置一数和连续段长度、只变段间距的 30 个正式点。首批五对的发布面积预测逐对重合，宽松端的实测本体面积相差 13.0%–42.6%。首批 150 个点的发布时延有符号偏差为 −6.20%，146 个点低估。段间距对照的实测面积差中位数为 9.02%，直接分项预测 0%，现有归约估计预测 0.64%。[首批正式测点](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-asap7-20261204/README.md) · [段间距对照](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/sealed-pair-summary.json)
- **面积试算。** 单独重拟合原部分积的共用系数，历史动态独测 WAPE 从 1.54% 升到 19.64%。当前直接分项锚定发布动态系数，复现动态独测的 1.54%，已有 64 位动态窗口组的面积 WAPE 从 60.48% 降到 20.60%。回放中 5 个 NTT 整机测点的面积 WAPE 从 30.10% 降到 17.15%，38 个池的排序和首选全部复现。常量乘法面积乘数另有实验数据，发布对照继续使用清单中的参数。[小算子试算](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct-work-results.json) · [整机回放](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct-work-replay.json) · [面积乘数对照](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/README.md)

## 发布公式的待复核问题（2026-12-04）

以下问题留待后续复核。基线为当前发布的直接结构系数，周期 `T` 通过截断插值连接紧端和松端平台。结构对照按各自扫描中的 `|setup WNS| ≤ 0.1 × T` 取适合区测点，平台和转折同时参考完整扫描。[发布公式](models.md#共享响应形式) · [结构变量与实测曲线](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/autopipe-parameter-role-audit.pdf) · [公式输入与实测覆盖索引](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/feature-index.csv)

- **部分固定位的 Add 及其他常量运算。** Karatsuba256 若干工况的周期误差随已知位评分修复扩大，已定位到带部分已知零位的 Add 717。保留经过语义验证的掩码，优先复核这类 Add 的本体时延和在串联路径上的预算。后续按残差对 Add/ADC、Sub/SBB、ULT/ULE 成对试测，控制进借位、减法操作数顺序和比较阈值。EQ 与数据 Mux 先核验常量比较、单侧常量分支和两侧共享固定位的本体标签，再按可复现偏差决定扩测。[Karatsuba 时延分解](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-asap7-20261204/karatsuba-timing-breakdown.json)
- **部分 Mux 面积曲线超出单次单调过渡的表达范围。** ASAP7 24 位 Mux 从 130 到 210 ps 主要发生驱动单元换档，210 到 310 ps 还有缓冲器减少。发布模型约在 264 ps 进入松端平台。130 ps 是正式扫描外的试测点。Nangate45 24 位 Mux 的 GRT 本体面积在 530–605 ps 为 44.69 µm²，675 ps 回升到 46.55 µm²，这些点都在适合区。后续按工艺和结构复核两类变化能否复现，并对照单段过渡与能够表达这些变化的响应。[ASAP7 单元级诊断](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-step-audit-20261201/findings.md) · [发布模型逐点对照](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/grt-points.csv.gz)
- **Compare 的 `eq` 对面积平台差的作用待核对。** ASAP7 等宽、全动态、直接捕获的 32 位 EQ 有 15 个周期的面积同为约 6.167 µm²，发布公式从紧端到松端却上升约 0.65%。Nangate45 同类 32 位 EQ 的两端面积中位数下降约 7.2%。后续分工艺验证 `eq` 是否应直接约束紧、松端平台的面积差，范围先限于这组结构。[EQ 曲线与留出位宽试验](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-level-direction-audit-20261201/findings.md)
- **Nangate45 的 17 项 G 转折预测偏早。** 固定 64 位、独立全宽输入和直接捕获时，17 项结构的时延转折中点预测为 1429 ps，实测交点位于 1540–1625 ps。10%–90% 过渡宽度预测为 233 ps，实测插值为 382 ps，预测仍处于采样支持的 205–470 ps 区间。归约项数、深度和路径特征在这组扫描中一起变化，`log_terms` 对转折的独立作用待复核。[主册第 104 页](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/autopipe-parameter-role-audit.pdf#page=104) · [逐扫描曲线量与采样区间](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/scan-components.csv)

## 已发布与备用模型索引

| 用途 | 模型 | 参数与曲线 |
| --- | --- | --- |
| 已发布 | ASAP7、Nangate45 的直接结构小算子、补测前扩展 G、直接结构 S 的输入服务和输出捕获面积 | [发布清单](../../vullib/models/autopipe/manifest.json) · [组件来源及指纹](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/selection.json) |
| 已发布组件的实验对照 | 小算子与 S 的直接结构曲线；G 以“补测前扩展 G”一列为本轮对照 | [直接结构模型曲线集](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf) · [补测前后 G 曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) |
| 备用 | 小算子 v5 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/candidate.json) · [曲线集](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/autopipe-smooth-plateaus-v5-atlas.pdf) |
| 备用 | G/S 早期周期截断模型 | [冻结参数](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/candidate.json) · [三版曲线对照](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/autopipe-g-s-smooth-period-three-models.pdf) |

## 采样与有效标签

- **结构和周期。** 记录算子族、输入位宽、运算位宽、实际保留位和连接关系。每个结构在登记的工艺上试测时序边界，再登记紧凑、适合、宽松各 5 个不同请求周期。紧凑档覆盖时序压力，适合档覆盖临界区，宽松档覆盖有余量的平台。保留原请求和预设档位，用实测 setup WNS 与请求周期的比值另行报告三档覆盖。首轮 ASAP7 的 512 位全宽乘法在 3805 ps、4075 ps 分别取得 −1.69 ps、+17.37 ps 的 WNS，达标边界落在预设紧凑档末端。[算术采样矩阵](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/matrix.json)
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
