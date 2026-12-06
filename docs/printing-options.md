# Printing 配置参数

状态：当前实现（0.13.0）。  
原则：**Printing 页把“求值后的结果”打印为代码、标记语言或纯文本**。本轮不提供“保留原式/关闭求值”选项。

## 1. 用户可见参数

| 参数 | 位置 | 可选值 | 默认 | 说明 |
|---|---|---|---|---|
| Language | Printing 工具栏 | C / C++ / Fortran / Python / NumPy / SciPy / JAX / CuPy / Octave/MATLAB / R / Julia / Rust / JavaScript / GLSL / Mathematica / Maple / SMT-LIB / PyTorch / TensorFlow / LaTeX / MathML / Unicode / SymPy str / SymPy srepr | C | 所有表示同一层级；切换后版本列表重建 |
| Version | Language 右侧 | C89 / C99 / C11；C++11 / C++17；Fortran 66 / 77 / 90 / 95 / 2003 / 2008；MathML Content / Presentation | C99 | 没有版本概念的语言隐藏此项 |
| Option | Advanced options 对话框 | Fortran: Fixed / Free | Fixed | Fortran 源码形式；其他语言隐藏此项 |
| Convert | Printing 标题右侧 | — | — | 显式转换；不会随输入或格式自动执行 |
| Advanced options | Printing 工具栏 | 按当前 printer 显示 | — | 打开 RinUI Dialog；只显示该 printer 接受的原生参数 |
| Ctrl+Return | Printing 页 | — | — | 与 Convert 等价；左侧为空或正在转换时禁用 |
| Expression | 左栏 | 任意可解析表达式 | 来自 Calculator | 未被用户编辑时同步 Calculator 输入；用户编辑或清空后不再自动回填 |
| Copy | 右栏工具栏 | — | — | 复制转换后的文本 |

切换 Language / Version / Option 会清空右侧旧结果，但不会自动转换，必须点 Convert 或按 Ctrl+Return。

## 2. 格式注册表

最终格式由 `language + version + option` 定位；后端只接收最终的 `format_id`。

| Language | Version | Option | format_id | assign_to API |
|---|---|---|---|---|
| C | C89 | — | `c89` | 支持 |
| C | C99 | — | `c99` | 支持 |
| C | C11 | — | `c11` | 支持 |
| C++ | C++11 | — | `cpp11` | 支持 |
| C++ | C++17 | — | `cpp17` | 支持 |
| Fortran | 66 | Fixed | `fortran66-fixed` | 支持 |
| Fortran | 77 | Fixed | `fortran77-fixed` | 支持 |
| Fortran | 90 | Fixed | `fortran90-fixed` | 支持 |
| Fortran | 90 | Free | `fortran90-free` | 支持 |
| Fortran | 95 | Fixed | `fortran95-fixed` | 支持 |
| Fortran | 95 | Free | `fortran95-free` | 支持 |
| Fortran | 2003 | Fixed | `fortran2003-fixed` | 支持 |
| Fortran | 2003 | Free | `fortran2003-free` | 支持 |
| Fortran | 2008 | Fixed | `fortran2008-fixed` | 支持 |
| Fortran | 2008 | Free | `fortran2008-free` | 支持 |
| Python | — | — | `python` | 不支持 |
| NumPy | — | — | `numpy` | 支持 |
| SciPy | — | — | `scipy` | 支持 |
| JAX | — | — | `jax` | 支持 |
| CuPy | — | — | `cupy` | 支持 |
| Octave/MATLAB | — | — | `octave` | 支持 |
| R | — | — | `r` | 支持 |
| Julia | — | — | `julia` | 支持 |
| Rust | — | — | `rust` | 支持 |
| JavaScript | — | — | `javascript` | 支持 |
| GLSL | — | — | `glsl` | 支持 |
| Mathematica | — | — | `mathematica` | 不支持 |
| Maple | — | — | `maple` | 支持 |
| SMT-LIB | — | — | `smtlib` | 不支持 |
| PyTorch | — | — | `pytorch` | 支持 |
| TensorFlow | — | — | `tensorflow` | 不支持 |
| LaTeX | — | — | `latex` | 不支持 |
| MathML | Content | — | `mathml-content` | 不支持 |
| MathML | Presentation | — | `mathml-presentation` | 不支持 |
| Unicode | — | — | `unicode` | 不支持 |
| SymPy str | — | — | `sstr` | 不支持 |
| SymPy srepr | — | — | `srepr` | 不支持 |

共 37 个格式，全部在同一个 Language 选择器中。`PrintFormat.kind` 仍记录 `code` / `markup` / `text`（用于文档、测试和未来的分组展示），但页面不再多一层 Category 选择器。`assign_to` 只存在于代码格式的 API/DTO；当前 Printing UI 不暴露赋值目标字段。

