# 3. VulCPP 模块定义

在 VulCPP 中，模块是构建硬件设计的基本单元。每个模块通常由一个同名 C++ 头文件定义，文件中包含模块参数、接口、状态组件、子实例、连接关系和行为代码。


模块实现文件可声明一次 `PROJECT("..")` 或 `PROJECT(path="..")`，指定相对于本文件目录的项目根目录。它是文件级声明，可放在 `INTERFACE` 前，不能放入 `INTERFACE` / `VERSION` 块。只有作为 Top 的模块中的声明参与本次工程目录选择，子模块中的声明不改变工程目录。

## 3.1 通用参数约定

每个宏都有固定参数顺序，也支持显式 `key=value`，完整列表见 [声明 API 参数表](0-declarations.md)。位置参数必须在命名参数之前；命名参数可以按任意顺序填写。省略可选参数使用默认值，跳过中间参数时应显式命名后续参数。

```cpp
REGISTER(counter, uint32_t, 2);
REGISTER(counter, uint32_t, ports=2);
REGISTER(name=counter, ports=2, type=uint32_t);
```

重复属性、未知键、空参数、不合法的位置／命名混合均报错。

## 3.2 模块实现版本选择

模块可以使用 `INTERFACE` / `USE_VERSION` / `VERSION` 将对外接口和具体实现分开。模块文件中没有 `INTERFACE()` 时，解析器按单版本流程处理整个模块文件；一旦定义了 `INTERFACE()`，模块接口必须全部放在 `INTERFACE()` 中。

版本化模块的顶层宏顺序必须是：

```cpp
INTERFACE() {
    PARAMETER(...);
    REQUEST(...);
    SERVICE(...);
}

USE_VERSION(version_name);

VERSION(version_name) {
    ...
}

VERSION(other_version) {
    ...
}
```

除文件级 `PROJECT` 外，`INTERFACE()` 必须是模块中的第一个顶层宏，并且必须位于所有实现代码之前。`USE_VERSION(name);` 用于选择当前实际使用的实现版本；如果使用 `USE_VERSION`，它必须紧跟在 `INTERFACE()` 之后，后面必须定义至少一个 `VERSION(name) { ... }`，并且被 `USE_VERSION` 选中的版本必须存在。

`INTERFACE()` 中只允许出现 `PARAMETER`、`REQUEST` 和不带代码块的 `SERVICE`、`QUERY` 声明：

```cpp
INTERFACE() {
    PARAMETER(WIDTH, 32);
    REQUEST(out, ARG(uint32_t) data);
    SERVICE(in, handshake=1, ARG(uint32_t) data);
    QUERY(status, uint32_t);
}
```

`INTERFACE` 中的 `SERVICE` 和 `QUERY` 仅为前置声明（参考后续 SERVICE 定义），不提供实现代码块。

如果定义了 `INTERFACE()` 但没有定义 `USE_VERSION(...)`，这是合法的；此时不能再定义任何 `VERSION(...)`，`INTERFACE()` 后面的顶层宏整体构成默认实现版本。

实现版本中可以包含具体实现，例如 `CONFIG`、`STRUCT`、`REGISTER`、`WIRE`、`BRAM`、`QUEUE`、`CHILD_INSTANCE`、`CONNECT_*`、`SERVICE(...) { ... }` 和 `TICK_IMPL() { ... }`。无论是默认实现还是 `VERSION(name)`，都不能重新声明 `PARAMETER` 或 `REQUEST`；`SERVICE` 和 `QUERY` 必须提供代码块，并且必须对应 `INTERFACE` 中已经声明过的同名接口。所选实现必须实现全部 QUERY 声明，且返回类型必须匹配。

解析时，工具会把 `INTERFACE()` 的内容和所选实现内容按顺序拼接后送入普通模块解析流程。因此接口中的 `SERVICE` 声明和实现中的 `SERVICE` 实现仍遵循普通前置声明规则：`ARG/RESP` 的数量、类型和名字、`dims`、`handshake` 必须一致；如果声明中显式写了 `priority=`，实现也必须写同样的 priority 值。嵌套域中的错误位置和 RTL debug 信息仍保留用户源文件中的原始行号。

默认实现示例：

```cpp
INTERFACE() {
    PARAMETER(WIDTH, 32);
    REQUEST(done);
    SERVICE(start, handshake=1);
}

REGISTER(count, uint32_t) {
    count = 0;
}

SERVICE(start, handshake=1, ready=true) {
    count.setnext(count + 1);
    done();
}
```

显式版本选择示例：

```cpp
INTERFACE() {
    PARAMETER(WIDTH, 32);
    REQUEST(done);
    SERVICE(start, handshake=1);
}

USE_VERSION(selected);

VERSION(simple) {
    SERVICE(start, handshake=1, ready=true) {
        done();
    }
}

VERSION(selected) {
    REGISTER(count, uint32_t) {
        count = 0;
    }

    SERVICE(start, handshake=1, ready=((count & 1) == 0)) {
        done();
    }

    TICK_IMPL() {
        count.setnext(count + 1);
    }
}
```

