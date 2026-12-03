# AutoPipe 直接结构模型发布候选验收

2026-12-02 验收的直接结构参数随后随 VULSim `8945055` 入库。对照基线为 `2f9fff7`（RTLzz `8c136652`）。本次验收的模型清单 SHA-256 为 `21a698285b5699652b7da0192f24e825beaff45a30f15a3c6203269529e16a72`。两个工艺各替换 14 个响应，发布资格为 `diagnostic_only`、`full_D_ready=false`。[资源与边界](models.md)

## 软件回放

使用正式生成器的工艺绑定、图、状态和位置读取逻辑，逐候选调用正式运行时的 `optimize`。参考值取自独立冻结的组合实验。生成器输出的候选池、评分轨迹、选择记录和 VUL 返回记录都包含模型身份。预算搜索由当前候选的接线派生 G 描述及其摘要。[发布候选选择记录](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/selection.json)

| 项目 | 结果 |
| --- | --- |
| 固定候选 | 8 个算例，38 个池，761 条记录，353 份不同 RTL |
| G 的逐位输入 | 5,738 个区域出现次数，466 个不同局部描述，逐字段与归档一致 |
| 局部等效周期 | 103,844 项，最大绝对差 0 ps |
| 分级预测 | 4,489 项，组合时延、边界、所需周期的最大绝对差均为 0 ps |
| 整机与选择 | 全部候选的预测周期、总面积与归档相同，38 个池的完整排序和首选均一致 |
| 独立公式核对 | 28 项响应共 12,970 次函数核对，最大绝对差 3.50e-10 以内 |
| 新位宽 | 固定池以外的三项 37 位 G，37 个 Mux 引脚及 37 位直接捕获，装回顶层通过 192 周期、576 项检查 |

候选脚本和原始逐项记录保存在实验目录。运行时只使用 Git 内的模型和编译输入。[完整候选核对](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/fixed-summary.json) · [接线核对](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/live-g/extraction-parity.json) · [新设计](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/live-g/novel-design.json)

## VUL 与 Python 同源验收

Python 直接使用 VUL 生成的源请求。两入口使用相同的复位、端口、流水级数、工艺、周期及拆分粒度。以下六组的候选、每一候选的评分轨迹、胜出 RTL 和寄存器位置均一致。装回后的 VUL 顶层通过现有整数、valid 和复位参考仿真。[六组实测结果](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/dual-entries.json)

| 算例 | L | ASAP7 请求 ps / 候选数 / 选中块宽与段宽 | Nangate45 请求 ps / 候选数 / 选中块宽与段宽 |
| --- | ---: | --- | --- |
| MAC32 | 2 | 1200 / 12 / (16,0) | 1500 / 12 / (8,0) |
| Add512 | 4 | 1000 / 8 / (0,128) | 1000 / 8 / (0,128) |
| Mul128 | 4 | 1200 / 12 / (8,0) | 1100 / 12 / (32,0) |

仓库回归命令如下。NumPy 2.4.3 为本次验收使用的版本。Karatsuba256 的一个预算方案评分与另一方案仅差一个 float64 可表示的间隔，改变求和顺序会让一个节点的局部周期偏离 16.71 ps。测试固定了该反例。VUL 装回时显式将归约和扩展到声明的输出位宽，在 Mul128 的 260/264 位输出上通过 Verilator。[预算反例](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/period-calibrated.json) · [位宽回归](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/mul128/embedding-regression.json)

```bash
python3 -B -m unittest discover -s tools/autopipe/tests -v
python3 -B regression/generator_autopipe.py
python3 -B regression/generator_autopipe_grammar.py --jobs 2 --cases mac32-asap7 mac32-nangate45 add512-asap7 add512-nangate45 mul128-asap7 mul128-nangate45
```

## 完整 RTL 的覆盖与限制

复用 101 个同配方完整 RTL 测点，周期 WAPE 从 15.33% 降至 9.44%，总面积从 13.37% 降至 8.46%。12 个有成对读数的改选请求中，组合占优 8 个，基线占优 4 个。这批测点已经用于诊断。本次接入新增物理测点为 0。[应用测量结果](../../../vulsim-artifacts/autopipe-model-calibration/provisional-direct-op-prerepair-g-direct-s-20261202-v1/application-metrics.md)