## 3. 各 Printer 参数

SymPy printer 的参数分两层：`assign_to` 是函数参数，其他大多是 `**settings` 里的 printer setting。未知 setting 会直接抛 `TypeError`。

### 3.1 通用参数

| 参数 | 典型默认 | 说明 | 不适用/注意 |
|---|---|---|---|
| `assign_to` | `None` | 输出一条赋值语句；参数是目标变量名 | Python、Mathematica、TensorFlow、SMT-LIB 不接受；NumPy/SciPy/JAX/CuPy/PyTorch 对部分数组表达式可能失败 |
| `standard` | 各语言默认 | C/C++/Fortran 标准；Python 系打印器用 `python3` | Octave/R/Julia/Rust/JS/GLSL/Mathematica/Maple/SMT-LIB 不接受 |
| `source_format` | `fixed` | Fortran 的 `fixed` / `free` | 仅 Fortran |
| `name_mangling` | `True` | Fortran 标识符/关键字处理 | 仅 Fortran |
| `precision` | 17（R/Mathematica 15，GLSL 9，SMT 单独参数） | 浮点字面量/常量折叠位数 | Maple 不接受 |
| `strict` | `True` | 不支持的构造报错；`False` 输出注释/伪代码，不是有效源码 | SMT-LIB 不接受 |
| `user_functions` | `{}` | 未知函数名 → 目标代码名 | Maple、TensorFlow、SMT-LIB 不接受（SMT 用 `known_functions`） |
| `allow_unknown_functions` | `False`（Maple 为 `True`） | 是否把未知函数当普通符号打印 | SMT-LIB 不接受 |
| `fully_qualified_modules` | `True` | Python 系是否输出 `math.sin`/`numpy.sin` 这种完整模块名 | Python/NumPy/SciPy/JAX/CuPy/PyTorch/TensorFlow |
| `order`、`full_prec`、`human`、`inline` | `None`/`auto`/`True`/按 printer | 符号排序、浮点全精度、人类可读顺序、内联表达式 | SMT-LIB 不接受 |
| `contract` | 多数 `True`；Python 系 `False` | 矩阵/数组收缩 | Mathematica/Maple/SMT-LIB 不接受 |
| `dereference` | 按 printer | 指针/解引用相关 | C/C++/R/Rust 有该 setting；其余无 |
| `error_on_reserved`、`reserved_word_suffix` | `False`、`_` | 目标语言保留字冲突处理 | SMT-LIB 不接受 |

### 3.2 逐 printer 参数

通用 settings 的适用性见 3.1；本表只列语言相关差异。

| Printer / 函数 | assign_to | standard / source | precision 默认 | 特有参数与备注 |
|---|---|---|---|---|
| C `ccode` / C89/C99/C11 | 支持 | C89/C99/C11 | 17 | `dereference`、`contract=True`；C99 默认 |
| C++ `cxxcode` | 支持 | c++11/c++17 | 17 | `dereference`、`contract=True` |
| Fortran `fcode` | 支持 | 66/77/90/95/2003/2008 | 17 | `source_format=fixed/free`（66/77 仅 Fixed）、`name_mangling`；常量函数参数会折叠成浮点 |
| Python `pycode` | **不支持** | `python3` | 17 | `fully_qualified_modules=True`、`inline=True`、`contract=False` |
| NumPy `NumPyPrinter().doprint` | 支持（部分表达式） | `python3` | 17 | `fully_qualified_modules=True`、`contract=False`；数组函数加 `assign_to` 可能报 `ArrayElementwiseApplyFunc` |
| SciPy `SciPyPrinter` | 支持（部分表达式） | `python3` | 17 | 同 NumPy；特殊函数映射到 SciPy/NumPy |
| JAX `JaxPrinter` | 支持（部分表达式） | `python3` | 17 | 同 NumPy；输出 `jax.numpy.*` |
| CuPy `CuPyPrinter` | 支持（部分表达式） | `python3` | 17 | 同 NumPy；输出 `cupy.*` |
| Octave `octave_code` | 支持 | — | 17 | `contract=True`、`inline=True` |
| R `rcode` | 支持 | — | 15 | `contract=True`、`dereference`、`inline=False` |
| Julia `julia_code` | 支持 | — | 17 | `contract=True`、`inline=True` |
| Rust `rust_code` | 支持 | — | 17 | `contract=True`、`dereference` |
| JavaScript `jscode` | 支持 | — | 17 | `contract=True`、`inline=False` |
| GLSL `glsl_code` | 支持 | — | 9 | `use_operators=True`、`zero=0`、`mat_nested=False`、`mat_separator=",\n"`、`mat_transpose=False`、`array_type="float"`、`glsl_types=True`、`contract=True` |
| Mathematica `mathematica_code` | **不支持** | — | 15 | `user_functions`、`strict`、`human` 等；无 `contract`/`standard`；`Integral` 输出 `Hold[Integrate[...]]` |
| Maple `maple_code` | 支持 | — | —（不接受 precision） | 不接受 `user_functions`/`contract`/`standard`；`allow_unknown_functions=True`、`inline=True`；`Integral` 当前不支持 |
| SMT-LIB `smtlib_code` | **不支持** | — | `precision=None` | 独立参数：`auto_assert`、`auto_declare`、`symbol_table`、`known_types`、`known_constants`、`known_functions`、`prefix_expressions`、`suffix_expressions`、`log_warn` |
| PyTorch `torch_code` | 支持（部分表达式） | `python3` | 17 | `requires_grad=False`、`dtype="torch.float64"`、`torch_version`、`fully_qualified_modules=True`、`contract=False` |
| TensorFlow `tensorflow_code` | **不支持** | `python3` | 17 | `tensorflow_version`、`fully_qualified_modules=True`、`contract=False`；不接受 `user_functions`/`assign_to` |