## 3.3 Header / 类型定义

以下宏既可以出现在项目 `header.uh` / `header/` 中，也可以出现在模块文件中。不同之处是：项目 header 中定义的是全局可见名字，模块文件中定义的是模块局部名字。

### CONFIG(name, value)

定义一个常量：

```cpp
CONFIG(WIDTH, 32);
CONFIG(LEN, WIDTH / 8);
```

`value` 是常量表达式，类型按 `int64_t` 处理。全局 header 中的 `CONFIG` 会对所有模块可见；模块内 `CONFIG` 只在当前模块内可见。

### PARAMETER(name, value)

定义一个可由子实例化处覆盖的模块参数：

```cpp
PARAMETER(WIDTH, 32);
```

实例化模块时可以通过 `CHILD_INSTANCE(..., PARAM(WIDTH)=64)` 覆盖默认值。`PARAMETER` 的值同样按常量表达式处理。

### ALIAS(name, type, dims=[...])

定义类型别名。无 `dims` 时是普通别名，有 `dims` 时是数组别名：

```cpp
ALIAS(Word, uint32_t);
ALIAS(U32x4, uint32_t, dims=[4]);
ALIAS(Matrix, uint8_t, dims=[2, 3]);
```

语法意义上等价于：

```cpp
using Word = uint32_t;
using U32x4 = std::array<uint32_t, 4>;
using Matrix = std::array<std::array<uint8_t, 3>, 2>;
```

### ENUM(name) { ... }

定义枚举类型：

```cpp
ENUM(Op) {
    Add = 0,
    Sub = 1,
};
```
### STRUCT(name) { ... }

定义结构体类型：

```cpp
STRUCT(Packet) {
    uint32_t data;
    bool valid;
};
```

结构体字段可以使用标准整数类型、`bool`、`Int<N>`、`ALIAS`、`ENUM`、或其他 `STRUCT` 类型。


### HELPER() { ... }

定义模块内部使用的辅助函数或纯编译期代码：

```cpp
HELPER() {
inline constexpr uint32_t inc(uint32_t x) {
    return x + 1;
}
}
```

在可综合语法子集下，`HELPER` 中禁止定义运行期变量。需要跨周期保存的状态必须使用 `REGISTER`，需要周期内临时状态必须使用 `WIRE`。

## 3.4 状态组件

### REGISTER(name, type, ports=1, dims=[...]) [{可选复位块}];

定义寄存器或寄存器数组。省略复位块时，声明以分号结束：

```cpp
REGISTER(counter, uint32_t); // 默认复位为 0

REGISTER(scoreboard, bool, dims=[32], ports=2) {
    for (uint32_t i = 0; i < 32; ++i) {
        scoreboard[i] = true; // 复位时所有元素为 true
    }
}
```

参数说明：

- `name`：寄存器名称。
- `type`：寄存器元素类型。
- `ports`：写端口数量，默认 `1`。多端口寄存器通过 `setnext<P>(...)` 指定写端口优先级。
- `dims`：数组维度。省略时是标量寄存器；`dims=[N]` 是一维寄存器数组。
- `{ ... }`：可选复位赋值代码块；省略块的 `REGISTER(...);` 与空块 `REGISTER(...) {}` 等价。

复位值计算时先将整个寄存器对象递归置零，再按源码顺序执行复位块。未赋值的结构体字段、数组元素和 `Int<N>` 位段都保持全 0；`bool` 为 `false`，内置整数和枚举的数值为 0。枚举即使没有值为 0 的成员，默认值仍为数值 0，而非首个枚举成员。

复位块可以只覆盖部分值，也可以读取当前寄存器对象的默认零值，例如：

```cpp
REGISTER(status, Status) {
    status.valid = true; // 其余字段保持 0
}
REGISTER(pipe, uint32_t, dims=[4]) {
    pipe[1] = pipe[0] + 3; // pipe[0] 已为 0；其余元素保持 0
}
```

C++ 仿真创建后的初始值、`sim_reset()`、RTL 硬件复位和寄存器 `resetnext()` 都使用上述复位值。硬件寄存器仍需由复位信号复位，不额外承诺未复位时的上电值。此规则针对寄存器复位对象；普通 C++ 局部变量仍需在读取前定义其值。

标量寄存器使用示例：

```cpp
REGISTER(counter, uint32_t, ports=2) {
    counter = 0;
}

TICK_IMPL() {
    uint32_t now = counter;
    counter.setnext<0>(now + 1);
    counter.setnext<1>(counter.get() + 2); // 等价显式读取
}
```

结构体寄存器建议显式使用 `.get()` 读取字段：

```cpp
STRUCT(Status) {
    uint8_t code;
    bool valid;
};

REGISTER(status, Status) {
    status.code = 0;
    status.valid = false;
}

TICK_IMPL() {
    Status s = status;
    uint8_t code = status.get().code; // status.code 在 C++ 中不能合法重载
}
```

