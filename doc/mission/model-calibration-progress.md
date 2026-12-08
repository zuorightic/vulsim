# AutoPipe 模型校准计划与资料

当前资源为 RC5，Nangate45 Mul 面积的校准对照为 VULSim `31352cc`、RTLzz `e461d2c` 和 RC4。后续优先处理 Nangate45 的复杂串联时延、常量 Sub 与 Compare 面积，以及近阈值选型。当前公式、工艺覆盖和资格以模型清单为准。[模型清单](../../vullib/models/autopipe/manifest.json) · [当前模型](models.md)

## 后续校准计划

### 1. Nangate45 常量 Sub 与 Compare 面积

- 先从现有 NTT 标签分解 Sub 本体面积残差，定位固定输入位、有效结果位和进借位结构各自的影响。常量阈值 Compare 已有候选，73 位对照的相对面积方向仍预测错误。后续按阈值在两侧、ULT／ULE、直接捕获与实际消费者留组核对。Add/ADC、全动态 EQ 和 Mux 的面积复查按整机残差排序。[NTT 归属面积](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/ntt-entry-grt-readout.json) · [Compare 冻结独测](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/compare-orientation-results.json)

### 2. Nangate45 复杂串联的等效周期与时延

- 对现有 Compare、Sub、Mux 实验窗口做按源留组验证。重点核对 Mux 训练窗口与留出窗口的差异怎样传入级内分配、整机周期和选型。用隔离包分开回放窗口、Mul 逐位时延、Sub 负载及其组合，分别看固定局部预算与恢复预算搜索后的结果。原有候选数据可用于诊断，另用未消费的非 NTT 串联结构做物理验证。[窗口与组合消融](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/ntt-model-ablation.json) · [Mul 逐位与输入弧](../../../vulsim-artifacts/autopipe-model-calibration/mul-output-profiles-20261207/README.md) · [Sub 消费者路径](../../../vulsim-artifacts/autopipe-model-calibration/sub-consumer-arcs-20261207/README.md)
- 正式的 Nangate45 预算换算当前覆盖 Add、Mul、G。比较器、Sub、Mux 的实验窗口通过跨结构和双入口验收后，再确定支持范围。单独出现的 `sbb` 缺独立的预算换算分派，后续需要从含进借位且单独计价的结构验证覆盖。[工艺合同与外推范围](models.md#采样窗口与等效周期)

### 3. 近阈值选型与跨工艺回归

- 将 Nangate45 Mul128 两级 2200 ps 的达标误判和 G118 的等效周期余差作为固定回归。先用现有同 RTL 的 STA 分开看本体、发射、捕获和时钟偏斜。只有编译图中可取得的特征能在新结构上解释差异时，再做最小成对补测。差值接近已有种子波动时，用相同种子成对比较，并报告超期量、面积和已有实测中的更优候选。[近阈值选型](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/release-recheck.json) · [预算反馈与边界分解](../../../vulsim-artifacts/autopipe-model-calibration/ng45-joint-20261208/README.md#固定候选的补充物理验收)
- 涉及共享特征或预算代码的提案同时回放 ASAP7 与 Nangate45。ASAP7 宽混合输入 Mul 本体时延留作后续诊断，优先用新结构验证已有候选对松端同周期位型差的预测。[ASAP7 Mul 时延与位型差](../../../vulsim-artifacts/autopipe-model-calibration/mul-timing-phase-calibration-20261205/README.md)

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