ASAP7 Mul128 的四级、1200 ps 请求中，同池 12 份 RTL 完成了小算子、G、S 的八种组合消融。只换 G 就使首选从 `334ab0c95758` 转为 `6817bae88bb6`。新首选的 G1798 在最坏路径上实测 1301.57 ps，预测 970.66 ps，低估 330.91 ps。其余有效时间预测比实测高 32.50 ps，整级最终预测 1168.42 ps、实测 1466.83 ps。该 G 的松端平台为 977.78 ps，单独放宽局部周期无法覆盖差值。此项作为宽归约的精度反例保留。

逐级报告读取器已补上对核心输出寄存器别名及流水 valid 位的识别。只读复核 17 个已有 GRT 数据库后，可核验捕获级从 91 增至 99。原有 91 个读数复现，修正口径的逐级周期 WAPE 为基线 12.66%、候选 10.38%。[路径、消融与复现方法](../../../vulsim-artifacts/autopipe-model-calibration/rc-direct-20261202/mul128/findings.md)

## 2026-12-03 G 消费者接线回归

VULSim `061f22a`、RTLzz `e461d2c` 接入 `compiled-g-pin-loads-v2`，可追踪 G 经切片、拼接和常量右移到消费者引脚及寄存器捕获的接线。已知负载类型使用现有特征，具名且能解析接线的其他类型按通用特征估价。本次沿用两种工艺的四组 G 发布系数。[接线与模型合同](models.md#g-归约与融合区域) · [运行时接入验收](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/acceptance.json)

- **固定候选与物理对照。** 38 个池、761 条候选的排序和首选全部复现。103,844 个局部等效周期、4,489 条分级预测及整机周期和面积与原发布验收数值一致。按 RTL 指纹回放 101 个已有同配方后端测点，周期 WAPE 为 9.44%，面积 WAPE 为 8.46%。[固定池回放](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/fixed-summary.json) · [完整 RTL 同点结果](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/whole-rtl-recheck.csv)
- **新接线与功能。** ASAP7 Montgomery256、32 级的 1500 ps 和 3000 ps 两个请求各完成 23 个候选评分，首选预测最小周期分别为 1756.58 ps 和 2351.32 ps，均通过 96 周期功能仿真。G567 的 258 个比较器引脚以及 Sub、Mux 各 256 个引脚按位核对。19 位三项和接 XOR 的新设计通过 192 项整数检查。G 负载追踪限定在消费侧，65 份图、89,618 个节点的普通算子位需求与原版本一致。[两池选择对照](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/mont-parallel-replay/full-trace-equivalence.json) · [XOR 验收](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-runtime-20261203-v1/xor19-verified/summary.json) · [位需求回归](../../tools/autopipe/tests/test_reduction_shift_wiring.py)

### 实际负载补测与系数选择

G 实际负载补测完成 1,530 个正式点。其中 1,526 个取得常规标签，4 个 Nangate45 G128 点在 hold 缓冲器上限下按例外采集，单列评估。原始报告保留了正式点与试测去重、几何分组及例外点的测量条件。[最终计数](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/progress.json) · [例外点审查](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/attempts/repair-20261201/hold-cap-review.json) · [补测后拟合评估](../../../vulsim-artifacts/autopipe-model-calibration/g-real-loads-v1/fit/repaired-standard-v1/findings.md)

| 发布 G 的本体 WAPE | 实际负载验证 | 历史域验证 | 原独测回放中的实际负载 |
| --- | ---: | ---: | ---: |
| ASAP7 时延 | 13.03% | 3.75% | 8.74% |
| ASAP7 面积 | 9.41% | 3.90% | 7.47% |
| Nangate45 时延 | 8.88% | 5.46% | 7.01% |
| Nangate45 面积 | 9.47% | 3.19% | 10.68% |

两种工艺的实际负载验证集各含 15 个源、6 组本体几何、225 点。ASAP7 时延采用通用引脚修正后，实际域误差降至 12.55%，历史域升至 5.09%。六种重拟合候选按一域改善且另一域至少持平的准则比较，四个响应均保留补测前扩展 G 的参数。比较器的引脚追踪通过软件检查，其负载对 G 本体物理代价的影响仍缺实测覆盖。[逐响应决策](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/experiment.md) · [验证曲线](../../../vulsim-artifacts/autopipe-model-calibration/g-consumer-generalization-20261203-v1/g-consumer-validation.pdf) · [跨几何对照](../../../vulsim-artifacts/autopipe-model-calibration/g-structure-generalization-20261202-v1/experiment.md)