多端口写入示例：

```cpp
REGISTER(value, uint8_t, ports=2) {
    value = 0;
}

SERVICE(write, ARG(uint8_t) data) {
    value.setnext<0>(data);
}

TICK_IMPL() {
    value.setnext<1>(value + 1);
}
```

同一周期中，较小端口编号具有更高优先级。上例中端口 `0` 的写入会覆盖端口 `1`。同一个写端口在同一周期内重复 `setnext` 属于非法用法；非 release 编译通常会触发断言。

数组寄存器示例：

```cpp
REGISTER(pipe, uint32_t, dims=[4], ports=1) {
    for (uint32_t i = 0; i < 4; ++i) {
        pipe[i] = 0;
    }
}

TICK_IMPL() {
    uint32_t v = pipe[0];
    pipe.setnext<0>(1, v + 1);
}
```

### WIRE(name, type) { ... }

定义周期内临时变量：

```cpp
WIRE(hit, bool) {
    hit = false;
}

TICK_IMPL() {
    hit = true;
}
```

`WIRE` 在每个周期开始时按代码块恢复默认值，之后可在当前周期内读写。

## 3.5 事务端口

事务端口分为请求端口 `REQUEST` 和服务端口 `SERVICE`。二者通过 `CONNECT` 建立连接，或者在模块行为代码中直接调用已引入的端口函数。

端口业务参数使用：

- `ARG(type) name`：只读输入参数，调用方驱动被调用方。
- `RESP(type) name`：只写响应参数，被调用方驱动调用方。

### REQUEST(name, handshake=false, dims=[], ARG(...), RESP(...))

定义请求事务端口：

```cpp
REQUEST(output, ARG(Int<25>) data, ARG(Int<7>) tag);
REQUEST(fetch, handshake=1, RESP(uint32_t) data);
REQUEST(lane_out, dims=[LANES], ARG(uint32_t) data);
```

参数说明：

- `handshake`：是否包含 valid-ready 握手返回值，默认 `0`。`handshake=1` 时事务函数调用返回 `bool`。
- `dims`：事务阵列形状，支持多维正整数常量表达式，维度乘积必须能用 `uint32_t` 表示。省略阵列属性时为普通端口。
- `ARG/RESP`：端口参数列表。

等价行为：

```cpp
REQUEST(send, ARG(uint8_t) data);              // void send(const uint8_t &data);
REQUEST(send, handshake=1, ARG(uint8_t) data); // bool send(const uint8_t &data);
```

阵列化请求端口支持显式坐标调用和无模板参数的批量调用：

```cpp
REQUEST(out, dims=[2], ARG(uint32_t) data);

TICK_IMPL() {
    out<0>(1);
    out<1>(2);
}
```

多维示例：

```cpp
REQUEST(fetch, handshake=1, dims=[2,3], ARG(uint32_t) address, RESP(uint32_t) data);

TICK_IMPL() {
    std::array<std::array<uint32_t,3>,2> address{};
    std::array<std::array<uint32_t,3>,2> data{};
    auto accepted = fetch(address, data);
    // accepted 是 std::array<std::array<bool,3>,2>。
    // 等价于
    // accepted[0][0] = fetch<0,0>(address[0][0], data[0][0]);
    // accepted[0][1] = fetch<0,1>(address[0][1], data[0][1]);
    // accepted[0][2] = fetch<0,2>(address[0][2], data[0][2]);
    // accepted[1][0] = fetch<1,0>(address[1][0], data[1][0]);
    // accepted[1][1] = fetch<1,1>(address[1][1], data[1][1]);
    // accepted[1][2] = fetch<1,2>(address[1][2], data[1][2]);
    // 仅在 accepted[i][j] 为真时使用 data[i][j]。
}
```

`fetch<1,2>(address[1][2], data[1][2])` 调用一个端口，参数仍使用原始标量类型。多维索引必须逐维完整给出，不能用一个扁平模板索引代替。裸调用按最后一维变化最快的顺序尝试所有端口，每个端口恰好调用一次；握手拒绝不会停止后续调用。

批量 ARG、RESP 和握手返回值按事务维度在原有类型外侧叠加 `std::array`。ARG 数组按值传递，在入口取得输入副本；RESP 数组按引用传递。实参表达式只求值一次，不支持标量广播。非握手批量调用返回 `void`，无参数事务也可直接裸调用；布尔结果数组不能直接用于 `if` 条件。

### SERVICE(name, handshake=false, dims=[], priority=0, ready=cond, ARG(...), RESP(...)) { ... }

定义服务事务端口：

```cpp
SERVICE(recv, ARG(uint8_t) data) {
    ...
}

SERVICE(deq, ready=q.deqvalid(), RESP(uint32_t) data) {
    data = q.front();
    q.deqnext();
}

SERVICE(write, priority=1, ARG(uint8_t) data) {
    ...
}
```

参数说明：

