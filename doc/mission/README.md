# AutoPipe 维护文档

AutoPipe 在源码声明的流水级数和目标周期下，搜索算术拆分方式与寄存器位置，用后端代价模型预测各候选的时序和面积。仓库提供 ASAP7 和 Nangate45 的模型资源。生成 RTL 和运行示例从[使用指南](../autopipe.md)和[项目示例](../../README.md#运行示例)进入。

## 实现与维护

| 要查的问题 | 文档 |
| --- | --- |
| VUL 和 Python 如何生成候选，分配局部预算并选出 RTL？ | [编译、候选与完整计价](implementation.md) |
| 当前发布了哪些函数，各工艺覆盖哪些算子、负载和寄存器？ | [模型公式、精度与资格](models.md) |
| 如何核查流水周期、G 的计价归属、缓存及后端测量口径？ | [排查与已知限制](pitfalls.md) |
| 接下来校准什么，如何采样和验收，去哪里找已发布及备用模型的参数、曲线？ | [校准计划与资料](model-calibration-progress.md) |
| 流水拆分有哪些待试验方向？已确认哪些功能问题？ | [优化方向](pipeline-improvements.md) · [待修复的功能问题](pipeline-improvements.md#待修复的功能问题) |
| 如何让 AutoPipe 同时考虑 `REQUEST` 的固定级、级内时间预留、算术拆分和寄存器放置？ | [跨周期事务流水线实施计划](transaction-pipeline-plan.md) |

## 验收与研究背景

- 模型验收按 Git 版本记录固定候选池、同配方实测、改选和软件回归，涵盖直接结构初版、G 消费者接线及后续两工艺的校准。[模型发布验收](models.md#精度与数据职责)
- 原始任务书保留了 A/B/C/D 对照的设计意图，以及最初对整数、除法、浮点和后端实验的研究目标。当前支持范围列在实现文档中。[初始任务原文](lxy.md) · [当前支持范围](implementation.md#对照方法与支持范围)

## 代码与数据入口

| 位置 | 用途 |
| --- | --- |
| [vulrtlgen](../../tools/vulrtlgen.cpp) · [VUL 接入](../../src/autopipe_bridge.cpp) · [RTLzz](../../rtlzz/) | 提取计算块、生成候选 RTL、装回原模块 |
| [AutoPipe 运行时](../../tools/autopipe/) · [发布资源清单](../../vullib/models/autopipe/manifest.json) | 按工艺加载参数、计价、排序，并校验模型身份 |
| [示例](../../example/autopipe/) · [预测回归](../../tools/autopipe/tests/) · [VUL 集成回归](../../regression/generator_autopipe.py) | 复现生成、核对预测与功能 |
| [已完成实验的原始记录](model-calibration-progress.md#已完成实验的原始记录) · [已发布与备用模型索引](model-calibration-progress.md#已发布与备用模型索引) | 找历史采样、拟合报告和曲线 PDF；原始产物位于与仓库同级的 `vulsim-artifacts` |

复算历史结果时，记录 VULSim 提交、RTLzz 子模块提交及模型清单指纹。模型资源中的历史身份字段和哈希用于校验。更换参数时，用冻结版本回放同一批候选并核对完整 RTL 测量；各工艺的诊断资格和外推范围见[精度与数据职责](models.md#精度与数据职责)。
