# 使用当前模型生成 RTL

模型参数位于 `vullib/models/autopipe/`，推理、候选选择、编译入口和软件测试位于 `tools/autopipe/`。示例输入位于 `example/autopipe/`。这些文件足以在新检出中重新编译 RTLzz 并生成 RTL，不需要历史实验目录、服务器脚本、后端数据库、研究账本或本机预编译程序。

正式入口使用同一套发布候选组合。ASAP7 和 Nangate45 各有 14 个新响应，覆盖五族小算子的面积和时延、G 的面积和时延、输入及输出捕获寄存器的面积。G 从当前候选的编译图读取归约项、逐位负载和捕获寄存器，按结构及局部周期计价。其余状态、控制、共享开销和预算换算沿用原模型。[函数形式与各工艺的覆盖范围](mission/models.md)

## 依赖和编译

从包含本目录的版本拉取仓库，并初始化 RTLzz 子模块：

```bash
git clone --depth 1 --branch master \
  --recurse-submodules https://github.com/zuorightic/vulsim.git
cd vulsim
git submodule update --init --recursive
```

运行环境需要 Linux、Python 3.10 或更新版本、NumPy、CMake 3.20 或更新版本，以及 LLVM/Clang 18 开发包。功能仿真使用 Icarus Verilog。在已配置 LLVM 18 软件源的 Ubuntu 上可执行以下命令。

```bash
sudo apt install python3 python3-numpy cmake make g++ llvm-18-dev clang-18 libclang-18-dev iverilog
python3 -B -m tools.autopipe check-models
python3 -B -m tools.autopipe build --jobs 4
```

固定池回放的验收环境使用 NumPy 2.4.3。需要复现该数值环境时，可用 Python 3.11 或更新版本创建虚拟环境，激活后运行 `python3 -m pip install numpy==2.4.3`。VUL 会调用当前 PATH 中的 `python3` 执行相同的评分入口。

构建入口从当前 RTLzz 子模块源码生成 `build/autopipe/rtlzz-workload`，并保存编译输入与程序哈希。生成前会核对本地构建收据。修改编译器源码或头文件后，重新运行 `build` 命令即可。使用其他构建位置时，将相同的 `--build-dir` 同时传给 `build` 和 `generate`。

模型与生成入口位于 `master` 主分支。主分支保留既有提交历史，当前文件树已经移除历史实验产物；使用 `--depth 1` 只拉取最新版本，避免下载旧提交中的大文件。需要完整历史时，可在拉取后执行 `git fetch --unshallow`。

此路径不需要 CIRCT、Yosys、OpenROAD、ORFS 或 PDK。它查询已经冻结的离线成本函数；取得新的物理面积和时序报告需要另行运行后端。

## 选择 D 并生成 RTL

完整 VUL 项目可以直接通过 `vulrtlgen` 启用模型选择：

```bash
./build/vulrtlgen -t example/autopipe/mac32/TopModule.vul \
  --auto-pipeline --target-backend asap7 --target-period-ps 1200 \
  --candidate-profile mac32 \
  -o build/mac32-vul-autopipe
```

计算边界和级数由源码的 `PIPELINE` 声明定义，第二个参数给出 L，也可引用 `CONFIG` 常量。工具逐块提取计算函数，搜索分块乘法、分段加法及流水安排，随后将选中核心装回原 VUL 模块，复用两侧寄存器、valid 和复位逻辑。普通逻辑和模块层次继续由原生成流程处理。工艺参数可选 `asap7`、`nangate45`，请求周期单位为 ps；该参数选择当前模型的工艺参数，不启动物理后端。自动模式使用原生 RTLzz，不能同时传入 `--circt` 或 `--arithmetic-request`。没有 `PIPELINE` 的项目会给出明确错误。