- `handshake`：是否包含 valid-ready 握手，默认 `0`。
- `ready`：握手 ready 条件。提供 `ready` 时等价于 `handshake=1`；如果显式写 `handshake=1`，必须提供 `ready`。
- `priority`：服务逻辑块的周期内执行顺序。值越大越先执行；正值在 Tick 前，负值在 Tick 后，Tick 的值为 0。同值之间不保证顺序。
- `dims`：服务端口阵列形状，必须与相连 REQUEST 的形状一致。
- `IDX`：当前服务端口的扁平编号；`IDX_DIM(d)`：第 `d` 维坐标，可用于实现和 ready 表达式。`d` 必须是合法的静态维度表达式。SERVICE 不增加批量调用接口。
- `ARG/RESP`：端口参数列表。
- `{ ... }`：事务成功触发时执行的逻辑。

带 ready 条件的服务：

```cpp
SERVICE(recv, handshake=1, ready=((cycle & 1) == 0), ARG(uint8_t) data) {
    sum.setnext(sum + data);
}
```

实现代码中读取 `RESP` 参数是非法的，`RESP` 参数进入逻辑函数时值未定义，只能由服务逻辑写出。

SERVICE 也支持前置声明。前置声明使用不带 `{ ... }` 代码块的 `SERVICE(...);`，用于先声明端口签名，之后必须由同名 `SERVICE(...) { ... }` 实现，或通过 `CONNECT_S_CS` 转发给签名一致的子模块服务；两种实现方式不能同时使用：

```cpp
SERVICE(recv, handshake=1, ARG(uint8_t) data);

SERVICE(recv, handshake=1, ready=q.deqvalid(), ARG(uint8_t) data) {
    ...
}
```

如果写了前置声明，则之后的同名实现必须与声明保持一致：`ARG/RESP` 的数量、类型和名字、`dims`、`handshake` 都必须匹配。

前置声明中不写 `ready=`，因为 ready 条件属于实现逻辑；`handshake=1` 的声明是合法的，对应实现仍必须提供 `ready=`。`priority` 是服务实现语义，声明中可以省略；如果声明中显式写了 `priority=`，则实现必须写出同样的 priority 值。

### 带有优先级的服务事务接口

- `priority`：相对于 Tick 和其他服务的顺序整数值，值越大越先执行，正值表示先于 Tick，负值表示后于 Tick。它不改变寄存器写端口的优先级，也不允许同周期重复写同一个端口。

服务优先级指定了一个周期内服务被触发时的顺序约束。但尽量通过寄存器优先级赋值和合理的模块划分来避免依赖优先级保证行为正确性，因为顺序约束会随着潜在的事务调用被传递，很容易导致循环依赖。

## 3.6 QUERY 与周期行为

### QUERY(name, type) { ... }

定义只读查询接口：

```cpp
STRUCT(Status) {
    uint32_t sum;
    bool valid;
};

QUERY(status, Status) {
    Status s;
    s.sum = sum;
    s.valid = true;
    return s;
}
```

带 INTERFACE 的模块必须先在 INTERFACE 中写 `QUERY(name, type);`，随后在默认实现或所选 VERSION 中提供同名、同返回类型的实现。QUERY 声明无代码块；实现必须有代码块。重复声明、重复实现、缺少实现及返回类型不匹配均报错。没有 INTERFACE 的模块仍可直接定义 QUERY，也可使用匹配的前置声明。

QUERY 始终是普通无参函数，不接受 `dims` 或调用模板坐标。返回数组时，通过 ALIAS 定义数组返回类型。

`QUERY` 不参与 `CONNECT` 连接，没有 `ARG/RESP` 参数，代表当前周期稳定状态下的一次无副作用观测。`QUERY` 中只应读取本模块状态、组合线网、内置组件 query 或已引入的子实例 query。

### TICK_IMPL() { ... }

定义模块每周期执行的行为：

```cpp
TICK_IMPL() {
    counter.setnext(counter + 1);
}
```

一个模块可以有多个 `TICK_IMPL` 代码块，生成器会把它们都纳入周期行为。

## 3.7 子实例与子接口引入

### CHILD_INSTANCE(module, name, dims=[...], PARAM(param)=value, ...)

定义子模块实例：

```cpp
CHILD_INSTANCE(Producer, prod);
CHILD_INSTANCE(LineNode, lane, dims=[LEN]);
CHILD_INSTANCE(DiagNode, mesh, dims=[HEI, WID], PARAM(WIDTH)=32);
```

参数说明：

- `module`：子模块类型名称，对应项目中的 `module.vul` 文件。
- `name`：子实例名称。
- `dims`：子实例数组维度。省略时为标量子实例。
- `PARAM(param)=value`：覆盖子模块中的 `PARAMETER`。
- `PARAM(param)=COORD(dim)`：将本级数组坐标绑定到子模块已有 `PARAMETER`；可只绑定部分维度，同一 `PARAM(param)` 只能赋值一次，常量赋值与坐标绑定互斥。绑定参数可显式下传，内部坐标不自动成为下级普通参数。详见第 8 章。

