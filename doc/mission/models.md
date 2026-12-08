# AutoPipe 当前模型的拟合函数与调用合同

正式生成入口使用 `direct-structure-op-expanded-g-direct-io-asap7-ng45-mul-area-rc5`。ASAP7 和 Nangate45 各有 14 个直接结构响应，包括小算子、G 和 S 的两项直接结构寄存器面积。两种工艺的 Mul 面积使用各自的压缩树面积参数，G 时延分别估计独立末级加法。资源的身份和精度资格由清单给出。[模型清单](../../vullib/models/autopipe/manifest.json)

## 资源与职责

| 预测项 | 当前模型的计价 | 使用的周期 |
| --- | --- | --- |
| Add/ADC、Sub/SBB、Mul、Compare、数据 Mux | 五族各有本体时延和面积函数，每个工艺独立拟合 | 当前算子的局部等效周期 |
| G | 每个归约区域的本体时延和面积，所有成员归根计价一次 | 当前区域的局部等效周期 |
| S 的输入服务、外部输出捕获 | 两组寄存器各自的面积 | 整机请求周期 |
| S 的原生流水寄存器、控制、数据路径边界 | 原生状态面积、控制时延及分工艺的数据路径边界 | 控制模型用整机请求周期 |
| shared、普通功能逻辑 | 沿用共享开销函数和工艺单元覆盖。shared 会读入重新计价后的功能总面积 | shared 用整机请求周期 |

`runtime(platform)` 校验资源哈希和工艺身份，随后加载该工艺的 `direct-structure.json`。两项 S 新面积进入总功能面积后再计算 shared。B/C 选择结构和放置时使用独立的静态权重表。[资源文件说明](../../vullib/models/autopipe/README.md) · [运行时入口](../../tools/autopipe/resources.py)

## 共享响应形式

每个工艺、族和指标保存独立的共享系数。对当前结构，先计算可加权的工作量向量 `q` 和描述形状、深度及负载的特征向量 `x`。下式中 `dot` 是点积，`clip` 将数值限制在给定区间。每个特征的训练均值、标准差与系数一同冻结。每条训练结构曲线在均值与标准差的计算中贡献一份特征。

```text
z = [1, clip((x - mean) / scale, -4, 4)]

tight = dot(q, a_tight) * exp(clip(dot(z, b_tight), -12, 12))
loose = dot(q, a_loose) * exp(clip(dot(z, b_loose), -12, 12))
L = exp(clip(dot(z, c_start), -14, 16))
W = exp(clip(dot(z, c_width), -14, 16))

u = clip((T - L) / W, 0, 1)
h = u*u*(3 - 2*u)
Y = exp((1-h)*ln(tight) + h*ln(loose))
```

`L` 和 `L+W` 是转折起止周期。请求周期 `T` 只用于在两端平台间插值。两个平台相等时直接返回该值。结构工作量经语义检查证明为零的算子直接返回零面积和零时延。不同位宽、归约形状或端口负载使用同一工艺、同一族和指标的系数。[公式及结构特征](../../tools/autopipe/direct_structure.py)

### 算术本体

小算子使用动态结果位、已知输入位、有效宽度、进位、部分积保留范围、消费者引脚和寄存器捕获等信息。面积和时延各自有平台与转折区间。Compare 覆盖无符号 `ult`、`ule` 和相等比较 `eq`。局部预算换算的家族范围另见下文。

无符号 Mul 面积从已知位和保留位切片估计压缩树，统计可共同实现的半加器、全加器及未配对的布尔门。紧端和松端各用本工艺的单元面积和三项共享系数，得到直接捕获面积 `P_tree`。设 `r` 为常量 `1` 引入的移位副本占有效部分积的比例。实际负载下的平台面积为 `P_old_actual + r × (P_tree - P_old_direct)`，其中 `P_old_direct` 是直接结构初版对同一算子直接捕获的估值，`P_old_actual` 读取实际捕获和消费者。当 `r=0` 时公式返回 `P_old_actual`。两端按上述转折周期插值。[运行时公式](../../tools/autopipe/direct_structure.py) · [特征提取](../../tools/autopipe/mul_compression_area.py) · [ASAP7 验收](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/README.md) · [Nangate45 验收](../../../vulsim-artifacts/autopipe-model-calibration/nangate45-constant-mul-acceptance-20261208/README.md)

