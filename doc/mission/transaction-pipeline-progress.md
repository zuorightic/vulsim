# 事务流水线基线、实施进展与验收

本文记录项目从周期基线到固定时序事务流水线的实现、逐拍回归、后端实验和单线程性能结果，覆盖实施计划第 3.1～3.6 节已验收的内容。[第二章任务](lxy.md#基于-c20-coroutine-的跨周期硬件行为建模与仿真方案) · [实施计划](transaction-pipeline-plan.md#3-实施顺序与交付)

## 周期口径与基线

第 3.1 节采样使用 VULSim `8cf5845` 和 RTLzz `e461d2c`。两个工作区在采样前均干净，RC5 模型清单 SHA-256 为 `14a3e5f0c1a9073736078cec3129a40e04dbe55f87f74afaca4b105039105e92`。[基线实施计划](transaction-pipeline-plan.md#31-冻结用例与周期口径)

### `setnext`、Execute 和 Commit

将测试中 `push` 之后第一次 `sim_nextcycle()` 结束的边沿记作 `N`。在 `push` 写入 `IREG` 与 `IVALID` 的下一值之后、推进时钟之前，`QUERY` 仍读到上一次 Commit 的状态。输入在 `N` 提交。第 1 级位于 `N` 与 `N+1` 之间，级内结果在 `N+1` 捕获。`L=3` 的 `OREG` 和 `OVALID` 在 `N+3` 同时生效。用边沿编号也能对齐 C++ 与 Verilator 测试台各自的复位操作。[逐拍断言](../../regression/transaction_pipeline_reference/Main.utb)

对照中的普通 `PIPELINE` 计算 `3 × input + 11`。C++ 生成代码在输入提交后的首次 Execute 计算完整结果，并在 Commit 将结果推进缓冲区。原生 RTL 的第 1 级计算 `3 × input`，第 2 级加 `11`，第 3 级由外层 `OREG` 捕获。验证时将 `IREG` 复位到 `5`，测得普通 `OREG` 复位值 `26` 和 `OVALID=0`。[普通流水线与接收端](../../regression/transaction_pipeline_reference/Top.vul)

手写对照用普通 `REQUEST`／`SERVICE` 和显式级寄存器。级 1 的 `req1(input, a)` 当拍写出 `a = 3 × input + 1`，请求方当拍计算并保存 `b = a + 10`。级 3 的 `req2(b)` 把 `b` 交给接收端，两处服务的计数和载荷在各自调用拍的 Commit 可见。手写对照的复位数据取 `0`，这是本夹具的复位设置。[显式级寄存器](../../regression/transaction_pipeline_reference/Manual.vul)

### 固定级用例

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

### 联合搜索用例与反例

联合搜索沿用上表的输入与事务发起拍。`req1` 写出 `a` 后，用两个 16 位操作数 `a` 和 `input+1` 做无符号乘法，在 32 位结果上加 `10` 得到 `b`，仍把 `b` 同时交给 `req2` 和 `OREG`。A、B、C、D、F 的参数和有效输出依次为 `418`、`1551`、`3410`、`5995`、`13343`，E 的 `req2` 仍因复位取消。保留整乘与分块候选，Nangate45 目标周期为 `1000 ps`。固定 `req1=0.2`，分别用 `req2=0.2` 和 `req2=0.4`，对应内部预算 `(800, 1000, 800) ps` 与 `(800, 1000, 600) ps`。另将两个不同端口的调用都固定在级 2，预留 `0.2` 与 `0.3`。顺序执行时该级预算为 `500 ps`，放进 `if/else` 互斥分支时为 `700 ps`。这些预算是搜索输入，候选放置与排序由后续实现实测。

| 反例 | 输入约束 | 预期诊断 |
| --- | --- | --- |
| 反向数据依赖 | `req1` 在级 3 生产 `a`，级 1 的 `req2` 消费 `a+10` | 报告生产和消费调用点、固定级及跨级依赖 |
| 同一实例同拍多驱动 | 两处无条件调用共用同一标量请求端口，均固定在级 1 | 报告实际端口与两个调用点 |
| 重叠实例同拍多驱动 | 同一标量端口在级 1 和级 3 各有一处无条件调用，以 A、B、C 连续输入触发冲突 | 边沿 3 上的 C 和 A 会共同驱动该端口，报告两个固定级及实际连接 |
| 预留超出周期 | 同级顺序调用不同端口，预留 `0.6` 与 `0.5` | AutoPipe 报告级号、调用点和 `100 ps` 差额 |
| 预留耗尽必需逻辑窗口 | 同级顺序调用不同端口，预留 `0.6` 与 `0.4`，第二处使用第一处 `RESP` 加 `10` 的结果 | AutoPipe 报告 `0 ps` 内部预算和该级必须执行的计算 |

### 基线实测结果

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

## 第 3.2～3.5 节固定时序实现与验收

### 固定级实现与模型验证

生成器共用 `AT_STAGE(级号, 预留比例, 请求调用)` 解析结果。实验中，事务 `OREG` 和内部状态从零复位。AutoPipe 用预留覆盖核心端口之外的事务路径，包括服务对 `valid`／`ARG` 的接收和必要的 `RESP` 返回。核心内的条件、算术、跨级寄存器及相关边界继续计价。事务端口进入级内时序端点，其负载沿用现有的端点模型。外部服务的寄存器与面积归服务本身。[事务流水线源码](../../regression/transaction_pipeline_reference/Coroutine.vul) · [回归](../../regression/generator_transaction_pipeline.py)

首个联合搜索试验中，`req2` 的预留从 `200 ps` 增为 `400 ps`，第 3 级内部预算从 `800 ps` 降至 `600 ps`，既有的局部预算反解查询了不同的算子周期。整乘和 8 位分块候选均参与评分。两档都选中整乘，乘法所在级的预测周期为约 `1280.1 ps`，两档均标记 `target_unmet`。选中 RTL 的调用、载荷、复位及输出轨迹与 C++ 协程一致。对同源请求直接调用 Python 入口，预测、选中放置和原始 RTL 字节一致。

有分支的 Nangate45 用例包含可计价的 `Mux`，当前模型缺少该系列的等效周期反解合同。该算子按全局目标周期查询，预测延迟仍占用本级预算。评分轨迹在 `fixed_period_owners` 中保留对应算子。

对 `req2=0.2` 档的选中 RTL，使用 Yosys 将两个模块映射到 Nangate45 typical Liberty，再用 OpenSTA 在 `1.0 ns` 理想时钟下检查。`req1` 的采样路径上 `ARG` 到 `RESP` 为 `887.7 ps`，已经超出该处的 `200 ps` 预留。包含服务状态捕获的整条路径 slack 为 `−120.0 ps`。`req2` 路径从 `ARG` 到接收寄存器 `D` 为 `39.8 ps`，整条路径 slack 为 `−105.2 ps`。全设计最差 slack 为 `−785.3 ps`，落在第 2 级的乘法。该测量使用映射后网表和单元时延。布局布线与寄生参数验收仍属后续工作。映射脚本、时序脚本和原始报告位于 `build/transaction-pipeline-baseline/mapped-sta/`。

### 事务与后端的交叉验证

固定 `PIPELINE` 源码、请求级、输入轨迹和预留，分别让 `req1` 返回 `3 × x + 1` 与 `x XOR 85`。两个服务分别执行 C++ 协程、原生 RTL、ASAP7 AutoPipe 和 Nangate45 AutoPipe，逐拍对照各自的参考。服务替换后的 `RESP` 和有效输出符合新函数，两个请求保持在第 1、3 级，空拍与复位轨迹一致。固定工艺后，两种服务得到相同的阶段预算、核心预测、算术放置及核心 RTL。RTL 比较忽略生成器记录源码路径的注释。ASAP7 在 `1000 ps` 下选中整乘，核心预测周期为 `993.12 ps`。同目标下 Nangate45 也选中整乘，核心预测周期为 `1280.06 ps`。[交叉回归](../../regression/generator_transaction_pipeline.py)

对两种服务和两种乘法结构，使用 ASAP7 RVT TC、NLDM、固定 `52 µm × 52 µm` 芯片边界、`1000 ps` 时钟运行 ORFS 到全局布线。四组 RTL 的 Verilator 逐拍参考均通过。物理顶层保留事务核心和真实服务，省去用于仿真互校的纯计算流水线。面积包含核心、服务及控制，时序使用全局布线估算寄生参数。

| `req1` 服务 | 乘法结构 | Setup WNS (ps) | Hold WNS (ps) | 标准单元面积 (µm²) |
| --- | --- | ---: | ---: | ---: |
| `3 × x + 1` | 整乘 | +27.25 | +48.72 | 371.22 |
| `3 × x + 1` | 8 位分块 | −0.17 | +48.38 | 428.42 |
| `x XOR 85` | 整乘 | +1.15 | +48.46 | 348.80 |
| `x XOR 85` | 8 位分块 | +4.54 | +48.34 | 401.62 |

另在 STA 探针中用 `keep` 保留端口路径。乘加服务的 `req1` 采样路径从 `ARG` 到 `RESP` 为 `392.2 ps`，超出原来的 `200 ps` 预留。XOR 服务的响应网名被映射合并，采样路径从 `ARG` 到服务响应记录寄存器 `D` 为 `64.3 ps`。两种服务的 `req2` 采样路径从 `ARG` 到接收寄存器 `D` 分别为 `43.1 ps` 和 `44.7 ps`。这几段的时延由对应路径报告中的时刻差取得。

乘加服务按实测将 `req1` 的预留调到 `0.45`，在 `1000 ps` 下给第 1 级留下 `550 ps` 内部预算。AutoPipe 仍选整乘，重跑后的逐拍参考通过，保留端口网名的全局布线探针得到 `+7.29 ps` setup WNS。强制 8 位分块的乘加服务在 `1050 ps` 下复验，`req1` 仍用 `0.45` 预留，RTL 逐拍参考通过，全局布线的 setup WNS 为 `+11.32 ps`，hold WNS 为 `+48.01 ps`。原始 `0.2` 档、调整预留档的 RTL、约束和后端报告均存于 `/home/zyrv/vulsim-artifacts/transaction-pipeline-asap7-20261209/`。

对乘加服务在固定级 1、3、两处预留均为 `0.2` 的同一用例，普通原生 `PIPELINE` 保留整乘，内部计算由 RTLzz 静态放置。Python `--method C` 用静态代价在整乘和 8 位分块中选中后者。用 ASAP7 模型复算这个静态选择，预测周期为 `1243.74 ps`，核心面积为 `273.70 µm²`。D 在同一结构范围内选中整乘，预测值分别为 `993.12 ps` 和 `222.24 µm²`。普通原生 RTL、嵌回 VUL 后的 C 核心和 D 选中的 RTL 均通过相同的逐拍参考。D 所选整乘的全局布线时序见上表。C 的选型结果和逐拍日志位于 `build/transaction-pipeline-stage-gaps/asap7-static-comparison/selection.json` 和 `build/transaction-pipeline-stage-gaps/asap7-static-replay.log`。

### 逐拍回归结果

| 节 | 验证结果 |
| --- | --- |
| 3.2 前端与约束 | 两个生成入口共用调用点和连接检查，覆盖裸调用、嵌套标注、越界、逆序、循环内调用、重复驱动及未连接端口。动态条件内的逆序调用报告生产和消费两处位置。允许同一物理端口在同级互斥分支调用，跨级调用仍按重叠实例检查。 |
| 3.3 逐拍仿真 | 与独立参考核对连续流、空拍、同拍响应、条件请求、复位取消和重启。`VUL_PIPELINE_TASK_TRACE=1` 记录协程生命周期，开启后功能轨迹一致。 |
| 3.4 普通 RTL | 同拍因果和跨级多消费者用例通过 C++、原生 RTL、CIRCT 逐拍对照。多步计算用例的输入同时用于第 1 级请求和后续计算，原生放置报告记录其两级内部寄存器，`req2` 仍在第 3 级。另在乘加用例中只把 `req2` 预留从 `0.2` 改为 `0.4`，两次原生 RTL 去掉源码注释后完全一致，逐拍轨迹也一致。 |
| 3.5 联合搜索 | 验证整乘、8 位乘法分块、8 位加法分段和候选放置。两种预留改变局部报价周期，串行和互斥请求分别按求和及最大值核算。VUL 和独立 Python 的同源 D 选型得到相同预测、放置和 RTL 哈希。ASAP7 与 Nangate45 的服务交换回归均通过。 |

生成入口的回归命令为 `VUL_REGRESSION_CIRCT=1 python3 -Bu regression/generator_transaction_pipeline.py`。纯计算与原有事务入口复跑 `generator_pipeline.py`、`generator_rtl_baseline.py`、`generator_scheduling_connectivity.py` 与 `generator_autopipe.py`。AutoPipe 模型单元回归为 `python3 -B -m unittest discover -s tools/autopipe/tests`。

## 第 3.6 节功能扩展与性能验证

### 请求握手

握手用例以参数奇偶控制 `req1` 的 `ready`。接受时当拍取得 `RESP`，拒绝时保留响应变量原值并在第 3 级触发失败分支的请求。测试连续输入、空拍、复位与重启，C++、原生 RTL、CIRCT 和 ASAP7 AutoPipe 的逐拍轨迹一致。这个用例复现了旧生成路径中的问题：条件结果作为流水数据在空拍保持时可能重复驱动端口。现在端口把本级请求条件、每拍推进的级有效位和复位状态一起检查。

握手用例在 ASAP7 RVT TC 下用 `1000 ps` 目标和两处 `0.2` 预留。AutoPipe 预测核心周期为 `843.59 ps`。包含服务及纯计算对照的完整顶层运行 ORFS 到全局布线，以估算寄生参数得到 setup WNS `+314.62 ps`、hold WNS `+35.23 ps` 及标准单元面积 `396.49 µm²`。配方、RTL、仿真日志和物理报告位于 `build/transaction-pipeline-extensions/asap7-handshake/`。

### 相对延迟与控制流

相对用例依次写 `AFTER_CYCLES(1, 0.2, …)` 与 `AFTER_CYCLES(3, 0.2, …)`，从输入提交边沿得到 `N+1` 和 `N+4` 的请求。保留原绝对级用例的 `N+1`、`N+3` 对照。测试同拍到达的分支汇合、拒绝后以相对延迟 0 立即执行下一请求，以及多种到达拍、级 0 和超过延迟上限的诊断。提前返回用例在第 2 级结束奇数路径，只有偶数路径执行第 1 级相对请求，两种输出都在第 3 级提交。AutoPipe 接收解析后的固定级和用户预留。[端到端回归](../../regression/generator_transaction_pipeline.py)

跨函数用例由两层辅助函数把第 1 级的 `RESP` 算成调用者使用的返回值，随后在第 3 级执行请求。另从第 1 级进入辅助函数，验证内部的绝对级 3 仍在根流水线的第 3 级执行。两次有界迭代分别在第 1、3 级执行时，四条生成路径均与原逐拍参考一致。两次迭代同在第 1 级时，C++、原生 RTL 和 CIRCT 都验证了第二次迭代可使用第一次的 `RESP`。两次迭代复用同一物理端口的反例报告跨实例冲突。两条生成入口还核对了递归、返回值缺失、跨函数固定级逆序及从 `TICK_IMPL` 调用带事务辅助函数的诊断。[用法](../userguide/3-module.md#辅助函数与有界循环)

两层辅助函数用例用两处 `0.2` 预留和 `1000 ps` 目标，在 ASAP7 RVT TC 下通过 Verilator 逐拍参考并运行 ORFS 到全局布线。AutoPipe 预测核心周期为 `662.28 ps`。带服务与纯计算对照的完整顶层，按全局布线估算寄生参数得到 setup WNS `+337.99 ps`、hold WNS `+34.74 ps`，标准单元面积 `331.65 µm²`。复现用源码、配方与报告存于 `build/transaction-pipeline-control/asap7-nested/`。

### 单线程性能

单线程微基准对同一组 100 万条输入运行普通函数、手写流水状态和协程队列。手写状态与协程核对两个请求所在拍和输出的校验和。普通函数核对输出值。Intel Core i7-12700、GCC 13.3、`-O3` 下三次运行得到约 `0.46–0.93`、`1.46–3.25`、`21.84–22.48 ns/笔`。流水协程帧为 `192 B`，峰值同时分配 3 帧，共 `576 B`。单独创建并销毁任务约 `7.7–7.8 ns`，包含一次挂起和恢复的完整周期约 `13.3–13.8 ns`。Clang 18.1.3 测得流水帧为 `128 B`，协程队列约 `21.1 ns/笔`。这些数据覆盖同一运行时队列的微基准，整机吞吐会随服务逻辑与模块规模变化。

同机的生成仿真使用基线模块和相同输入序列，每 8 拍留一个空拍。100 万拍中，两种实现各发出 875000 对请求，末笔请求和输出一致。手写状态机测得 `38.1–42.3 Mcycle/s`，生成协程测得 `22.9–27.7 Mcycle/s`。测试台和日志位于 `build/transaction-pipeline-extensions/perf-fsm-source/`、`perf-coroutine-source/`、`perf-fsm.log` 和 `perf-coroutine.log`。

```bash
g++ -std=c++20 -O3 -Ivullib regression/transaction_pipeline_perf.cpp -o build/transaction_pipeline_perf
env -u VUL_PIPELINE_TASK_TRACE build/transaction_pipeline_perf
```

## 第 3.7 节动态执行与性能验证

### 动态资源、父子协程与硬件状态

`FLOW` 在 C++ 仿真中用已提交的 IVALID、stall 和 cancel 决定是否推进和接收输入。回归用 `II=2`、在途上限 2 和总延迟 5，使用独立的手写逐拍模型预测接收拍、发起拍、状态提交及有效输出。两个生产者同时提出输入时，较高优先级端口取得唯一的入口名额。用例还检查了因 II 被阻塞的输入可撤回、因容量受限的输入可跨暂停保持，以及取消时已执行的服务调用保留已提交的副作用。

相同用例在 `void` 子协程中等待带返回值的子协程，并经父任务的局部引用传递值。取消和复位均覆盖仍有两层协程挂起的时刻。固定时序的嵌套用例另在 C++、原生 RTL、CIRCT 和 AutoPipe 核对调用轨迹。动态约束用于 C++ 仿真，RTL 生成器继续使用固定级推进。

`SAMPLE_AT` 用例每拍修改寄存器，第 1 级读到输入提交时的值，第 3 级读到后续提交的值，输出同时依赖两次采样。C++、原生 RTL、CIRCT 和 ASAP7 AutoPipe 选中 RTL 的 40 拍逐拍结果一致。AutoPipe 报告中的采样端口位于内部级 0 和 2。两个相同的兄弟子树用不同输入数据运行，三次双线程 Execute 的结果与单线程逐拍一致。线程以子树为执行单元，Commit 在每组 Execute 的同步之后顺序进行。[第 3.7 节回归](../../regression/generator_transaction_pipeline_37.py) · [固定时序回归](../../regression/generator_transaction_pipeline.py)

### 唤醒队列与规模实验

每个配置输入 20 万拍，再排空尾部。流水深度取 3、8、32、128，输入有效率取 100%、50%、10%、1%、0%。普通函数核对输出累计值，手写 FSM 核对全部事务和输出的拍号、数据及同拍顺序。GCC 13.3 和 Clang 18.1 分别以 `-O3` 编译。对照组用同一运行时，在本地副本中关闭唤醒桶。下表的吞吐是固定到同一个逻辑 CPU 后三次运行的中位数。

| 深度 | 输入有效率 | 恢复前检查的槽位数，扫描 → 唤醒桶 | GCC 吞吐，扫描 → 唤醒桶（Mcycle/s） | Clang 吞吐，扫描 → 唤醒桶（Mcycle/s） |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 100% | 600,006 → 600,006 | 40.14 → 39.67 | 39.00 → 38.22 |
| 32 | 100% | 6,400,992 → 400,000 | 15.37 → 45.01 | 24.78 → 43.67 |
| 32 | 1% | 6,400,992 → 3,940 | 23.91 → 432.86 | 54.20 → 430.79 |
| 128 | 100% | 25,616,256 → 400,000 | 7.35 → 43.99 | 11.15 → 43.15 |
| 128 | 1% | 25,616,256 → 3,940 | 7.05 → 388.28 | 15.02 → 413.23 |
| 128 | 0% | 25,616,256 → 0 | 11.61 → 440.53 | 20.52 → 514.68 |

128 级用例在 100% 和 1% 的输入有效率下分别分配 200,000 和 1,970 个帧，实际恢复 400,000 和 3,940 次，峰值在途帧为 128 和 6。GCC 的帧为 200 B，Clang 为 136 B，对应的两组峰值帧内存分别为 25,600／1,200 B 和 17,408／816 B。这些字节数只计协程帧。统计的槽位访问只计恢复队列，输出检查仍每推进一拍执行一次。

单帧创建加销毁在代表性测量中约为 7–8 ns，加上一次挂起和后续恢复约为 10–12 ns。两种编译器均保留了帧分配，汇编中可见由协程句柄进入恢复函数的间接调用。请求 wrapper 在恢复函数内直接调用本基准的 `respond`，到达当前级时 awaiter 直接继续执行。深流水线首先消除空槽位扫描，8 级及以下保留原顺序扫描。[规模基准源码](../../regression/transaction_pipeline_perf.cpp) · [唤醒队列](../../vullib/pipeline_task.hpp)

### 帧复用与同拍直接调用

`VUL_PIPELINE_FRAME_POOL` 在编译 C++ 仿真程序时启用帧池。分配仍从系统堆取得存储，释放时把可复用的块交给当前线程的缓存，按对齐后的大小分组。每个线程最多保留 128 个不超过 1024 B 的块。线程退出时释放空闲块。根协程和子协程共用这套分配逻辑。启用帧池后，回归的嵌套任务取消、复位轨迹和双线程输出与普通构建一致。

生成器根据已解析的级约束识别同拍调用。从入口直接到达第 1 级，或各条可达路径都已到达请求所在级时，直接发出普通调用。分支汇合处若有一条路径会提前到达，保留 awaiter。回归检查了同拍握手拒绝后的普通调用、跨级请求的挂起，以及等待后同级采样的直接调用。

实验在同一个逻辑 CPU 上用 GCC 13.3 和 Clang 18.1 各跑 5 次，表中为吞吐中位数，单位为 Mcycle/s。四组沿用同一唤醒调度策略，使用相同输入并逐拍核对手写 FSM 的所有事件。直接调用组把每笔任务在启动拍的第一次请求替换成普通调用。

| 编译器 | 深度 | 输入有效率 | awaiter | 直接调用 | 帧池 + awaiter | 帧池 + 直接调用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GCC | 3 | 100% | 37.23 | 41.38 | 46.87 | 50.57 |
| GCC | 128 | 100% | 39.18 | 43.12 | 51.05 | 56.25 |
| GCC | 128 | 1% | 381.50 | 382.83 | 381.46 | 392.40 |
| Clang | 3 | 100% | 36.07 | 40.72 | 42.69 | 49.77 |
| Clang | 128 | 100% | 39.96 | 44.14 | 51.31 | 58.60 |
| Clang | 128 | 1% | 429.18 | 417.82 | 441.76 | 443.66 |

保留 awaiter 时，128 级满载的堆分配次数从 200,000 降为 128。GCC 的峰值帧块字节数从 25,600 变为 26,624，排空后池中保留 128 个块。1% 输入有效率时，堆分配次数从 1,970 降为 6，并在排空时保留 6 个块。该统计覆盖帧的堆块，另有线程本地的缓存索引。

用帧块覆盖的不同 4 KiB 虚拟地址页数评估局部性。保留 awaiter 时，128 级满载加池后，GCC 从 9 页变为 8 页，Clang 从 8 页变为 7 页。1% 有效输入时分别从 1 页变为 4 页、从 2 页变为 5 页。能否缩小页数取决于输入密度和分配器复用方式。本机限制读取 Cache Miss 硬件计数器。考虑到稀疏用例的结果和缓存保留的内存，帧池作为编译时选项。

采用默认分配时，同拍直接调用使本基准中 GCC 的帧从 200 B 缩到 152 B，Clang 从 136 B 缩到 128 B。后一条跨级请求仍通过协程句柄恢复，并保留跨拍携带的响应值。GCC 与 Clang 的生成代码、四组 CSV 和测试日志位于 `build/transaction-pipeline-chapter2/`。[分配实现](../../vullib/pipeline_task.hpp) · [基准源码](../../regression/transaction_pipeline_perf.cpp)

### 显式 FSM 与 RTL 可行性

以固定三级用例为例，每笔输入在边沿 `N` 提交。状态以各级有效位编码，因此多个实例可同时处于不同级。跨拍所需的 `b = response + 10` 随有效位转移。

| 状态进入条件 | Execute 动作 | 本拍 Commit |
| --- | --- | --- |
| 第 1 级，已提交 `input_valid` | 发起 `req1`，读取当拍响应并计算 `b` | 写入 `stage1` 和 `stage1_valid`，进入第 2 级 |
| 第 2 级，`stage1_valid` | 把 `b` 向下传递 | 写入 `stage2` 和 `stage2_valid`，进入第 3 级 |
| 第 3 级，`stage2_valid` | 用 `b` 发起 `req2` | 在 `N+3` 提交有效输出，实例完成 |

每级把上一状态的有效位推进一拍。空拍使该级的事务条件为假。复位清除在途有效位，取消随后尚未触发的请求。固定级标注确定动作位置，数据依赖确定需要保存在级寄存器中的值。若多个动作处于同一级，可以保留源码中的顺序和条件，作为该级的组合逻辑。

回归先由 `Manual.vul` 的显式状态生成 C++、原生 RTL 和 CIRCT RTL，再对比 `Coroutine.vul` 的生成结果。请求出现在同一拍，响应、服务提交、输出、空拍和复位后的重启均与同一份参考轨迹一致。[显式级状态模型](../../regression/transaction_pipeline_reference/Manual.vul) · [顺序式约束模型](../../regression/transaction_pipeline_reference/Coroutine.vul) · [可重复回归](../../regression/generator_transaction_pipeline.py)

从仓库根目录运行以下命令。回归需要已配置的 CIRCT 和 AutoPipe 环境。最初的唤醒队列实验数据位于 `build/transaction-pipeline-3.7/`，帧池与同拍调用的对照写入 `build/transaction-pipeline-chapter2/`。

```bash
cmake --build build --target vulsimgen vulrtlgen -j8
VUL_REGRESSION_CIRCT=1 python3 -B regression/generator_transaction_pipeline.py
VUL_REGRESSION_CIRCT=1 python3 -B regression/generator_transaction_pipeline_37.py
out=build/transaction-pipeline-chapter2
mkdir -p "$out"
cpu=$(python3 -c 'import os; print(min(os.sched_getaffinity(0)))')
for compiler in g++ clang++; do
    for variant in await direct pool pool-direct; do
        flags=()
        case $variant in pool*) flags+=(-DVUL_PIPELINE_FRAME_POOL);; esac
        case $variant in *direct) flags+=(-DVUL_BENCHMARK_DIRECT_REQUEST);; esac
        binary="$out/$compiler-$variant"
        "$compiler" -std=c++20 -O3 -Ivullib "${flags[@]}" regression/transaction_pipeline_perf.cpp -o "$binary"
    done
    for trial in {1..5}; do
        for variant in await direct pool pool-direct; do
            binary="$out/$compiler-$variant"
            env -u VUL_PIPELINE_TASK_TRACE taskset -c "$cpu" "$binary" > "$binary-$trial.csv"
        done
    done
done
```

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