### USE_CHILD_SERVICE(instance, service, alias, dims=[N], ARG(...), RESP(...))

把子实例服务端口引入当前模块行为代码：

```cpp
CHILD_INSTANCE(Consumer, cons);
USE_CHILD_SERVICE(cons, recv, cons_recv, ARG(uint8_t) data);

TICK_IMPL() {
    cons_recv(1);
}
```

阵列化子实例可以使用具体索引或一个 `*` 通配维度：

```cpp
CHILD_INSTANCE(DiagNode, mesh, dims=[HEI, WID]);
USE_CHILD_SERVICE(mesh[*][0], left_in, mesh_in, dims=[HEI], ARG(uint32_t) data);

TICK_IMPL() {
    mesh_in<0>(1); // call mesh[0][0].left_in(1)
    mesh_in<1>(10); // call mesh[1][0].left_in(10)
}
```

`dims=[...]` 用于显式声明通配实例的阵列形状，必须逐维匹配 `instance` 表达式中的 `*` 维度；省略时从通配维度推断。无 `*` 时省略或写 `dims=[]`。子服务自身的事务维度继续由工具追加到引出端口形状。

### USE_CHILD_QUERY(instance, query, alias, type, dims=[...])

把子实例 query 引入当前模块：

```cpp
CHILD_INSTANCE(Node, node);
USE_CHILD_QUERY(node, status, node_status, Status);

QUERY(snapshot, Status) {
    return node_status();
}
```

`type` 始终是子 QUERY 本身的返回类型。具体索引引出保持这个类型；通配引出支持多个 `*`，每个通配维度按实例声明顺序在返回类型外层嵌套一层 `std::array`。显式 `dims=[...]` 必须逐维匹配通配形状，省略时自动推断。

```cpp
CHILD_INSTANCE(Node, mesh, dims=[2,3]);
USE_CHILD_QUERY(mesh[*][*], status, mesh_status, Status);
USE_CHILD_QUERY(mesh[1][*], status, row_status, Status, dims=[3]);

// 普通无参调用，返回快照值：
auto all = mesh_status(); // std::array<std::array<Status,3>,2>
auto row = row_status();  // std::array<Status,3>
Status s = all[1][2];
```

每次调用观测所有匹配实例并返回值副本，最后一维变化最快。子 QUERY 返回类型已有的数组维度保留在更内层，不会展平成一个维度。多次取元素时建议先保存一次快照。旧的 `mesh_status<0>()` 写法不再支持，改为 `mesh_status()[0]` 或保存快照后索引。QUERY 实现自身没有阵列化选项。

## 3.8 连接声明

连接 API 有四个宏名，差异来自连接两端是否属于子实例或当前模块边界。命名与参数顺序一一对应：

- **C**: Child，子实例名
- **R**: Request，请求端口名
- **S**: Service，服务端口名

### CONNECT_CR_CS(srcchild, srcreq, dstchild, dstserv)

连接子实例 request 到另一个子实例 service：

```cpp
CONNECT_CR_CS(prod, send, cons, recv);
```

### CONNECT_CR_S(srcchild, srcreq, dstserv)

连接子实例 request 到当前模块 service：

```cpp
CONNECT_CR_S(prod, send, recv);
```

### CONNECT_CR_R(srcchild, srcreq, dstreq)

连接子实例 request 到当前模块 request，用于把子实例请求暴露到模块边界：

```cpp
CONNECT_CR_R(cons, output, output);
```

### CONNECT_S_CS(srcserv, dstchild, dstserv)

连接当前模块 service 到子实例 service：

```cpp
CONNECT_S_CS(input, cons, recv);
```

连接两端的事务端口必须存在，`ARG/RESP` 类型和数量必须匹配，握手属性也必须一致。

阵列化内部连接示例：

```cpp
CHILD_INSTANCE(DiagNode, mesh, dims=[HEI, WID]);
CONNECT_CR_CS(mesh[$][?], right_out, mesh[$+1][?+1], left_in);
```

### 连接约束

对于父模块中定义的服务，则必须进行以下处理之一：
1. 被连接到某个子模块的某个服务，且必须具有相同的参数与返回值定义。
2. 被用户代码实现（在 `SERVICE(...) { ... }` 中提供实现代码）。

对于子模块的外部端口中定义的请求，则必须进行以下处理之一：
1. 被连接到某个子模块的某个服务，且必须具有相同的参数与返回值定义。
2. 被连接到本模块的外部端口中的某个请求，且必须具有相同的参数与返回值定义。
3. 被连接到本模块的外部端口中的某个服务，且必须具有相同的参数与返回值定义。

如果一个请求包含返回值或包含握手信号（`has_handshake` 为 `true`），则其仅能被连接到一个服务或代码实现，不允许一对多连接。
反之，如果一个请求不包含返回值且不包含握手信号，则允许一对多连接（广播连接）。

## 3.9 存储组件

### BRAM(name, type, size, read_ports=1, write_ports=1, mode=generic)

定义块 RAM：