### G 归约与融合区域

RTLzz 给出归约根、成员、项与位列。运行时从当前候选的编译图、流水位置和寄存器槽位解析各个 G 输出位所接的同级消费者和直接捕获组。描述符包含归约几何、各类消费者的实接引脚数、被使用的输出位比例、峰值扇出和直接捕获位数等。G 本体、下游消费者本体和捕获寄存器分别归各自的模型计价。[提取当前设计的接线](../../tools/autopipe/reduction_loads.py) · [预测特征与支持的消费者](../../tools/autopipe/direct_structure.py)

接线提取规则 `compiled-g-pin-loads-v2` 会穿过无符号常量右移、切片和拼接，沿流水位置追踪到有效引脚或捕获位。发布系数对具名、位接线可解析的未登记负载也能使用受载位比例、峰值扇出、捕获位比例和消费者数量。评分中 `G_load_estimates` 给出各区域的消费节点、端口、位段和引脚数，使用通用估价的 G 标记为 `generic_wiring_accuracy_pending`。新类型的物理精度可用 G 本体测量验证。

实际负载补采得到 1,526 个常规 GRT 标签及 4 个单列的 Nangate45 hold 修复上限例外点。六种重拟合候选按实际负载域和历史结构域共同检验，2026-12-03 的验收继续采用当时两工艺的四组 G 系数。门输入数和消费者专属系数的试验、各域误差及留组均有归档。[补测报告](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md) · [负载与系数取舍](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/experiment.md)

软件回放与正常编译使用同一运行时。一次预算搜索中，接线描述只绑定一次，不同的局部周期共用该描述。类型专用特征覆盖 add、adc、sub、mul、not、shl、reduction、mux，其余可解析类型使用通用接线特征。不同接线可能得到相同统计量，例如下游 Sub 对侧操作数补零范围不同而 G 实接引脚相同。

ASAP7 无符号 G 的时延特征按 RTLzz 发出的有序归约项估计左结合前缀宽度。末项有效宽度大于前缀时，按当前综合配方建模为前缀压缩树接独立末级加法。沿实际消费与捕获位求出相对融合结构的逻辑深度、进位深度与负载路径差额，再输入原时延响应。归约依然整体计价一次。已验证范围和外推资格见模型清单与独测记录。[时延特征](../../tools/autopipe/reduction_timing.py) · [物理与整机验收](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md)

Nangate45 的末级判定把前缀宽度与 `min(声明输出位宽, bit_length(Σ 2^列号))` 比较，求和遍历有序归约项的全部有效位。前缀较窄时，按相同的融合与分离逻辑深度特征得到四个替代响应参数。设原参数向量为 `(L, W, tight, loose)`、替代参数为 `X_sep`，每项使用 `X × (X_sep/X)^w`。同级实际消费引脚数除以声明输出宽度得到密度 `ρ`。转折起点和宽度共用 `w = a_T/(1 + b_T ρ)`，紧松平台分别使用各自的 `a/(1 + b ρ)`。共享系数来自 Nangate45 冻结拟合，G 面积仍用本工艺的直接结构响应。输出位宽和有序项来自当前图。[运行时公式](../../tools/autopipe/direct_structure.py) · [跨位宽物理验收](../../../vulsim-artifacts/autopipe-model-calibration/g-frontend-20261208/README.md)

### S 状态、控制与 shared

