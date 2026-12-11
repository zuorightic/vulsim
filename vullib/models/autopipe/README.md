# AutoPipe 模型资源

正式入口使用 `manifest.json` 登记的发布候选。ASAP7 和 Nangate45 分别加载本工艺的 14 个直接结构响应，包括五族小算子的时延和面积、G 的时延和面积、输入服务及外部输出捕获寄存器的面积。两种工艺各有 Mul 压缩树面积参数，Nangate45 的直接结构资源还包含独立末级 G 时延系数和数据路径边界。生成记录包含 `numerical_model` 和 `model_manifest_sha256`。[发布候选清单](manifest.json)

| 资源 | 用途 |
| --- | --- |
| `asap7/direct-structure.json`、`nangate45/direct-structure.json` | 两套工艺的直接预测系数、结构特征、训练均值与尺度、参数来源指纹 |
| `asap7/response.json` | ASAP7 继承的内部状态、控制、shared、实际边界和功能计价参数，以及前一版响应身份 |
| `asap7/characterization.json`、`nangate45/characterization.json` | 本体预算与等效采样周期的转换合同 |
| `nangate45/package.json`、`arithmetic.json` | Nangate45 继承包的资源及参考函数身份。直接响应由本工艺的 `direct-structure.json` 提供 |
| `nangate45/state-shared.json`、`cell-cover.json` | Nangate45 的状态、控制、shared、实际边界及合法功能单元覆盖 |
| `profiles/` | 目标工艺与测量流程身份 |
| `fixed_op_width_v1.json`、`workloads.json` | B/C 的静态权重和登记的结构搜索语法 |
| `manifest.json` | 模型名称、资源 SHA-256、替换范围及精度资格 |

Nangate45 的 `package.json` 以相对路径引用同目录的四个资源，并逐一校验 SHA-256。校准记录的 `audit[].sha256` 标识原始测量样本。生成 RTL 所需的系数和时序参数已写入发布资源，使用者只需检出仓库及 RTLzz 子模块。

每个 G 的归约项、下游引脚接线和捕获寄存器来自当前候选的编译图、流水位置和状态记录。发布候选可在编译时直接为支持范围内的新形状求值。S 两项直接面积使用整机请求周期，小算子和 G 在 D 搜索中使用局部等效周期。发布清单的 `qualification` 和 `full_D_ready` 字段记录当前模型的诊断资格，`replaced_per_platform` 列出本版覆盖的响应。[模型清单](manifest.json)

在仓库根目录运行 `python3 -B -m tools.autopipe check-models` 核对资源。构建收据、候选池及 D 评分记录绑定模型清单。升级模型后按新清单执行构建和回归。[生成与测试](../../../doc/userguide/10-autopipe.md)
