# 事务流水线周期与回归基线

VULSim `8cf5845`，RTLzz `e461d2c`。两个工作区在采样前均干净，RC5 模型清单 SHA-256 为 `14a3e5f0c1a9073736078cec3129a40e04dbe55f87f74afaca4b105039105e92`。本记录对应任务第二章和计划第 3.1 节。[任务](lxy.md#基于-c20-coroutine-的跨周期硬件行为建模与仿真方案) · [实施计划](transaction-pipeline-plan.md#31-冻结用例与周期口径)

## `setnext`、Execute 和 Commit

将测试中 `push` 之后第一次 `sim_nextcycle()` 结束的边沿记作 `N`。在 `push` 写入 `IREG` 与 `IVALID` 的下一值之后、推进时钟之前，`QUERY` 仍读到上一次 Commit 的状态。输入在 `N` 提交。第 1 级位于 `N` 与 `N+1` 之间，级内结果在 `N+1` 捕获。`L=3` 的 `OREG` 和 `OVALID` 在 `N+3` 同时生效。用边沿编号也能对齐 C++ 与 Verilator 测试台各自的复位操作。[逐拍断言](../../regression/transaction_pipeline_reference/Main.utb)

对照中的普通 `PIPELINE` 计算 `3 × input + 11`。C++ 生成代码在输入提交后的首次 Execute 计算完整结果，并在 Commit 将结果推进缓冲区。原生 RTL 的第 1 级计算 `3 × input`，第 2 级加 `11`，第 3 级由外层 `OREG` 捕获。验证时将 `IREG` 复位到 `5`，测得普通 `OREG` 复位值 `26` 和 `OVALID=0`。[普通流水线与接收端](../../regression/transaction_pipeline_reference/Top.vul)

手写对照用普通 `REQUEST`／`SERVICE` 和显式级寄存器。级 1 的 `req1(input, a)` 当拍写出 `a = 3 × input + 1`，请求方当拍计算并保存 `b = a + 10`。级 3 的 `req2(b)` 把 `b` 交给接收端，两处服务的计数和载荷在各自调用拍的 Commit 可见。手写对照的复位数据取 `0`，这是本夹具的复位设置。[显式级寄存器](../../regression/transaction_pipeline_reference/Manual.vul)

## 固定级用例

`L=3`，`II=1`。`req1` 固定在级 1，`req2` 固定在级 3。`OVALID` 在有 `req2` 的边沿为 `1`，此时输出等于 `req2` 的参数。空拍使 `OVALID=0`，已提交数据保持；CSV 仍记录原始数据。两处请求预留都取 `0.2`。以 `T_clk=1000 ps` 计算，每处预留 `200 ps`，级 1 至级 3 的内部预算依次为 `800 ps`、`1000 ps`、`800 ps`。

| Commit 边沿 | 提交输入 | `req1` 参数 → `RESP` | `req2` 参数及有效输出 |
| --- | --- | --- | --- |
| 0 | A = 11 | — | — |
| 1 | B = 22 | A: 11 → 34 | — |
| 2 | C = 33 | B: 22 → 67 | — |
| 3 | 无效输入 65535 | C: 33 → 100 | A: 44 |
| 4 | D = 44 | — | B: 77 |
| 5 | 无效输入 | D: 44 → 133 | C: 110 |
| 6 | 无效输入 | — | — |
| 7 | 无效输入 | — | D: 143 |
| 8 | E = 55 | — | — |
| 9 | 无效输入 | E: 55 → 166 | — |
| 10 | 复位后提交 F = 66 | — | — |
| 11 | 无效输入 | F: 66 → 199 | — |
| 12 | 无效输入 | — | — |
| 13 | 无效输入 | — | F: 209 |

边沿 9 后立即复位，检查接收端的提交记录与有效位清零。边沿 11 原本到期的 E 的 `req2` 被取消。复位后的 F 从边沿 10 独立计时。测试台输出 `TRACE` CSV，保留提交输入、两处调用的有效标记和数据、服务计数、`OVALID` 及两个输出端的数据。调用标记由提交后的服务计数变化导出，预期值从输入历史按固定偏移计算。[输入序列与比较](../../regression/transaction_pipeline_reference/Main.utb)

## 联合搜索用例与反例

联合搜索沿用上表的输入与事务发起拍。`req1` 写出 `a` 后，用两个 16 位操作数 `a` 和 `input+1` 做无符号乘法，在 32 位结果上加 `10` 得到 `b`，仍把 `b` 同时交给 `req2` 和 `OREG`。A、B、C、D、F 的参数和有效输出依次为 `418`、`1551`、`3410`、`5995`、`13343`，E 的 `req2` 仍因复位取消。保留整乘与分块候选，Nangate45 目标周期为 `1000 ps`。固定 `req1=0.2`，分别用 `req2=0.2` 和 `req2=0.4`，对应内部预算 `(800, 1000, 800) ps` 与 `(800, 1000, 600) ps`。另将两个不同端口的调用都固定在级 2，预留 `0.2` 与 `0.3`。顺序执行时该级预算为 `500 ps`，放进 `if/else` 互斥分支时为 `700 ps`。这些预算是搜索输入，候选放置与排序由后续实现实测。

| 反例 | 输入约束 | 预期诊断 |
| --- | --- | --- |
| 反向数据依赖 | `req1` 在级 3 生产 `a`，级 1 的 `req2` 消费 `a+10` | 报告生产和消费调用点、固定级及跨级依赖 |
| 同一实例同拍多驱动 | 两处无条件调用共用同一标量请求端口，均固定在级 1 | 报告实际端口与两个调用点 |
| 重叠实例同拍多驱动 | 同一标量端口在级 1 和级 3 各有一处无条件调用，以 A、B、C 连续输入触发冲突 | 边沿 3 上的 C 和 A 会共同驱动该端口，报告两个固定级及实际连接 |
| 预留超出周期 | 同级顺序调用不同端口，预留 `0.6` 与 `0.5` | AutoPipe 报告级号、调用点和 `100 ps` 差额 |
| 预留耗尽必需逻辑窗口 | 同级顺序调用不同端口，预留 `0.6` 与 `0.4`，第二处使用第一处 `RESP` 加 `10` 的结果 | AutoPipe 报告 `0 ps` 内部预算和该级必须执行的计算 |

## 实测结果

| 用例 | 结果 |
| --- | --- |
| `transaction_pipeline_reference` | C++、原生 RTL 和 CIRCT RTL 三份 CSV 逐行一致。各自检查 14 个 Commit 边沿、各拍提交前的状态及两次复位 |
| `generator_pipeline.py` | `L=1,2,3,4,8` 的 C++、原生 RTL、CIRCT RTL 均通过，覆盖声明诊断、访问隔离、输出定义检查和原生 C++ 用例 |
| `generator_scheduling_connectivity.py` | 9 项普通事务调度和连接回归通过 |
| `generator_rtl_baseline.py` | 宽接口和 `AddCarry` 的原生 C++、原生 RTL 与 CIRCT RTL 各通过 2530 个检查 |
| `generator_autopipe.py` | 通过普通 PIPELINE、ASAP7 `950 ps`、Nangate45 `1500 ps`、多核心和 release RTL 检查 |
| `lxy.md` 第 4 节原型 | GCC 11 与 Clang 18 的 C++20 运行结果一致，周期 101 执行 `req1`，周期 103 执行 `req2(52)` |

干净构建使用 GCC 11 和 LLVM/Clang `18.1.3`。RTL 仿真使用 Verilator `5.020`，CIRCT 路径使用 `firtool-1.162.0` 并实际执行 CIRCT lowering。普通 `REGISTER` 基线使用 `input_value` 和 `output_value` 作寄存器名，避免现有生成器将 `input`、`output` 原样输出成 SystemVerilog 保留字。

原生 RTL 的边沿探针在边沿 0 后读到输入寄存器 `11`、组合乘法结果 `33` 和旧的级 1 数据 `15`。此时 `req1.valid=1`、`ARG=11`、`RESP=34`，接收计数仍为 `0`。边沿 1 捕获 `33` 并把 `req1` 计数加一。边沿 2 捕获 `44`，`req2.valid` 已有效，但 `OREG` 的有效位仍为 `0`。边沿 3 提交 `req2` 并把 `44` 作为有效输出。

第 3.4 节的 RTLzz 探针把请求 `valid`、`ARG` 和 `RESP` 分别导出为组合输出和输入。未修改的放置器在两个内部寄存级下，把 `req1_valid`、`req1_arg`、`req2_valid`、`req2_arg` 及正常输出全部固定在后端级 `2`，把 `response` 固定在级 `0`。要表示第 1 级发起 `req1` 并读取其当拍响应，需要让事务端口显式约束其计算级，由普通放置与候选放置共同检查。

## 固定级实现与模型验证

生成器共用 `AT_STAGE(级号, 预留比例, 请求调用)` 解析结果。实验中，事务 `OREG` 和内部状态从零复位。AutoPipe 用预留覆盖核心端口之外的事务路径，包括服务对 `valid`／`ARG` 的接收和必要的 `RESP` 返回。核心内的条件、算术、跨级寄存器及相关边界继续计价。事务端口进入级内时序端点，其负载沿用现有的端点模型。外部服务的寄存器与面积归服务本身。[事务流水线源码](../../regression/transaction_pipeline_reference/Coroutine.vul) · [回归](../../regression/generator_transaction_pipeline.py)

首个联合搜索试验中，`req2` 的预留从 `200 ps` 增为 `400 ps`，第 3 级内部预算从 `800 ps` 降至 `600 ps`，既有的局部预算反解查询了不同的算子周期。整乘和 8 位分块候选均参与评分。两档都选中整乘，乘法所在级的预测周期为约 `1280.1 ps`，两档均标记 `target_unmet`。选中 RTL 的调用、载荷、复位及输出轨迹与 C++ 协程一致。对同源请求直接调用 Python 入口，预测、选中放置和原始 RTL 字节一致。

有分支的 Nangate45 用例包含可计价的 `Mux`，当前模型缺少该系列的等效周期反解合同。该算子按全局目标周期查询，预测延迟仍占用本级预算。评分轨迹在 `fixed_period_owners` 中保留对应算子。

对 `req2=0.2` 档的选中 RTL，使用 Yosys 将两个模块映射到 Nangate45 typical Liberty，再用 OpenSTA 在 `1.0 ns` 理想时钟下检查。`req1` 的采样路径上 `ARG` 到 `RESP` 为 `887.7 ps`，已经超出该处的 `200 ps` 预留。包含服务状态捕获的整条路径 slack 为 `−120.0 ps`。`req2` 路径从 `ARG` 到接收寄存器 `D` 为 `39.8 ps`，整条路径 slack 为 `−105.2 ps`。全设计最差 slack 为 `−785.3 ps`，落在第 2 级的乘法。该测量使用映射后网表和单元时延。布局布线与寄生参数验收仍属后续工作。映射脚本、时序脚本和原始报告位于 `build/transaction-pipeline-baseline/mapped-sta/`。

## 复现最小对照

从仓库根目录运行。生成与仿真日志及逐拍 CSV 写入 `build/transaction-pipeline-baseline/`。

```bash
set -e
base=build/transaction-pipeline-baseline
cmake -S . -B "$base/rebuilt" -DCMAKE_CXX_COMPILER=/usr/bin/g++-11
cmake --build "$base/rebuilt" --target vulsimgen vulrtlgen -j8
case_main=regression/transaction_pipeline_reference/Main.utb
"$base/rebuilt/vulsimgen" -m "$case_main" -f -o "$base/reference-sim"
"$base/rebuilt/vulrtlgen" -m "$case_main" -f -o "$base/reference-native"
"$base/rebuilt/vulrtlgen" -m "$case_main" -f -o "$base/reference-circt" --circt
for backend in sim native circt; do
    "$base/reference-$backend/run.sh" > "$base/reference-$backend-run.log" 2>&1
    sed -n 's/^TRACE //p' "$base/reference-$backend-run.log" > "$base/reference-$backend.csv"
done
diff -u "$base/reference-sim.csv" "$base/reference-native.csv"
diff -u "$base/reference-sim.csv" "$base/reference-circt.csv"
```