`input_service` 和 `external_state` 用数据位、信号数、valid 位、使能域、复位置一位数作工作量，用流水深度、各域和字的位数、输入端口规模等特征决定曲线。内部流水寄存器 `native_state` 继续使用原状态面积系数。控制按 native enable、native valid、输入 valid 和外部 valid 分项估时，并保留端口及复位代理检查。shared 按整个设计计算一次，普通非算术逻辑按局部 Boolean DAG 和相应工艺的合法库单元计价。[状态投影和整机合成](../../tools/autopipe/workload_diagnostic.py)

Nangate45 的首级、内部级、末级数据路径有效边界分别为 295.881、242.583、190.727 ps，均包含共享时序裕量。预算分配和逐级数据路径评分使用同一组数值。控制与端口代理读取原状态资源。边界取同配方归属路径的分组估计，物理缓冲与时钟偏斜仍会产生逐路径偏差。[边界拟合与独测](../../../vulsim-artifacts/autopipe-model-calibration/nangate45-stage-timing-20261207/README.md) · [运行时边界](../../tools/autopipe/resources.py)

### 采样窗口与等效周期

D 将整机请求按候选的放置、状态、数据边界及级内逻辑分配为本体预算。对给定预算 `b`，反解相容采样外壳的周期，再查询算子或 G 的结构响应。对多个端点取最紧的窗口。

```text
window(T) = min_p(alpha_p * T - H_char,p - other_delay_p(T))
window(T_eq) ≈ b
本体时延、面积 = response(结构, T_eq)
```

本轮沿用原等效周期换算和候选排序。函数可以对一个算子求值，完整 D 搜索还需要该族的采样窗口。ASAP7 的合同包含 Add、Mul、Mux、G，Sub 和 Compare 使用训练源中位数外推。Nangate45 的合同包含 Add、Mul、G。两种工艺对单独出现的 `sbb` 均缺少预算换算分派。它与 `sub` 共用直接预测系数。参数中的 `diagnostic_only`、`full_D_ready=false` 和外推标记保留这些覆盖边界。[工艺合同加载](../../tools/autopipe/resources.py) · [预算换算](../../tools/autopipe/workload_final_adapter.py)

## 数据与标签

采样条件固定 RTL、工艺、工具流程、约束、ABC 目标和 GRT 标签阶段。算术与 G 取各自本体的组合时延和面积。采样寄存器、observer、控制与物理开销按归属分开。算子按结构源、G 实际负载按本体几何划分训练与留出集合，同源的周期点共同评价。对候选池和完整 RTL 已经使用的后端测量单列为回归证据。

## 精度与数据职责

WAPE 按绝对误差之和除以实测值之和计算。下列整机结果使用已消费的历史数据和同配方物理标签。

| 版本与对照 | 软件回放与物理结果 |
| --- | --- |
| `8945055` 直接结构初版，对照 `2f9fff7` | 两工艺共 28 项直接结构响应。38 个固定池覆盖 8 个算例、761 个候选，软件预测、预算及排序逐项复现。101 个整机测点的周期 WAPE 从 15.33% 降到 9.44%，面积 WAPE 从 13.37% 降到 8.46%。12 组成对实测的改选中，初版占优 8 组，旧基线占优 4 组。[软件回放](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/fixed-summary.json) · [物理对照](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/application-metrics.md) |
| `061f22a` G 消费者接线回归，对照直接结构初版 | 38 个固定池的完整排序及 101 个整机测点的预测复现初版。新接线另以 Montgomery256 的两个 32 级请求和 19 位归约接 XOR 验证，覆盖常量右移和通用消费者。[软件验收](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/acceptance.json) |
| `c299181` ASAP7 Mul 面积与 G 时延 | Mul 面积在 `104×53` 的 30 个冻结独测点上，WAPE 从 8.70% 降到 2.50%。NTT 的五个完整 RTL 点面积 WAPE 从已知位修复后的 30.10% 降到 1.64%，38 个固定池排序复现面积校准前。随后接入 G 末级时延，117 位的 30 个独测点本体时延 WAPE 从 19.51% 降到 5.26%，69 个 ASAP7 历史整机点的周期 WAPE 从 9.41% 降到 7.54%。[Mul 面积验收](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/README.md) · [G 时延与整机验收](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md) |
| `31352cc` Nangate45 G 时延与三级数据路径边界，对照 `c299181` | 12 个固定池的 128 个候选复现冻结预测。32 个历史整机测点的周期 WAPE 从 9.87% 降到 3.99%，面积 WAPE 从 7.93% 升到 8.34%。三个改选中两个按 D 的物理目标改善。Mul128 两级 2200 ps 的新首选节省 7.71% 面积，实测超期从 0.675 增至 4.007 ps。同池另有已测达标的候选。[固定池与实测对照](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/release-recheck.json) |
| RC5 Nangate45 Mul 面积，对照 `31352cc` | `88×45` 常量对的 30 个正式独测点，Mul 面积 WAPE 从 17.91% 降到 3.37%，成对面积差中位数实测 +36.72%，预测 +31.73%。新 `84×43` 混合乘加的两份整机面积 WAPE 从 11.64% 降到 2.27%，实测成对差 +1.39%，预测 +0.16%。128 个固定候选预测和排序逐项复现 RC4。[物理验收与回放](../../../vulsim-artifacts/autopipe-model-calibration/nangate45-constant-mul-acceptance-20261208/README.md) |