VUL 未指定 profile 时使用 `generic`：乘法块宽 `0,4,8,16`、加减法段宽 `0,32,64,128`，其中 0 表示保留原结构。上例显式使用 `mac32`，其加减法段宽列表为 `0`。`--candidate-profile`、`--mul-block-widths`、`--add-limb-widths` 与 Python 入口共用配置；完整列表见[当前实现](mission/implementation.md#候选与寄存器放置)。

`--autopipe-timeout` 限制单块搜索时间（默认 300 秒，可设 1～3600 秒）；首次原生工具编译不计入搜索预算。输出中 `*.pipeline_*.cpp.autopipe/` 保存选择记录、核心 RTL、日志和预测；预测范围为该计算块及边界寄存器，其他 VUL 逻辑不计入其中。`target_unmet` 会保留按规则选中的有价违约候选及剩余违约，不表示物理时序达标。

未传入 `--auto-pipeline` 时，继续使用原有流水化流程。支持无 valid 的块；工具在选中核心中接入持续有效的内部信号，不改变 VUL 接口。随附的 `example/autopipe/mac32/Main.utb` 可用于比较普通流水化和模型选择后的功能与周期。

单个 C++ 计算函数仍可使用独立入口。在仓库根目录执行：

```bash
python3 -B -m tools.autopipe generate \
  --workload mac32 --platform asap7 \
  --period-ps 950 --latency 2 \
  --out build/mac32-asap7-D --check
```

生成 `build/mac32-asap7-D/D.sv` 和 `selection.json`。候选池、D 评分轨迹及选择记录带有模型名称 `numerical_model` 和清单指纹 `model_manifest_sha256`。VUL 输出目录中的 `result.json` 同时保存这两个字段。RTL 顶层模块名为 `Workload`。输出还保存实际候选、静态代价、预算反解与评分轨迹。`--check` 将生成的 RTL 与独立整数和周期参考进行 96 周期仿真，覆盖复位、独立输入写使能、valid 保持及气泡。

Nangate45 使用相同接口：

```bash
python3 -B -m tools.autopipe generate \
  --workload mac32 --platform nangate45 \
  --period-ps 1500 --latency 2 \
  --out build/mac32-nangate45-D --check
```

`--latency` 为包含输出 capture 的流水级数 L，输入服务 launch 另增加一周期。`--period-ps` 是完整候选的请求周期；算术节点通过保留的本体预算和等效周期算法查询模型。参数包与结果保留 `diagnostic_only`、`full_D_ready=false` 等原有范围标记。

`selection_status=target_met` 表示预测满足请求；`target_unmet` 表示在本次有限候选中仍有预测违约，选择器按冻结规则取违约较小的完整候选。它们均为模型预测，物理 setup/hold 是否满足需要实测。

输出目录必须尚不存在，以免覆盖已有结果。默认软件预算为 300 秒，可用 `--timeout-s` 设置不超过 3600 秒的上限。超时或编译失败会保留 `failure.json` 和已有日志，不把部分搜索冒充完成选择。`--candidate-limit` 默认 256，上限 4096。

## 输入和候选范围

随仓库提供九个算例：`mac32`、`add512`、`mul128`、`dot16`、`horner64`、`barrett64`、`karatsuba256`、`montgomery256`、`ntt8x64`。每个目录的 `TopModule.vul` 可供 `vulrtlgen -t` 使用，`header.uh` 给出流水级数。`push` 服务成组更新数据端口和输入 valid，由 `valid` 查询标记输出有效周期。NTT 的 `data0` 到 `data7` 按自然顺序分别返回八个结果。

用 `--candidate-profile` 指定同名配置，可以复用 Python `--workload` 的候选粒度。以下命令使用 Mul128 的 ASAP7 对照设置。

```bash
./build/vulrtlgen -t example/autopipe/mul128/TopModule.vul \
  --auto-pipeline --target-backend asap7 --target-period-ps 2000 \
  --candidate-profile mul128 --autopipe-timeout 900 \
  -o build/mul128-vul-autopipe
```

Montgomery256 的快速验证可以用同样的命令格式，选择 `montgomery256`、`--target-period-ps 3000`，并传入 `--mul-block-widths 0 --add-limb-widths 0`。这组配置保留原算术结构，D 仍搜索寄存器位置。完整同名配置包含分块与分段候选，完备计价耗时更长。

独立 Python 入口通过各算例目录下的 `source.cpp` 和 `request.json` 读取计算图。复杂算例的模型覆盖和搜索用时随工艺、级数和请求周期变化。Nangate45 的本体预算合同覆盖 Add、Mul 和 G。完整候选的结构及其各个端点都需要能在该工艺的合同下完成计价。[工艺与资格](mission/models.md#采样窗口与等效周期)

Python 的每个已登记源默认使用 `vullib/models/autopipe/workloads.json` 中的对应结构语法；自定义源默认使用通用配置。两入口都可以用 `--candidate-profile` 选择语法，或显式指定有限的乘法分块和加减法段宽：

```bash
python3 -B -m tools.autopipe generate \
  --workload mul128 --period-ps 1450 --latency 2 \
  --mul-block-widths 0,32,64 --add-limb-widths 0 \
  --out build/mul128-finite-D --timeout-s 600 --check
```

每个列表要求数值不重复，最多组成 16 种结构组合。候选由原生编译器以及静态平衡、依赖深度和模型压力调度产生；D 使用当前模型的预算、反解和完整代价选择。该入口对当前输入重新运行明示的有限搜索，不读取论文中保存的获胜结果，也不承诺在不同候选池或编译输入下逐字节复现所有历史选中 RTL。对照 VUL 与 Python 时，将 VUL 输出目录 `*.pipeline_*.cpp.autopipe/source-request.json` 原样传给 Python 的 `--source-request`，使用相同的工艺、L、周期、候选 profile 和显式宽度。这样复位、接口与计算源也能对齐。请求引用同目录生成的 `source.cpp`，进行对照时需保留该文件。

`--method B` 使用不拆分的结构并按简单代价选择放置；`--method C` 在结构语法中按简单代价选择；`--method A --latency 1` 生成未拆分参考。结果中的带实际单位的预测仍来自后端代价模型，C 的抽象分数单独保存在候选记录中。

自定义输入用 `--source-request path/to/request.json` 替代 `--workload`。请求使用示例中的 `source` 元数据结构，包含 C++ 文件路径、文件 SHA-256、顶层函数、valid 端口及 reset 值。相对源码路径相对于请求文件解析；源码采用 `vullib/fixint.hpp` 中的无符号有限位宽类型。修改源码后需同步更新 `generated_source_sha256`。自定义请求可以生成 RTL；`--check` 需要随附的独立数学参考，因此仅用于已登记示例。

默认配置和显式宽度列表使用同一条规则。例如，对两个 8 位输入的乘法器请求分块宽度 `0,4,8,16` 时，工具会评价前三种宽度，并在 `candidate-pool.json` 的 `ineligible_structures` 中登记含 16 位分块的组合和原因。如果请求的全部结构均不适用，生成失败，报告中保留各组合的原因。

## 软件验证

```bash
python3 -B -m unittest discover -s tools/autopipe/tests -v
```

回归使用 13 份已冻结的编译图、寄存器状态和所有者记录，覆盖 ASAP7 八种 workload、Nangate45 三种 workload 及 C 所选候选。正式运行时逐项对照发布候选的独立预期值。测试检查完整周期、分级结果和总面积，也检查 G 的成员归属、负载映射和资源身份。计价期间禁止读取外部文件和启动子进程。

模型参数的数值一致性由已保存的预测回归检查。当前实现、拟合方法和注意事项集中在[维护文档](mission/README.md)；旧过程原文已移出发布文件树，不构成执行排程。