### 3.3 Printing 页实际暴露的参数

第一层工具栏：

- `language`（全部格式平铺：代码语言、LaTeX、MathML、Unicode、SymPy str、SymPy srepr）
- `version`（只有存在版本的语言显示）
- `Convert`

**Advanced options** 对话框（RinUI `Dialog`）按当前 printer 只显示适用的项：

- Fortran：`source_format`（Fixed/Free）
- 通用（Code）：`assign_to`、`precision`、`strict`
  - `assign_to` 的 placeholder 说明它会生成赋值语句；留空只输出表达式。
  - `precision` 是 SpinBox：`0 = Default`（printer 自身默认），显式范围 `1..50`。
- Python 系：`fully_qualified_modules`
- 支持收缩的 printer：`contract`
- PyTorch：`requires_grad`、`dtype`
- SMT-LIB：`auto_assert`、`auto_declare`
- LaTeX：`mode`（Plain / Equation / Inline）
- Unicode：`num_columns`（`0 = Default`，显式范围 `1..200`）
- MathML / SymPy str / SymPy srepr：没有可调项，Advanced options 按钮隐藏

Markup/Text 的 printer 不接受 `assign_to`；即使 API 传入也会在 worker 中返回错误，而不是悄悄忽略。

以下仍只在 API/`printing.py` 中存在，**没有 UI**：

`user_functions`、`allow_unknown_functions`、`inline`、`order`、`full_prec`、`human`、`name_mangling`、`dereference`、GLSL 矩阵参数、SMT-LIB 其余参数、TensorFlow `tensorflow_version`。

## 4. DTO 与内部参数

`python/worker_protocol.py`：

```text
PrintFormat
  id, label, group, kind, supports_assign_to,
  language, version, option

PrintExpression
  expression, format_id, assign_to, settings

PrintRequest
  srepr, format_id, assign_to

PrintResult
  format_id, label, source, is_error, error_message
```

- `PrintExpression`：Printing 页的 Convert 路径。worker 使用当前 `ParsePolicy` 和变量 `Scope`，调用 `Calculator.evaluate`，再把 `settings` 交给 `python/printing.py`。
- `PrintRequest`：保留的结果路径，直接恢复 `ResultView.srepr` 后打印，不同步 scope/parser policy。
- `PrintResult`：成功时带 `source`；失败时 `is_error=True` 并带 `error_message`。
- `ResultView.srepr` 超过 200 kB 时被丢弃，避免结果回复异常膨胀。
- 生成代码永远不会在应用内执行；LaTeX/MathML/Unicode 只是文本，不交给渲染器执行。

### 运行时行为

- Convert 与 Calculator 共用同一个 Compute worker；不新增 SymPy 进程。
- 请求沿用 `ProcessBackend(10 s)` 的截止时间；超时后 worker 被替换。
- 计算正在执行、变体仍在准备、或已有导出在跑时，Convert 只弹警告，不取消当前工作。
- 没有导出队列，也没有多 worker 模式。

## 5. Fortran 参数

| 参数 | 当前值 | 说明 |
|---|---|---|
| `standard` | 66 / 77 / 90 / 95 / 2003 / 2008 | 由 Version 选择 |
| `source_format` | `fixed` / `free` | 由 Option 选择；66/77 只提供 Fixed（历史上没有自由格式） |
| `strict` | `True` | 不支持的构造直接报错，不输出伪代码；UI 不暴露 |
| `precision` | SymPy 默认（17） | 控制常量折叠位数；UI 不暴露 |

Fixed：

```fortran
      (1.0d0/2.0d0)*x**2 + sin(x)
```

Free：

```fortran
(1.0d0/2.0d0)*x**2 + sin(x)
```