直接结构初版的 ASAP7 Mul128 四级 1200 ps 请求暴露了宽归约时延低估。旧首选的 256 位 G1798 本体实测为 1301.57 ps，预测为 970.66 ps。接入 G 末级时延后，模型改选同为 8 位分块的另一种放置，所需周期从 1466.83 ps 降到 1298.32 ps，面积从 14687.38 µm² 降到 13672.44 µm²。[初版逐级路径](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/mul128/findings.md) · [修正后回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/G1798/pool-replay.json)

ASAP7 混合输入 Mul 本体的新时延候选留在实验档案。冻结后的 `84×47` 独测有 30 个正式 GRT 点，本体时延 WAPE 从 9.03% 降到 3.61%，两个位型同周期差的中位数实测为 +31.65 ps，模型给出 0 ps。当时单独接入这项候选会误选较慢、面积较大的 16 位分块。随后修正 G 时延的实验恢复了原形首选。现行资源的 Mul 本体时延使用直接结构初版的响应参数。[Mul 本体时延与整机反例](../../../vulsim-artifacts/autopipe-model-calibration/mul-timing-phase-calibration-20261205/README.md) · [G 时延联合回放](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md#固定候选回放)

软件验收覆盖 VUL 与 Python 同源的候选、评分轨迹、寄存器位置、首选和功能仿真。RC4 接入核对六组请求的 63 个候选和关闭 AutoPipe 的 11 份 RTL。初版归档还记录了预算排序中的浮点舍入反例与宽结果装回检查。[初版双入口](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/dual-entries.json) · [预算浮点反例](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/period-calibrated.json) · [260／264 位结果装回](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/mul128/embedding-regression.json) · [RC4 双入口与构建身份](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/release-entries.json) · [回归命令](pitfalls.md#排查和提速的最小工作流)

## 重新拟合与扩展

`2f9fff7` 保存直接结构初版之前的模型。当时 ASAP7 的 G 时延使用中心化指数响应，面积以融合逻辑覆盖面积乘指数修正。Nangate45 的 G 时延和面积曾按比例使用不同查询周期下的 ASAP7 参考值。从 `8945055` 起，28 个直接结构函数采用各自工艺的系数。

历史参数、备用的小算子 v5、早期 G/S 截断版、测量标签和训练入口按版本保存在仓库外实验归档。更新推理资源时，同步更新清单、软件预测回归和资格说明，分别对照结构留出、同一候选池及同配方完整 RTL。命令行使用和新设计入口见[生成与测试指南](../autopipe.md)。备用参数和对比曲线见[已发布与备用模型索引](model-calibration-progress.md#已发布与备用模型索引)。
