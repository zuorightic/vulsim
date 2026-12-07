# AutoPipe 模型校准计划与资料

直接结构参数随 VULSim `8945055` 发布。后续提交 `061f22a` 更新 G 的消费者接线提取规则，`0a6c337` 在 AutoPipe 评分路径接入已知位传播。RTLzz 为 `e461d2c`。当前模型清单包含通过独测和整机验收的 ASAP7 Mul 面积响应与 ASAP7 G 时延特征，Nangate45 以现行直接结构响应作为下一轮基线。发布资格为 `diagnostic_only`、`full_D_ready=false`。[模型清单](../../vullib/models/autopipe/manifest.json) · [现行模型合同](models.md)

## Nangate45 下一轮校准计划

先校准 Nangate45 无符号 Mul 的面积和本体时延，再检查分块归约 G 的时延与整机选型。复用 ASAP7 的方法，从已测反例定位面积或时延来自哪一段逻辑，再选择编译图可取得的结构特征。Nangate45 的特征取舍、系数和验证范围以该工艺的单元映射和物理标签为准。[Nangate45 当前参数](../../vullib/models/autopipe/nangate45/direct-structure.json) · [ASAP7 Mul 面积实验](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/README.md) · [ASAP7 G 时延实验](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md)

### 复算现有基线

1. 冻结当前模型清单、RTLzz 版本、评分特征和 Nangate45 后端配方。先回放现有算子、G 与整机标签，核对 RTL 指纹、局部等效周期、保留位、消费者引脚和寄存器捕获。固定候选回归有 12 个 Nangate45 请求、128 个候选及 32 个已测整机点，覆盖 Add512、Mac32 和 Mul128。在同一份 RTL 上先固定放置和局部周期复算，再恢复预算搜索，区分本体估价误差和预算联动造成的变化。[固定池回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/archive-replay.json) · [完整 RTL 标签](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-asap7-20261204/whole-rtl-replay.csv)
2. 按全动态、部分固定位、整侧常量、动态窗口和混合输入盘点 Mul 覆盖，记录有效位宽、输出切片及实际负载。历史索引中 Nangate45 有 21 个 Mul 结构，训练组有 3 个带部分固定位，整侧常量缺样，验证与测试组均为全动态。首批沿用相容的历史标签，优先查找能复用的同周期成对样本。按同样方式盘点 G 的归约项、末级加法拓扑和负载覆盖。[历史 Mul 掩码及位宽](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/coverage.csv) · [G 负载与几何索引](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/sources.json)

### Mul 面积与本体时延

1. **面积。** 用同一 RTL 对照 Yosys 映射面积和 GRT 本体面积。优先检验同位宽、同置一数、同输出切片下，固定位排列和动态窗口如何改变部分积列、半加器、全加器及剩余逻辑。以 Nangate45 库的单元及映射方式重算这些工作量，在已有数据上对照现行响应与分项计价。分别报告端点偏差、同周期成对差和全动态回归。
2. **本体时延。** 沿同一发射至捕获路径核对输入分发、部分积压缩、末级进位和线路负载。先检验现有过渡区下紧端、松端的时延偏差，再用周期扫描判断过渡起止是否需要变化。对照全动态、整侧常量、动态窗口与混合输入的绝对误差及位型成对差。把技术映射、布局和 GRT 中的换路作为诊断证据，评分从编译图取得特征。
3. **补测顺序。** 从基线残差选最少的成对结构。面积优先控制置一数、位宽、输出切片和负载，区分部分积列分布。时延优先选可能非零列相近、动态位分布不同的结构。先做同周期诊断，确认能区分假设后再按原合同补齐三档曲线。冻结候选后另选一组未参与拟合或特征选择的新位宽或新位型，检验对其它结构的预测。

### 分块归约 G 与整机选型