```cpp
BRAM(data_array, uint32_t, 1024);
BRAM(data_array, uint32_t, 1024, read_ports=2, write_ports=1);
BRAM(data_array, uint32_t, 1024, mode=1rw);
```

`mode=generic` 使用显式读写端口数；`mode=1rw` 使用单读写口 BRAM 语义，`read_ports` 和 `write_ports` 均必须为 1。

### ROM(name, data_width, size, read_ports=1, init=path)

定义只读存储器：

```cpp
ROM(inst_rom, 32, 1024, init="program.hex");
ROM(inst_rom, 32, 1024, read_ports=2, init="program.hex");
```

### QUEUE(name, type, depth, enq_width=1, deq_width=1)

定义队列：

```cpp
QUEUE(q, uint32_t, 8);
QUEUE(q, uint32_t, 8, enq_width=3, deq_width=2);
```

普通队列默认单 enq / 单 deq。显式设置 `enq_width` 或 `deq_width` 大于 1 时表示多端口队列。

## 3.10 流水线块 PIPELINE

`PIPELINE` 在模块实现或选定的 VERSION 中声明流水线。函数体可以访问流水线端点、类型、配置常量及 header／HELPER 中的计算函数。通过 `AT_STAGE` 和 `AFTER_CYCLES` 可以在指定级调用模块声明的 `REQUEST`。

```cpp
PIPELINE(name=example, latency=3,
    IREG(name=source, type=Int<32>, ports=2) { source=1; },
    IVALID(name=source_valid, ports=2),
    OREG(name=result, type=Int<32>),
    OVALID(name=result_valid)
) {
    result = source + Int<32>(1);
}
```

`name, latency` 是必需属性，端点声明放在属性之后并以逗号分隔。latency 可使用 CONFIG、PARAMETER 常量，必须大于零。端点名称属于模块平铺命名空间：普通模块逻辑使用 `source.setnext<P>(value)`、`source_valid.setnext<P>(bool)` 写入输入，使用 `result.get()`、隐式转换、对应类型的只读索引读取输出。输入不提供读取接口，输出不提供写入或 hold/reset 控制接口。

IREG 接受 name、type、ports 和可选复位块。OREG 仅接受 name、type，禁止 ports 和复位块。两者都禁止 dims（包括空列表），且类型必须是非数组类型，不能通过 ALIAS 绕过；允许结构体类型含有数组字段。OREG 的内部写端口固定为一个。

IVALID／OVALID 可同时省略；出现任一声明时，必须各声明且仅声明一个。它们固定为 bool 标量，不接受类型、维度或初始化块。IVALID 可设置 ports，沿用输入寄存器的仲裁规则；OVALID 只接受 name。

内部 IREG 等价于 const 值参数，OREG 等价于可写引用参数，可以先赋值后读取。IVALID 是可读的 const bool 参数，OVALID 不在函数体作用域内。OVALID 与数据具有相同延迟。rtlgen 要求所有执行路径完整定义 OREG；valid 信号对寄存器的控制会被 PIPELINE 隐式处理，用户不能仅在 valid 为 true 时赋值。simgen 不检查输出完整定义，也不检查可综合性。

### 周期计数与有效位

若输入寄存器的值在边沿 k 生效，计算结果和对应 valid 在边沿 k+latency 生效于输出寄存器。调用 setnext 本身尚未让输入值生效，必须从提交输入的边沿开始计数。

父项目生成两侧寄存器，RTLZZ 插入 latency−1 级内部寄存器。simgen 通过 latency−1 级值缓冲模拟相同延迟；无 valid 时每周期计算，声明 valid 时只对有效输入计算。

默认每周期推进。OVALID 为 false 时数据不作保证。simgen 中，IVALID 为 false 时跳过组合函数，队尾无效时不写 OREG。未写入的 IREG 和 IVALID 保持原值。发送单周期有效脉冲时，在下一周期把 IVALID 写为 false。需要限流或暂停的仿真流水线可声明 `FLOW`。

### 初始化与复位

IREG 遵循声明复位值，IVALID 初始化及复位为 false。OREG 禁止用户复位块。纯计算且未声明 `FLOW` 的流水线用整组输入复位值运行组合函数得到 OREG 复位值。使用事务、采样或 `FLOW` 的流水线复位时清空在途实例、数据和有效位，`OREG` 从零起步。

### 固定级事务

`AT_STAGE(级号, 预留比例, 请求调用)` 注解一条独立的标量 `REQUEST` 调用语句。级号支持 CONFIG／PARAMETER 整数表达式，范围是 `1` 到 `latency`。预留比例是 `[0, 1]` 内的常量。响应通过既有的 `RESP` 输出参数取得。

```cpp
REQUEST(req1, ARG(uint32_t) value, RESP(uint32_t) response);
REQUEST(req2, ARG(uint32_t) value);

PIPELINE(staged, 3, IREG(input_value, uint32_t), IVALID(input_valid),
         OREG(output_value, uint32_t), OVALID(output_valid)) {
    uint32_t a = 0;
    AT_STAGE(1, 0.2, req1(input_value, a));
    uint32_t b = a + 10u;
    AT_STAGE(3, 0.2, req2(b));
    output_value = b;
}
```

