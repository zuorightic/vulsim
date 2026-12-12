# 10. VulCPP 算术拆分与自动流水线化

在 VUL 模块中，用 `PIPELINE` 声明计算和流水级数。生成 RTL 时，`vulrtlgen --auto-pipeline` 根据目标工艺和时钟周期，比较乘法分块、加减法分段以及寄存器的放置方案。模块中已有的 `IREG`、`OREG`、valid 和复位逻辑继续定义流水线的输入输出行为。

## 准备工具和模型

在 Linux 上首次拉取仓库时，用 `--recurse-submodules` 一并取得当前版本锁定的 RTLzz 源码。

```bash
git clone --recurse-submodules https://github.com/zuorightic/vulsim.git
cd vulsim
```

下面的命令从仓库根目录执行。已有检出更新版本后，也可用第一条命令同步子模块。

```bash
git submodule update --init --recursive
cmake -S . -B build
cmake --build build --target vulsimgen vulrtlgen -j4
./build/vulrtlgen --help
```

编译需要 CMake 3.20 或更新版本、支持 C++20 的编译器，以及 LLVM/Clang 18 开发包。模型选择使用 `PATH` 中的 Python 3.10 或更新版本及 NumPy。运行下文的 VUL RTL 测试台需要 Verilator 和 make。[项目依赖和安装方法](../../README.md#依赖)

两种工艺的参数随仓库发布在 `vullib/models/autopipe/`。`vulrtlgen --help` 列出 `--auto-pipeline`、目标工艺、周期和候选宽度等选项。首次通过 VUL 启用 AutoPipe 时，工具会在 `build/autopipe/` 中编译候选生成器。其后的调用会检查源码、程序和模型清单的指纹，再复用构建。[模型资源说明](../../vullib/models/autopipe/README.md)

## 从乘加模块生成 RTL

`mac32` 示例计算 `y = a × b + c`。`header.uh` 中的 `CONFIG(MAC_LATENCY, 2)` 指定两级流水，模块把它用作 `PIPELINE` 的第二个参数。[完整模块](../../example/autopipe/mac32/TopModule.vul) · [级数配置](../../example/autopipe/mac32/header.uh)

```cpp
PIPELINE(mac, MAC_LATENCY,
    IREG(a, Int<32>) { a = 3; },
    IREG(b, Int<32>) { b = 5; },
    IREG(c, Int<64>) { c = 7; },
    IVALID(iv), OREG(y, Int<64>), OVALID(ov)
) {
    y = Int<64>(a) * Int<64>(b) + c;
}
```

用 `-t` 从顶层 `.vul` 文件生成 RTL。下例使用 Nangate45 模型，请求的时钟周期为 1,500 ps。需要改变流水级数时，修改 `MAC_LATENCY`。需要在原级数下尝试更紧的时序时，调整 `--target-period-ps`。

```bash
./build/vulrtlgen -t example/autopipe/mac32/TopModule.vul \
  --auto-pipeline --target-backend nangate45 --target-period-ps 1500 \
  --candidate-profile mac32 -o build/mac32-ng45
```

`--auto-pipeline` 对每个 `PIPELINE` 块单独选择实现。`--target-backend` 可取 `asap7` 或 `nangate45`，`--target-period-ps` 的单位是 ps，两项均须指定。此模式使用原生 RTLzz，与 `--circt`、`--arithmetic-request` 分别调用。生成结果中的面积和时序来自随仓库发布的模型。测量整个顶层的面积、setup 和 hold 时，需要另行运行综合及物理后端。

### 选择算术拆分宽度

| 参数 | 用法 |
| --- | --- |
| `--candidate-profile` | 选择一组候选宽度。VUL 默认使用 `generic`，可显式选择 `mac32` 等配置。 |
| `--mul-block-widths` | 逗号分隔的乘法分块位宽，例如 `0,8,16,32`。`0` 表示保留整乘。 |
| `--add-limb-widths` | 逗号分隔的加减法分段位宽，例如 `0,16,24,32`。`0` 表示保留整宽加减。 |
| `--autopipe-timeout` | 每个块的搜索时限，默认 300 秒，可设为 1～3600 秒。首次编译候选生成器的时间单独计算。 |

显式给出的列表覆盖 profile 中对应的列表。`generic` 的乘法候选为 `0,4,8,16`，加减法候选为 `0,32,64,128`。每个列表中的值应互异，两组列表的组合数最多为 16。每种适用的算术结构还可以尝试多个寄存器放置方案。登记了 profile 的算例为 `mac32`、`add512`、`mul128`、`dot16`、`horner64`、`barrett64`、`karatsuba256`、`montgomery256` 和 `ntt8x64`。[默认宽度](../../tools/autopipe/candidate_profiles.json) · [各算例的候选配置](../../vullib/models/autopipe/workloads.json)

## 带事务约束的流水线

`AT_STAGE(stage, reserve, call)` 指定一个 `REQUEST` 的发起级。`AFTER_CYCLES(delta, reserve, call)` 从当前执行路径的上一个时序操作起算，路径中的第一个时序操作从输入提交边沿起算。`reserve` 是服务占用整拍时间的比例。请求在发起拍给出响应，后续语句可以在同拍使用它。含动态暂停、取消或背压的 `FLOW` 在 C++ 仿真器中执行。[模块语法与时序](3-module.md#固定级事务)

六级示例 `transaction64` 在第 1 级调用 `seed` 取得乘数。在第 4 级，根据输入奇偶发出一次 `mix` 请求，随后在同拍用 `mixed` 发出 `fold`。下面的代码摘自 `Mixed.vul`，其中 `MIX_STAGE` 为 4，`acc` 由 64 × 64 位乘积的低半部和 `lhs` 计算得到。[流水线函数](../../example/autopipe/transaction64/Mixed.vul) · [服务实现和连接](../../example/autopipe/transaction64/Top.vul)

```cpp
if ((input_value.lhs & 1u) != 0u) AT_STAGE(MIX_STAGE, 0.12, mix(acc, mixed));
else AT_STAGE(MIX_STAGE, 0.24, mix(acc ^ 0x5555555555555555ull, mixed));
uint64_t folded = 0;
AFTER_CYCLES(0, 0.15, fold(mixed ^ (input_value.rhs >> 3), folded));
```

`mix` 的两个分支互斥，取较大预留。`fold` 在两条路径上都执行，将它的预留相加。目标周期为 1,200 ps 时，可从生成报告中核对以下预算。

| VUL 级号 | 请求 | 事务预留（ps） | 留给级内逻辑的预算（ps） |
| --- | --- | ---: | ---: |
| 1 | `seed` | 1,200 × 20% = 240 | 960 |
| 4 | `mix`、`fold` | 1,200 × (max(12%, 24%) + 15%) = 468 | 732 |
| 2、3、5、6 | 无 | 0 | 1,200 |

同一级中，AutoPipe 将每个请求的 `valid` 和所有 `ARG` 保守地连到该请求的每个 `RESP` 和握手信号 `ready`。如果请求参数由乘法生成，响应又参与下一次乘法，两次乘法就共用该级剩余的时间预算。分配算子预算和预测组合延迟时都使用这条依赖，服务时间只按声明的预留扣一次。跨过寄存器后，下一段逻辑在新一级计时。

计算预留时，即使 `valid` 的布尔条件超过枚举上限，源码中每组 `if/else` 仍按两臂的较大值计费。对其余无法证明互斥的请求，AutoPipe 会保守地将预留相加。

用 `-m` 从 `Main.utb` 生成测试台。下列两次仿真共用输入序列和独立的期望值，分别验证 C++ 协程与自动拆分后的 RTL。测试台逐拍核对请求参数、响应、输出值及有效位，96 拍和两次复位检查通过后打印 `WIDE64 PASS`。[完整测试台](../../example/autopipe/transaction64/Main.utb)

```bash
./build/vulsimgen -m example/autopipe/transaction64/Main.utb -o build/transaction64-sim
./build/transaction64-sim/run.sh

./build/vulrtlgen -m example/autopipe/transaction64/Main.utb \
  --auto-pipeline --target-backend asap7 --target-period-ps 1200 \
  --mul-block-widths 0,8,16,32 --add-limb-widths 0,16,24,32 \
  -o build/transaction64-rtl
./build/transaction64-rtl/run.sh
```

## 查看 RTL 和预测报告

上例的 RTL 顶层是 `build/transaction64-rtl/sim/top.sv`。每个流水块的 `*.autopipe/` 子目录包含所选 RTL、候选与预测。查看六级示例报告的命令如下。

```bash
cat build/transaction64-rtl/sim/top/pipe.logic.cpp.pipeline_staged.cpp.autopipe/result.json
```

| 文件或字段 | 如何解读 |
| --- | --- |
| `result.json` 的 `selection_status` | `target_met` 表示所选候选的预测周期满足请求。`target_unmet` 表示搜索已选出候选，但仍有预测违约。 |
| `prediction.critical_required_ps`、`prediction.total_area_um2` | 该流水块及边界寄存器的预测周期（ps）和面积（µm²）。服务的时间占用按 VUL 中声明的比例计入。 |
| `transactions[].stage`、`prediction.stages[].stage` | 前者使用从 1 开始的 VUL 级号，后者从 0 开始。逐级结果包含 `transaction_reserve_ps`、`internal_budget_ps` 和 `required_ps`。 |
| `numerical_model`、`model_manifest_sha256` | 生成时使用的模型名称和发布资源清单指纹。 |
| `selected-core.sv`、`search/selection.json` | 已接入 VUL 模块的核心 RTL，以及所选候选的放置、RTL 指纹和实际评分数量。 |
| `search/candidate-pool.json`、`search.log` | 候选结构、无法用于当前算术位宽的组合及原因，以及编译和搜索日志。 |

## 软件验证

运行“带事务约束的流水线”一节中的两个 `run.sh`。两次仿真都应输出 `WIDE64 PASS`。若测试台报 `Mismatch`，可按报错的拍号对照两次输出中的 `TRACE` 行，检查该拍的请求参数、响应和有效输出。[测试台](../../example/autopipe/transaction64/Main.utb)