1. 从 Nangate45 的现有完整 RTL 及标定外壳重放综合快照，核对末项加宽是否使 `alumacc` 保留独立末级加法，以及它是否进入实测最长本体路径。用编译图的有序项、有效列和观察输出比较融合与串联结构，先用 Nangate45 现行系数试算，再根据跨几何留组决定是否重拟合。先复用相容的历史直捕与实际负载标签。此前仅调整消费者特征的方案在 Nangate45 两个验证域均有退化，保留该结果作对照。[G 实际负载与历史域验证](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/experiment.md)
2. 查明本体拓扑后复核 64 位、17 项 G 的转折。该结构的预测中点为 1429 ps，实测交点在 1540–1625 ps。对照相同位宽和负载下的不同项数，以及同项数下的不同列重叠或末项宽度，以区分项数、深度和路径特征的作用。若需补测末级加法，优先用相同列占用与捕获、改变末项顺序的一对结构。[17 项曲线与扫描区间](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/scan-components.csv)
3. 分别回放 Mul 面积、Mul 时延、G 时延，再回放通过独测的组合。固定池按原工艺、周期和 RTL 核对预测、排序及首选。发生改选且现有标签无法比较时，按同配方复测两份 RTL。另复核真实常量乘法和分块归约共同出现的完整设计，检查现有固定池对新特征的覆盖。接入前核对 VUL 与 Python 双入口、模型身份和缓存、关闭 AutoPipe 的默认生成路径，以及 ASAP7 的跨工艺回归。[验收口径](release-candidate-20261202.md)

### 其它 Nangate45 算子的复核顺序

第一批 Mul 与 G 结果出齐后，按整机误差和已有成对数据确定下一族。已有对照包括 24 位 Mux 的适合区面积先降后升、32 位全动态 EQ 的两端面积中位数相差约 7.2%。先复现同配方曲线，再检验单段过渡和 `eq` 特征分别能解释多少偏差。Add/ADC、Sub/SBB、ULT/ULE 及常量 Mux 按标签覆盖和逐实例残差安排，控制进借位、操作数顺序、阈值或分支的固定位。[Mux 曲线](../../../vulsim-artifacts/autopipe-model-calibration/model-parameter-role-audit-20261204/grt-points.csv.gz) · [EQ 曲线与留出位宽](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-level-direction-audit-20261201/findings.md)

候选系数按工艺、算子族和指标共享。应用名、固定常数和 RTL 哈希仅用于定位实验与匹配测量。实验改动限于 AutoPipe 评分路径，脚本、参数和物理结果归档于 `vulsim-artifacts`。若证据指向公共位宽推导、算术语义、候选覆盖、采样合同或发布参数的变更，按项目约定先给出具体反例、影响范围和取舍。

## ASAP7 Mul 本体时延实验结论

已测常量位型、动态窗口和混合输入的紧端、过渡区与松端曲线。宽位混合输入的误差同时受到输入位分布、ABC 后门型及 GRT 路径切换影响。不同位型的结构响应已有跨位宽改善，松端的成对差仍有明显低估，拟合候选保存在实验归档。冻结的共同偏差候选把 `84×47` 独测 WAPE 从 9.03% 降到 3.61%，但两位型的实测差中位数为 +31.65 ps，预测为 0 ps。下节记录了这项候选与 G 时延结合后的整机回放。[周期与阶段诊断](../../../vulsim-artifacts/autopipe-model-calibration/mul-body-delay-calibration-20261204/README.md) · [跨位宽独测](../../../vulsim-artifacts/autopipe-model-calibration/mul-timing-width-validation-20261205/README.md) · [位型差与整机实验](../../../vulsim-artifacts/autopipe-model-calibration/mul-timing-phase-calibration-20261205/README.md)

## ASAP7 分块乘法的归约 G 时延

综合回放确认 `G139` 和 `G1798` 的前缀分别为 130、246 位，Yosys 的 `alumacc` 收到补零后的 131、256 位连接，因生产者与消费者的信号向量不相等而保留独立末级加法。只在诊断回放中增加一次 `wreduce`，两份完整 RTL 及各自外壳均恢复融合。按有序归约项和有效宽度估计，122 份历史快照中识别出 15 份保留末级加法的结构。此项识别依赖当前发出的左结合无符号表达式及已验证的综合配方。[快照回放与路径](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md)