输入提交边沿为 `N` 时，示例分别在 `N+1`、`N+3` 执行两个请求，并在 `N+3` 提交有效输出。`if` 分支跳过的调用和空拍都不驱动请求。触发复位时，在途实例及其尚未发出的请求被取消。若省略有效位，流水线从复位释放后的首个计算区间开始每拍接收一笔输入。

`vulsimgen` 生成 C++20 协程，按实际执行路径在指定拍恢复。普通 `vulrtlgen` 按固定级、依赖和静态权重放置计算。`--auto-pipeline` 还按预留比例限制候选的级内时间预算。目标周期为 `1000 ps` 时，`0.2` 留出 `200 ps` 的事务时间和 `800 ps` 的内部时间。AutoPipe 将同一执行路径上的请求预留相加，对可证明互斥的路径取最大值。

完整的六级示例用 `CONNECT_CR_S(pipe, mix, mix_service)` 将子模块的 `REQUEST(mix, …)` 接到父模块的 `SERVICE(mix_service, …)`。服务在发起拍写回 `RESP`，后续 `AFTER_CYCLES(0, …)` 可直接使用这个值。示例的 C++ 和 RTL 共用 `Main.utb`，逐拍核对请求参数、响应和输出有效位。[模块](../../example/autopipe/transaction64/Mixed.vul) · [服务连接](../../example/autopipe/transaction64/Top.vul) · [生成命令与逐级预算](10-autopipe.md#带事务约束的流水线)

同一端口可以在同一级的互斥 `if/else` 分支各调用一次。即使分支在单个实例内互斥，同一端口的调用若放在不同级，也会因连续输入的实例重叠而被报告为冲突。沿一条可执行路径，固定级按源码顺序保持不递减。同级的后续调用可以使用前一个调用写出的 `RESP`。事务标注是一条独立语句。

如果工具链能证明每条可达路径均已处于目标级，C++ 生成器会直接发出普通调用。若有路径较早到达，生成代码会由 awaiter 等待目标级。参数和响应仍按调用语句的顺序求值。

运行生成的 C++ 仿真时，设置 `VUL_PIPELINE_TASK_TRACE=1` 可记录协程启动、挂起、恢复、释放和复位取消。日志中的 `start` 是该实例首次进入 Execute 的周期，`wake` 是该事件记录的唤醒周期。RTL 的 `*.sv.dbg` 文件记录调用点、预留比例、固定级和内部寄存器。调用点级号从 1 开始，RTLzz 内部计算级从 0 开始。[基线与逐拍回归](../../regression/generator_transaction_pipeline.py)

### 相对延迟

`AFTER_CYCLES(拍数, 预留比例, 请求调用)` 从当前路径最近一次事务或采样所在的拍起算。路径上的第一个时序操作从输入提交边沿起算。纯计算在当前拍执行。输入在 `N` 提交时，依次执行 `AFTER_CYCLES(1, …)` 与 `AFTER_CYCLES(3, …)` 会在 `N+1`、`N+4` 发起请求。后续调用用 `0` 可与上一次操作同拍执行，计算出的级号仍须在 `1..latency`。

同一个相对调用点必须能解析到唯一的级。若两个分支都在第 1 级完成事务，汇合后可继续写 `AFTER_CYCLES`。若各路径到达汇合点的拍数不同，可用 `AT_STAGE` 在共同的合法级重新对齐。生成报告记录相对拍数及解析后的固定级。

流水线函数体可以在条件分支提前 `return;`。在返回前写完该路径的 `OREG`，已写出的结果会在声明的末级与 `OVALID` 一起提交。提前结束的路径不会执行后续事务，也不参与后续相对调用点的到达拍计算。

### 辅助函数与有界循环

可以在本模块的 `HELPER()` 中定义带事务的普通 C++ 函数，并在 `PIPELINE` 中使用其返回值。

```cpp
HELPER() {
    uint32_t fetch_value(uint32_t input) {
        uint32_t response = 0;
        AT_STAGE(1, 0.2, req1(input, response));
        return response + 10u;
    }
}

PIPELINE(staged, 3, IREG(input_value, uint32_t), OREG(output_value, uint32_t)) {
    const uint32_t value = fetch_value(input_value);
    AFTER_CYCLES(2, 0.2, req2(value));
    output_value = value;
}
```

辅助函数可以直接调用另一个带时序约束的辅助函数。调用可以独立成句、作为初始化或赋值的完整右侧，或直接作为辅助函数的返回表达式。函数使用显式返回类型、具名参数和唯一函数名。返回类型支持值类型与 `void`，返回值的函数在每条路径末尾提供值。辅助函数里的 `AT_STAGE` 沿用根流水线的级号，`AFTER_CYCLES` 从调用路径实际到达该语句的拍计数。

实参表达式在调用处求值。辅助函数体中的名称按函数定义处的作用域解析。例如，函数读取模块配置 `BIAS` 时，调用方的同名局部变量不会改变它读到的值。要让函数使用局部变量的值，可将其作为实参传入。

`vulsimgen` 生成子协程，由根任务的调度器唤醒。子协程完成后，父协程在同拍从调用处继续。值参数在进入辅助函数时初始化，引用参数可引用仍由父任务持有的局部对象。复位或取消时，根任务及其挂起的子任务一起销毁。RTL 生成器将直接调用静态展开。带时序约束的辅助函数支持可静态解析的直接调用。

含事务的 `for` 可使用形如 `for (int i = 0; i < COUNT; ++i)` 的计数式。起点、上界和退出前最后一次递增的结果都须在索引类型的取值范围内。每次迭代的索引可用于级号表达式和 `if constexpr` 条件。跨迭代使用的局部量随同一流水线实例保存。交叠实例仍按物理端口检查同拍冲突。含事务的循环体使用顺序执行的结构化语句。

### 请求握手

请求声明 `handshake=1` 时，`AT_STAGE` 和 `AFTER_CYCLES` 可用第四个参数接收 `bool` 返回值。服务接受时返回 `true`，并写入 `RESP`。拒绝时返回 `false`，`RESP` 变量保留当前值，流水线沿源码继续执行。每个调用点只在解析出的级发起一次请求。

```cpp
REQUEST(fetch, handshake=1, ARG(uint32_t) address, RESP(uint32_t) data);

// Inside PIPELINE
uint32_t data = 0;
bool accepted = false;
AT_STAGE(1, 0.2, fetch(address, data), accepted);
result = accepted ? data : fallback_value;
```

### 寄存器采样

`SAMPLE_AT(stage, register_name, target)` 在指定级读取本模块普通、非数组 `REGISTER` 的已提交值，并复制到可写的 `target`。级号沿用 `AT_STAGE` 的范围和顺序规则。若同拍执行了该寄存器的 `setnext`，采样值仍来自本拍 Execute 可见的寄存器状态。要在后级使用早期读取的值，可把它存入局部量。

```cpp
uint32_t early = 0;
uint32_t late = 0;
SAMPLE_AT(1, status, early);
SAMPLE_AT(3, status, late);
result = early + late;
```

写在事务调用内的 `ARG` 表达式在发起拍求值。需要提前取值时，先计算到局部量或用 `SAMPLE_AT` 指定采样拍。RTL 和 AutoPipe 将采样端口固定在声明的级。

### 入口背压、暂停与取消

`FLOW(ready_name, ii, capacity, stall_register, cancel_register)` 是 `vulsimgen` 的流水线属性，要求同时声明 IVALID 和 OVALID。`ii` 为正整数，`capacity` 取 `1..latency`。两个控制项分别使用本模块普通的标量 `bool` 寄存器，或用 `false` 禁用对应控制。

```cpp
REGISTER(paused, bool);
REGISTER(flush, bool);

PIPELINE(filtered, 5, IREG(input, uint32_t), IVALID(input_valid),
         OREG(output, uint32_t), OVALID(output_valid),
         FLOW(can_accept, 2, 2, paused, flush)) {
    output = input + 1u;
}
```

模块逻辑可调用 `can_accept()`，例如把它通过 `QUERY` 暴露给生产者。它表示下一次 Execute 能否采纳当前已提交的 IREG／IVALID。刚用 `setnext` 写入的输入在 Commit 后才成为这一组待采纳的值。ready 和 IVALID 同时为真时启动实例。生产者可保持被阻塞的输入，也可在 Commit 更新或撤回它。提交端口的争用沿用寄存器写入优先级。一次采纳后，更新或撤回入口可避免在 ready 再次变真时重复启动同一笔输入。

只有推进的拍才计入延迟与 II，协程跟踪也使用推进拍计数。在途上限在本拍接收前检查，末级结果在该拍 Commit 后释放名额。暂停时在途进度保持，OVALID 清零，OREG 保持。取消优先于暂停，并在 Commit 丢弃全部在途任务及待输出结果，重置推进拍和 II 计数。已提交的服务副作用及输入寄存器保留各自的值。解除控制后，仍有效的已提交输入可重新启动。本属性目前用于 C++ 仿真。

### 并行仿真

默认单线程。运行生成的 C++ 仿真时设置 `VUL_SIM_WORKERS=2` 可并行执行无跨子树事务连接的相邻兄弟子树。每组 Execute 完成后才继续后续调度，Commit 在组外顺序执行。使用并行模式时，用户的 C++ 辅助代码需自行同步共享的可变宿主状态。协程生命周期跟踪使用单线程。

编译生成的仿真程序时，定义 `VUL_PIPELINE_FRAME_POOL` 可启用协程帧池。线程按块大小复用已释放的帧，最多缓存 128 个不超过 1024 字节的块。普通仿真构建使用系统堆分配。[帧分配与吞吐基准](../../regression/transaction_pipeline_perf.cpp)
