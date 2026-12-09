# AutoPipe 模型校准计划与资料

当前校准对照为 VULSim `71037bc`、RTLzz `e461d2c` 和 RC5，模型清单 SHA-256 为 `14a3e5f0c1a9073736078cec3129a40e04dbe55f87f74afaca4b105039105e92`。优先验证完整 D 的覆盖和精度，按工艺与适用范围取得 `full_D_ready` 资格。[模型清单](../../vullib/models/autopipe/manifest.json) · [当前模型](models.md)

## 后续校准计划

### 1. 完整 D 资格（优先）

1. **登记资格范围与对照。** 按 ASAP7 和 Nangate45 列出拟验收的无符号算子、G、位宽、周期、捕获和消费者组合，以及适用的后端配方。冻结 RC5 和既有候选池，登记已用于开发的物理读数与独测结构。根据历史误差、物理重复性和整机选型对误差的敏感度，在查看独测结果前确定窗口误差、整机时延与面积及近阈值误判的验收口径。以正式入口复现基线，记录完整计价、等效周期外推、缺价和预测超期的数量及来源。[实现范围](implementation.md#对照方法与支持范围) · [历史固定池](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-selection-20261208/fixed-pools.json)
2. **补齐预算换算。** 先复用已有标签，核对 ASAP7 Sub、Compare 的族专属采样窗口能否替代跨族中位数，以及 Nangate45 Sub、Compare、Mux 的隔离候选能否迁移到非 NTT 结构。用直接捕获、带同级消费者和多端点分别检验窗口，记录 Mux 数据端与选择端的差别。两种工艺都核查单独计价的 `sbb`，验证借位语义和实际外壳后补齐换算分派。系数按工艺和算子族共享，实例的等效周期从编译图和预算计算，生成时使用已校准的模型。需要区分不同解释时再做成对补测。[当前工艺合同](models.md#采样窗口与等效周期) · [Nangate45 实验窗口](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/ntt-recheck.json)
3. **验收等效周期与整机结果。** 按下节检查求解残差、同周期外壳实测及整机迁移，并完成周期响应形状检查。把 Nangate45 的 G118 等效周期及整机偏差和 Mul128 两级 2200 ps 的达标误判作为历史回归。另用冻结后新结构的整机 STA、面积和同配方成对改选验证迁移。逐工艺报告误判达标和误判超期、超期量、面积代价及预算反馈导致的查询变化。[G118 的外壳与整机读数](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/README.md#g118-的等效周期与物理读数) · [Mul128 选型](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/release-recheck.json)
4. **接入并报告资格。** 窗口、本体、整机和软件回归通过后，按工艺和适用范围登记资格。仅当请求所需的计价和换算都在合格范围内且完整评分时，请求结果才可报告 `full_D_ready=true`。对外推、缺价和转换失败保留原因并验证诊断。发布清单的总资格对应其声明的工艺和范围。同步校验构建与缓存身份、VUL/Python 双入口、RTL 功能和关闭 AutoPipe 的普通生成、原 `PIPELINE`、`--circt` 三条路径。[换算收据](../../tools/autopipe/workload_final_adapter.py) · [选型输出](../../tools/autopipe/generate.py)

### 2. 等效周期的验收方法

整机请求周期 `T_clk` 约束每一级。级内联合分配得到本体预算 `b_v`，再求出相容采样外壳留给本体约 `b_v` 时间时的查询周期 `tau_v`。整机物理测量仍使用 `T_clk`。[时间语义](implementation.md#时间语义)

1. **数值求解。** 对实际传入模型的 `tau_v` 复算 `B_char(tau_v) - b_v`。现有 `0.05 ps` 是模型方程的求解容差，物理误差按下两项验收。直接捕获、固定边界且无其它算术时，用 `(b_v + H_char) / alpha` 核对反解。带消费者时记录各端点窗口、有效区间、无根、多根和区间扩展。多根按各自的本体价格和整级结果评估，记录未覆盖的根组合。[反解实现](../../tools/autopipe/equivalent_period.py)
2. **同周期物理核对。** 用留出的相容外壳在 `tau_v` 或其两侧测量，核对实际 SDC／ABC 周期。对 `alpha=1` 的路径，实测可用窗口等于该路径的本体段时延加该路径的 setup slack，再对相关端点取最小值。保留时延和 slack 的路径对应，分项核对其它算术和边界。以 `实测窗口 - b_v` 判断请求是否给出了预定的可用时间，逐工艺和算子族报告偏差和绝对误差分布。两侧测点能夹住预算时，报告对应的物理周期区间及 `tau_v` 是否命中。另对照同周期的本体面积和时延。进入本体平台后，报价可能随周期保持相同，仍按实测窗口判断换算。[采样窗口定义](implementation.md#时间语义) · [逐位路径对照](../../../vulsim-artifacts/autopipe-model-calibration/nangate45-stage-timing-20261207/composed-paths.json)
3. **整机物理核对。** 先固定完整 RTL、`T_clk`、流水位置和 `b_v`，用同配方 GRT 路径核对本体、消费者、实际边界与整级周期，核对面积。再恢复预算反馈和排序，检查查询周期变化和实测改选。若外壳的窗口和本体均吻合而整机路径仍偏，先定位预算分配、实际端点和采样外壳与实际路径间的差别。串联路径的剩余误差用留出结构检验 Mul 逐位时延和 Sub 消费者负载。[窗口及路径消融](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/ntt-model-ablation.json) · [Sub 消费者路径](../../../vulsim-artifacts/autopipe-model-calibration/sub-consumer-arcs-20261207/README.md)

### 3. 周期响应的形状检查

- **先验证窗口。** `alpha*T` 表示采样约束给出的可用时间。扣除边界和其它算术时，消费者的延迟仍使用它在相同 `T` 下的本体响应。冻结本体模型，先用直接捕获核对固定边界下的窗口斜率，再用带消费者和多端点的扫描核对转折附近的窗口斜率、最紧端点切换和反解所得的根。[窗口与反解](implementation.md#时间语义)
- **再验证本体响应。** 固定 RTL、结构、外壳和后端配方，扫描实际请求周期。按工艺、算子族和指标分开叠加实测点和预测曲线，核对两端平台的高度和斜率、转折起点、宽度与变化方向。当前模型用截断后的 `(T - L) / W` 控制两端平台之间的平滑过渡。有平台证据的范围应保留平台，避免用贯穿全周期的 `T` 或 `1/T` 比例项拟合。实测有持续漂移或多次切换时，核对路径和后端阶段，按独立留出决定形状及其适用范围。关键差值接近种子波动时，用相同种子成对复核。[本体曲线](models.md#共享响应形式) · [历史曲线对照](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-git-comparison-20261208/README.md) · [后端种子对照](../../../vulsim-artifacts/autopipe-model-calibration/sub-seed-generalization-20261207/README.md)

### 4. 其它模型残差

- 依完整 D 验收中的误差归属，安排常量 Sub、Compare 面积和 ASAP7 混合输入 Mul 时延。Nangate45 Compare 按阈值两侧、ULT／ULE、直接捕获与实际消费者留组，73 位对照保留为面积方向的反例。ASAP7 混合 Mul 优先核对松端同周期位型差。[NTT 归属面积](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/ntt-entry-grt-readout.json) · [Compare 冻结独测](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/compare-orientation-results.json) · [ASAP7 Mul 时延](../../../vulsim-artifacts/autopipe-model-calibration/mul-timing-phase-calibration-20261205/README.md)

## 采样与有效标签

- 结构登记包含工艺、算子族、输入及运算位宽、有效结果位、固定位、驱动、捕获与消费者接线。先做最少的成对诊断，确认能区分假设后，再按现有正式合同做紧凑、适合、宽松各 5 个不同请求周期。保留预设档位，以实测 setup WNS 和请求周期比值另报覆盖。[首轮采样矩阵](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/matrix.json)
- 标签绑定 RTL 指纹、工艺、工具与配方、请求周期、采样外壳和测量阶段。用可归属的 GRT 报告计本体面积和组合时延，有完整标签的 setup 违约点也用作拟合。正式点按结构、工艺和请求周期去重，保留试测、失败、恢复与物理例外的出处。[标签归属](models.md#数据与标签) · [计数回归](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/test_campaign_accounting.py)

## 拟合与发布验收

1. 按工艺、算子族和指标拟合共享系数。特征取自当前编译图，应用名、RTL 哈希和具体常数的身份用于定位实验。按结构源划分训练与留出，同源周期点和等价 RTL 同组，G 按本体几何将不同负载一并留出。已用于选择特征、拟合或诊断的整机数据标为回归，冻结后以新结构独测。
2. 分别报告面积与时延的留出误差、各区间的偏差、同周期成对差及变化方向。然后回放同一候选池的局部等效周期、逐级预测、总面积、完整排序和首选。按同工艺、同周期、同配方的实测比较改选。缺标签且关系到发布判断的改选优先成对补测。
3. 接入时核对模型清单、工艺覆盖、资格、缓存身份与两入口的 RTL、排序及功能。回归关闭 AutoPipe 的普通生成、原 `PIPELINE` 和 `--circt`。若证据指向公共位宽推导、算术语义、候选覆盖、采样合同或发布参数变动，先给出反例、影响范围和取舍。[运行入口与验证](../autopipe.md#软件验证)

## 已发布与备用模型索引

| 用途 | 模型或曲线 |
| --- | --- |
| 现行 | [RC5 模型清单](../../vullib/models/autopipe/manifest.json) · [公式与工艺覆盖](models.md) |
| 历史对照 | [直接结构初版曲线](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-response-v1/autopipe-direct-structure-comparison.pdf) · [初版与 RC4 的响应曲线](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-git-comparison-20261208/autopipe-direct-structure-git-comparison.pdf) · [补测前后 G 曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/autopipe-g-before-after-recovery-atlas.pdf) |
| 备用 | [小算子 v5 参数](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/candidate.json) · [曲线](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/fit/operator-smooth-plateaus-v5-20261130/autopipe-smooth-plateaus-v5-atlas.pdf) |
| 备用 | [G／S 早期周期截断参数](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/candidate.json) · [三版曲线](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/fit/gs-smooth-period-20261130/autopipe-g-s-smooth-period-three-models.pdf) |

## 已完成实验的原始记录

下表指向与仓库同级的 `vulsim-artifacts`。此前进度页的逐轮记录可由 `git show 31352cc:doc/mission/model-calibration-progress.md` 查阅。

| 实验 | 归档 |
| --- | --- |
| 首轮小算子、G 与 S／shared | [采样标签](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/progress.json) · [G 评价](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/reduction/evaluation.json) · [S／shared 评价](../../../vulsim-artifacts/autopipe-model-calibration/operators-20261123-v1/state-shared/evaluation.json) |
| G 消费者与实际负载补采 | [采样合同](../../../vulsim-artifacts/autopipe-model-calibration/structure-coverage-20261130-v1/README.md) · [实际负载拟合结果](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md) · [接线软件验收](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/acceptance.json) |
| 已知位传播与 ASAP7 校准 | [已知位回归](../../../vulsim-artifacts/autopipe-model-calibration/operator-known-bits-20261203/README.md) · [Mul 面积](../../../vulsim-artifacts/autopipe-model-calibration/mul-compressor-order-20261204/README.md) · [G 末级时延](../../../vulsim-artifacts/autopipe-model-calibration/g-split-timing-calibration-20261205/README.md) |
| Nangate45 G 时延、寄存器边界和 NTT 隔离实验 | [G 跨结构验收](../../../vulsim-artifacts/autopipe-model-calibration/g-frontend-20261208/README.md) · [边界与 NTT](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/README.md) |
| Nangate45 Mul 面积 | [冻结独测、整机迁移与 RC5 入口回归](../../../vulsim-artifacts/autopipe-model-calibration/nangate45-constant-mul-acceptance-20261208/README.md) |
| 初版与 RC4 的候选对照 | [38 个固定池与九例软件选型](../../../vulsim-artifacts/autopipe-model-calibration/direct-structure-selection-20261208/README.md) |