将前缀压缩树和末级加法串联，沿实际消费或捕获的输出求最大深度。使用历史训练几何拟合每个新增逻辑级的时延，实际负载历史测试组的 WAPE 从 8.74% 降到 5.22%，其中带独立末级加法的结构从 29.51% 降到 7.08%。四个同配方外壳诊断点均支持这一漏项，深度差候选在 `G1798` 两点仍少估约 101–112 ps。保留发布系数、只更新深度与路径特征的对照同时存档。[逐结构与外壳数据](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/serial-tail-results.json)

恢复整机预算搜索后，`84×47` 乘加选回原形，实测 1332.10 ps、1382.56 µm²，原先误选的 16 位分块为 1402.24 ps、1920.43 µm²。`Mul128` 的 1200 ps 固定池选中另一份 8 位分块 RTL，实测周期由 1466.83 ps 降到 1298.32 ps，面积由 14687.38 µm² 降到 13672.44 µm²。用同一几何的两种归约顺序登记了新的 117 位和 197 位实验，每组仅交换全宽项的累加位置，保持列占用和捕获范围。[84×47 回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/G139/pool-replay.json) · [Mul128 回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/G1798/pool-replay.json) · [新结构登记](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/paired-controls/registered.json)

117 位独测按原合同完成 30 个正式测点。替换逻辑深度和负载路径特征、沿用发布系数后，本体时延 WAPE 从 19.51% 降至 5.26%，深度差单系数则为 8.31%。197 位的同周期诊断复现独立末级加法，成对实测差为 +253.26 ps。全池回放覆盖 761 个候选和 101 个历史整机测点，其中 69 个 ASAP7 测点的周期 WAPE 从 9.41% 降至 7.54%，面积 WAPE 从 4.04% 升至 4.08%。[独测曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/paired-controls/117bit-timing.pdf) · [历史整机回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/archive-replay.json)

