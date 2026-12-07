# AutoPipe 当前模型的拟合函数与调用合同

正式生成入口使用 `direct-structure-op-prerepair-expanded-g-direct-io-asap7-mul-area-rc2`。ASAP7 和 Nangate45 各有 14 个直接结构响应，包括小算子、补测前扩展 G 和 S 的两项直接结构寄存器面积。ASAP7 Mul 面积包含已验收的压缩树特征。资源的身份和精度资格由清单给出。[模型清单](../../vullib/models/autopipe/manifest.json)

## 资源与职责

| 预测项 | 当前模型的计价 | 使用的周期 |
| --- | --- | --- |
| Add/ADC、Sub/SBB、Mul、Compare、数据 Mux | 五族各有本体时延和面积函数，每个工艺独立拟合 | 当前算子的局部等效周期 |
| G | 每个归约区域的本体时延和面积，所有成员归根计价一次 | 当前区域的局部等效周期 |
| S 的输入服务、外部输出捕获 | 两组寄存器各自的面积 | 整机请求周期 |
| S 的原生流水寄存器、控制、实际边界 | 沿用此前的原生状态面积、控制时延和边界函数 | 控制模型用整机请求周期 |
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

ASAP7 无符号 Mul 面积从已知位和保留位切片估计压缩树，统计可共同实现的半加器、全加器及未配对的布尔门。对紧端或松端，将三项工作量分别乘以该平台的共享系数，得到直接捕获面积 `P_tree`。设 `r` 为常量 `1` 引入的移位副本占有效部分积的比例。实际负载下的平台面积为 `P_old_actual + r × (P_tree - P_old_direct)`，其中 `P_old_direct` 是旧公式对同一算子直接捕获时的面积，`P_old_actual` 读取实际捕获和消费者。(r=0) 时直接使用旧公式。两端仍按上述转折周期插值。使用范围及固定候选回放见实验归档。[运行时公式](../../tools/autopipe/direct_structure.py) · [特征提取](../../tools/autopipe/mul_compression_area.py) · [独测和整机验收](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/README.md)

### G 归约与融合区域

RTLzz 给出归约根、成员、项与位列。运行时从当前候选的编译图、流水位置和寄存器槽位解析各个 G 输出位所接的同级消费者和直接捕获组。描述符包含归约几何、各类消费者的实接引脚数、被使用的输出位比例、峰值扇出和直接捕获位数等。G 本体、下游消费者本体和捕获寄存器分别归各自的模型计价。[提取当前设计的接线](../../tools/autopipe/reduction_loads.py) · [预测特征与支持的消费者](../../tools/autopipe/direct_structure.py)

接线提取规则 `compiled-g-pin-loads-v2` 会穿过无符号常量右移、切片和拼接，沿流水位置追踪到有效引脚或捕获位。发布系数对具名、位接线可解析的未登记负载也能使用受载位比例、峰值扇出、捕获位比例和消费者数量。评分中 `G_load_estimates` 给出各区域的消费节点、端口、位段和引脚数，使用通用估价的 G 标记为 `generic_wiring_accuracy_pending`。新类型的物理精度可用 G 本体测量验证。门输入数和消费者专属系数的拟合对照见[实际负载验证与系数选择](release-candidate-20261202.md#实际负载补测与系数选择)。

软件回放与正常编译使用同一运行时。一次预算搜索中，接线描述只绑定一次，不同的局部周期共用该描述。类型专用特征覆盖 add、adc、sub、mul、not、shl、reduction、mux，其余可解析类型使用通用接线特征。不同接线可能得到相同统计量，例如下游 Sub 对侧操作数补零范围不同而 G 实接引脚相同。

ASAP7 无符号 G 的时延特征按 RTLzz 发出的有序归约项估计左结合前缀宽度。末项有效宽度大于前缀时，按当前综合配方建模为前缀压缩树接独立末级加法。沿实际消费与捕获位求出相对融合结构的逻辑深度、进位深度与负载路径差额，再输入原时延响应。归约依然整体计价一次。已验证范围和外推资格见模型清单与独测记录。[时延特征](../../tools/autopipe/reduction_timing.py) · [物理与整机验收](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md)

### S 状态、控制与 shared

`input_service` 和 `external_state` 用数据位、信号数、valid 位、使能域、复位置一位数作工作量，用流水深度、各域和字的位数、输入端口规模等特征决定曲线。内部流水寄存器 `native_state` 继续使用原状态面积系数。控制按 native enable、native valid、输入 valid 和外部 valid 分项估时，并保留端口及复位代理检查。shared 按整个设计计算一次，普通非算术逻辑按局部 Boolean DAG 和相应工艺的合法库单元计价。[状态投影和整机合成](../../tools/autopipe/workload_diagnostic.py)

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

随仓库发布的组合在 38 个固定池的 761 条候选上做过实验对照，覆盖九例中的八例。101 个同配方完整 RTL 测点上，Git 基线到组合的整机最小周期 WAPE 由 15.33% 变为 9.44%，总面积 WAPE 由 13.37% 变为 8.46%。12 个改选且有成对读数的请求中，组合占优 8 个，Git 占优 4 个。WAPE 按绝对误差之和除以实测值之和计算。这批样本包括已消费的历史数据。[完整 RTL 验收](release-candidate-20261202.md#完整-rtl-的覆盖与限制)

ASAP7 Mul128、四级、1200 ps 是一次误选。新组合对首选的第三级预测 1168.42 ps，实测 1466.83 ps。同一条路径上，256 位 G1798 的内部物理路径为 1301.57 ps，局部模型预测 970.66 ps。当前函数可用于预测新位宽，但此例显示，宽归约在完整设计中的平台高度仍可能被低估。

## 重新拟合与扩展

`2f9fff7` 保存此前的 Git 模型。当时 ASAP7 的 G 时延使用中心化指数响应，面积以融合逻辑覆盖面积乘指数修正。Nangate45 的 G 时延和面积曾按比例使用不同查询周期下的 ASAP7 参考值。本轮替换的 28 个函数独立采用对应工艺的系数。原工艺包继续提供控制、共享开销、数据边界、采样窗口和资源身份。

历史参数、备用的小算子 v5、早期 G/S 截断版、测量标签和训练入口按版本保存在仓库外实验归档。更新推理资源时，同步更新清单、软件预测回归和资格说明，分别对照结构留出、同一候选池及同配方完整 RTL。命令行使用和新设计入口见[生成与测试指南](../autopipe.md)。备用参数和对比曲线见[已发布与备用模型索引](model-calibration-progress.md#已发布与备用模型索引)。