注意：SymPy 的 `FCodePrinter` 会把常量函数参数折叠成浮点，例如：

```text
sin(1) + sin(2)
-> 0.84147098480789651d0 + 0.9092974268256817d0
```

这是 Fortran printer 的固定行为，没有公开开关。

## 6. 当前不提供

| 功能 | 状态 |
|---|---|
| 关闭自动求值 / 保留原式 | **未提供**；Convert 始终调用 `Calculator.evaluate` |
| 仅跳过 `simplify` | 未提供 |
| 真正的未求值函数模式（`integrate` → `Integral`） | 未提供 |
| 多 worker / worker pool | 未提供；所有打印复用 Calculator worker |
| 打印队列 | 未提供；计算/变体/打印进行中会警告 |
| 屏幕键盘 | 未提供 |
| UI 级 `assign_to` | 代码格式由 Advanced options 提供；markup/text 不支持 |
| UI 级 `precision` / `strict` | 代码格式由 Advanced options 提供 |
| Aesara / Theano | 未列入；需要可选运行时且已废弃 |

### 未求值结构的现实限制

- 当前 `integrate(...)` / `diff(...)` 会先在 `Calculator.evaluate` 中执行；`evaluate=False` 也不会阻止这些函数调用。
- 直接输入 `Integral(...)` 经过当前 `Calculator.evaluate` 仍可保留；`Derivative(...)` 会被 `_simplified` 求值成 `cos(x)` 之类的表达式。因此当前 Convert 路径通常没有未求值导数可交给 printer。
- 如果对象能到达 printer，能力也不一致：
  - Mathematica：`Integral` → `Hold[Integrate[...]]`；
  - Maple：`Derivative` → `diff(...)`，但当前 Maple printer 不支持 `Integral`；
  - C/C++/Fortran/Python/NumPy/Julia/R/JavaScript 等会报 `PrintMethodNotImplementedError`；
  - `strict=False` 会产生注释/伪代码，不是有效源码。
- 因此“对所有语言开一个关闭求值开关”并不能让所有语言生成等价算式；如果未来要做，应做单个 **Preserve expression** 模式，而不是两个“求解/化简”复选框。

## 7. 维护：新增格式

1. 在 `python/worker_protocol.py` 的 `PRINT_FORMATS` 增加一条：
   - 必填 `id`、`label`、`kind`、`language`；
   - 可选 `version`、`option`；
   - 设置 `supports_assign_to`。
2. 在 `python/printing.py` 的 `_PRINTERS` 增加同 id 的打印函数；非代码格式要显式拒绝 `assign_to`。
3. 在 `python/syntax.py` 的 `_FORMAT_LEXERS` 增加同 id 的 Pygments lexer（无语法布局文本用 `text`，Python 语法用 `python`）。
4. 更新 `tests/test_printing.py`（全部格式、语言标记、assign_to、错误路径）和 `tests/test_syntax.py`。
5. UI 自动从 `PRINT_FORMATS` 派生 Language/Version 级联选择器，不需要为新语言写 QML。
6. 如果改变默认格式，同步修改 `qml/pages/PrintingPage.qml` 中 `initial` 的 `"c99"` 查找。
7. 更新 `.Agent/DEVELOPER_GUIDE.md` 和本文档。

## 8. 高亮

- 代码格式走 Pygments lexer；LaTeX 用 `latex`，MathML 用 `xml`，`sstr`/`srepr` 用 Python，Unicode 用无语法 `text`。
- 映射按概念对齐 TextMate：`Name.Tag → TAG`、`Name.Attribute → ATTRIBUTE`、`Keyword.Type → STORAGE`、类名 → `TYPE`；`Name` 后跟 `(` 才按调用名处理（大写 → TYPE，其他 → CALLABLE）。
- `scripts/extract_themes.py` 的 scope 解析只接受“等于或比目标更宽”的 selector，修复了语言专属 selector 覆盖基础 `keyword`/`variable` 颜色的问题。
- Unicode `pretty` 是二维排版文本，没有稳定 token 语法，只保留括号层级色。

## 9. 当前决策

- 一个 Printing 页、一个扁平的 Language 选择器覆盖全部格式；不为 LaTeX/MathML/Unicode 另开页面。
- `sstr` 是 SymPy 的字符串打印器，输出 `sin(x)**2` 这类语法文本，不是自然语言散文；它和 `srepr` 都按 Python 高亮。
- `kind` 只是注册表元数据，不是 UI 层级。
- 只保留“求值后打印”，不增加关闭求值的简化开关。
- Fortran 按版本暴露 Fixed/Free；66/77 仅 Fixed，默认 Fixed。
- 不引入多 worker；导出与计算共享一个 Compute worker。
- 不支持构造明确报错，不生成“看起来能编译”的伪代码。