两组新增整机对照均按相同周期、配方和线程数复跑。`Mac32` 三级 1000 ps 从 8 位改选 4 位分块，实测周期由 1047.66 ps 降至 789.81 ps，面积由 1094.05 µm² 增至 1386.82 µm²。`Mul128` 两级 1200 ps 从 16 位改选 32 位分块，实测周期由 1446.86 ps 降至 1365.10 ps，面积由 10589.48 µm² 降至 9622.16 µm²。正式评分采用 ASAP7 G 的结构替换版本，沿用发布系数及资格标记。[整机补测](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/whole-controls/results.json) · [评分公式](models.md#g-归约与融合区域)

接入版本逐项复现 348 个受影响候选中的 4900 个 G 响应，并复现 25 个候选的预算和评分。六组 VUL 与 Python 同源请求核对 63 个候选，RTL、放置、评分轨迹和排序一致，首选通过仿真。对同一个 `Mul128` 四级 1200 ps 源请求，评分前后生成的候选数为 12 和 11，差异都来自按模型时延分配压力的寄存器放置。关闭 AutoPipe 的三条路径共 11 份 RTL 对照通过，仅忽略临时源码位置注释。接入版本另复现了 `84×47` 混合 Mul 时延与新 G 时延联合试算的五份候选和原形首选。[运行时对照](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/runtime-parity.json) · [候选变化](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/generated-pool-parity.json) · [联合回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/G139/integrated-joint-replay.json)

## 已完成的已知位修复与 Mul 校准实验

- **评分修复。** 已知位传播限定在 AutoPipe 评分，VUL 和 Python 都从 RTLzz 无符号计算图更新后继输入掩码和消费者规格。8 位的 128 组输入覆盖加减、分段进借位、乘法、比较和 Mux。10 组双入口请求的 95 个候选匹配，三种关闭 AutoPipe 的路径比较了 11 份 RTL，Montgomery 的相关乘积继续按 64 位评分。历史发布训练集中两种工艺都缺整侧常量样本，127 个训练结构仅有 8 个带显式固定位。[评分代码](../../tools/autopipe/operator_known_bits.py) · [软件回归及复现](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/README.md) · [历史训练覆盖](../../../vulsim-artifacts/autopipe-model-calibration/operator-constant-coverage-20261203/coverage.csv)
- **NTT 固定 RTL 复算。** ASAP7 NTT8×64、16 级、800 ps 的整机面积高估从 50.51% 降至 35.43%，恢复预算联动后为 35.19%。950 ps 亦已完成复算。800 ps 的 15 个 `Mul` 修复后预测仍比逐实例 Yosys 映射面积多 6,045.23 µm²，整机误差使用同配方 GRT 面积。重新生成时压力调度替换了部分候选，前后首选均通过功能仿真。[逐实例差额表](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/ntt-operators-fixed-period.csv) · [预算、排序与重新生成结果](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/README.md)
- **物理补测。** ASAP7 已完成五对常量结构的 150 个正式点，以及一对固定置一数和连续段长度、只变段间距的 30 个正式点。首批五对的发布面积预测逐对重合，宽松端的实测本体面积相差 13.0%–42.6%。首批 150 个点的发布时延有符号偏差为 −6.20%，146 个点低估。段间距对照的实测面积差中位数为 9.02%，直接分项预测 0%，现有归约估计预测 0.64%。[首批正式测点](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-asap7-20261204/README.md) · [段间距对照](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/sealed-pair-summary.json)
- **面积试算。** 单独重拟合原部分积的共用系数，历史动态独测 WAPE 从 1.54% 升到 19.64%。当前直接分项锚定发布动态系数，复现动态独测的 1.54%，已有 64 位动态窗口组的面积 WAPE 从 60.48% 降到 20.60%。回放中 5 个 NTT 整机测点的面积 WAPE 从 30.10% 降到 17.15%，38 个池的排序和首选全部复现。常量乘法面积乘数另有实验数据，发布对照继续使用清单中的参数。[小算子试算](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct-work-results.json) · [整机回放](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/direct-work-replay.json) · [面积乘数对照](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-area-candidate-20261204/README.md)

- **混合输入校准与新位宽独测。** 已完成 `128×65` 混合输入开发组和 `112×57` 常量独测各 30 个正式 GRT 点。冻结候选在独测上的面积 WAPE 从 8.53% 升到 17.95%，本体时延 WAPE 从 1.92% 升到 4.29%。独测面积差实测为 +6.58%，候选预测 −3.58%。两项候选同时回放时，5 个 NTT 整机点的面积 WAPE 从 30.10% 降到 9.61%，周期 WAPE 从 7.54% 降到 6.52%，96 个非 NTT 测点的预测逐点一致。两项候选均保存在实验归档。[独测验收和失败归因](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-next-20261204/README.md) · [固定池回放](../../../vulsim-artifacts/autopipe-model-calibration/constant-mul-next-20261204/whole-preview.json)
- **压缩树面积校准。** 冻结后新增 `104×53` 独测的 30 个正式点，本体面积 WAPE 从 8.70% 降到 2.50%，成对面积差预测 +13.50%，实测 +14.71%。接入版本保留实际负载的面积差并按移位副本比例计价。38 个固定池的排序和首选复现，5 个 NTT 测点的整机面积 WAPE 从 30.10% 降到 1.64%，96 个非 NTT 测点的回放一致。[独测验收](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/holdout-result.json) · [整机回放](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/whole-replay-blend.json)

## 已发布与备用模型索引

| 用途 | 模型 | 参数与曲线 |
| --- | --- | --- |
| 现行 | 两工艺的直接结构小算子、G 和 S 响应，另含 ASAP7 Mul 压缩树面积和 G 独立末级加法时延特征 | [模型清单](../../vullib/models/autopipe/manifest.json) · [现行公式](models.md) |
| Nangate45 校准基线的实验对照 | 小算子与 S 的直接结构曲线，G 对应归档中的补测前扩展版本 | [直接结构模型曲线集](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf) · [补测前后 G 曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) · [组件来源及指纹](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/selection.json) |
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
