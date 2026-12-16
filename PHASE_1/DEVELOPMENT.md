# DSAA4032 · Data Agent 开发与实验记录

本文用于跟踪 Phase 1 的设计决策、可复现实验和报告证据。每次重大更新先在本文追加计划，写明假设、对照和验收标准，再改动实现。完成后在原条目补充结果、失败案例和取舍。保留失败实验。所有命令均从 `PHASE_1/` 运行。

- 个人仓库为 [peihanZENG/kddcup2026-data-agents-starter-kit](https://github.com/peihanZENG/kddcup2026-data-agents-starter-kit)，开发分支为 `peihan/cdm-project`，远端名为 `personal`。保留 `origin` 供查阅上游。
- 官方基线为 `069ee5b`，本地修复版为 `4ea20d3`。后续比较需注明基于哪个版本。
- 本地配置、模型密钥、课程数据和原始运行日志不提交。日志中的代码和数据片段仅用于本地诊断。推理阶段只读当前题的 `context/`，参考答案仅用于运行结束后的离线评测。

## 1. 问题和基线架构

输入是一条自然语言问题和独立的任务目录，输出为带列名的 `prediction.csv`。本地公开集共 50 题，包含 easy 15、medium 23、hard 11、extreme 1。按目录内 CSV、JSON、DB 三类文件统计，37 题至少含两类，12 题只有一类，1 题只含 Markdown。全部 50 题都有 `knowledge.md`。文件共存不代表每题都需要跨源连接。

| 模块 | 当前职责 | 可验证的局限 |
| --- | --- | --- |
| `run/runner.py` | 读取任务、运行子进程、处理超时、写出结果和轨迹 | 内部计时止于输出写入前，需额外测量完整进程耗时 |
| `agents/react.py`、`agents/prompt.py` | 循环组装系统提示、任务和全部历史，解析单个 JSON 动作 | 每轮重发预览和失败动作，旧错误可能反复出现 |
| `tools/registry.py`、`tools/filesystem.py` | 分别预览文件、查询 SQLite 或执行 Python | SQLite 看不到独立 CSV，预览不足以证明结果完整 |
| `agents/model.py` | 通过兼容 OpenAI 的接口请求模型并取回正文 | 未保留服务端 token usage，无法从旧日志精确恢复 |
| `answer`、`agents/runtime.py` | 检查表格形状、终止循环、标记是否提交 | `succeeded` 只代表交付了表格，无法判断字段含义和行是否完整 |

## 2. 既有证据与修复

### 2026-11-20 · 单题诊断

下表来自本地 `artifacts/runs/<run_id>/task_269/trace.json` 和对应预测文件。耗时取 `e2e_elapsed_seconds`。逐表比较包含表头和行顺序，仅作为诊断。历史运行早于修复提交，未逐条记录代码版本，不能作为严格消融对照。

| run_id（UTC） | 秒 | 记录步数 | 离线核对 |
| --- | ---: | ---: | --- |
| 20261119T233951Z | 600.057 | 0 | 超时，无预测。轨迹为空，无法定位具体卡点 |
| 20261119T235517Z | 77.385 | 16 | 第 7–16 步重复 Python 参数类型错误 |
| 20261119T235708Z | 22.403 | 8 | 7 行，额外返回了 full_name 列 |
| 20261119T235918Z | 66.669 | 13 | 6 行，CSV 预览止于第 4000 条，漏掉第 4599 条对应的 Spectre |
| 20261120T000611Z | 33.785 | 10 | 1 列 7 行，与公开参考表一致 |

四份非空轨迹都尝试在 SQLite 中查询实际位于 CSV 的 `hero_power`。正确路径是从 JSON 解析能力标识，在完整 CSV 中筛选英雄标识，再从数据库投影题目要求的名称列。该案例说明了数据源定位、查询覆盖范围和最终投影三个独立问题。五次运行均为同一道题，不能据此估计整体准确率。

### 2026-11-25 · 已有修复（4ea20d3）

- 对 `execute_python` 的字符串输入补齐 `code` 字段。其他缺失字段仍需显式反馈。
- 父进程等待子进程时轮询结果队列，减少大结果阻塞风险。尚不能将历史超时唯一归因于该问题。

## 3. 优化路线与验证标准

以下为待验证假设。每个阶段保留上阶段作对照，区分组合收益和单项收益。

| 阶段 | 计划改动 | 主要验证问题 |
| --- | --- | --- |
| V0 | 保存基线、离线比表、记录模型用量和耗时 | 能否区分运行失败、提交成功和答案匹配？缺失的用量须标为未知 |
| V1 | 自动提取紧凑数据目录，标明物理来源、字段、类型和样本范围 | 首次有效查询前调用数和查错表次数是否减少？小题输入是否增加？ |
| V2 | 用 DuckDB 或等价机制按需注册跨源视图，保留原生 SQLite 与 Python 回退 | 跨源连接是否覆盖完整输入？核查空值、重复键、类型推断与冷启动成本 |
| V3 | 按任务复杂度路由，复杂题先列计划，重复错误时切换工具 | 与单纯 ReAct 相比，重试次数和未完成率是否下降？ |
| V4 | 限制预览，保留关键状态和近期动作，按需检索知识文档 | 模型输入量能否下降且不丢失关联条件与业务定义？ |
| V5 | 由程序引用查询结果提交，验证投影、截断标记与行数 | 是否减少抄写错误、多列和漏行？保留合法重复行和题目指定顺序 |

## 4. 实验协议与报告素材

- 固定同一组任务、模型、温度、并发、步数和时限。先用单题验证接入，再选择覆盖不同格式与难度的开发集，最终对公开集进行配对比较。记录失败和超时，不将它们从分母删除。
- 课程指定模型为 `qwen3.5-35b-a3b`，温度 0，后端 seed 1024，上下文上限 262144 tokens。区分课程设置和本地实际可核实设置。当前本地配置最多 16 步，单并发，单题 600 秒。
- 报告分别列出有效预测率、表格完全匹配率、官方分数（有评测器时）、延迟中位数与 P95、输入与输出 token、重试次数。单题不报告分位数。按任务保留变好与变差的案例。
- 课程代码评分准确率占 20 分，延迟和 token 效率各占 10 分，两项效率奖励均受准确率加权。正式测试为独立的 20 道隐藏题。不可用公开集完全匹配率代替正式得分。
- 报告应覆盖问题与数据、架构和数据流、存储与查询、改进方法、消融与失败案例、限制及复现条件。记录 AI 参与的设计、代码与分析，以及实际完成的人工或程序核验。报告与最终提交代码对齐。

### 本地复现（Windows PowerShell）

```powershell
git rev-parse HEAD
.\.venv\Scripts\dabench.exe status --config configs/react_baseline.local.yaml
.\.venv\Scripts\dabench.exe run-task task_269 --config configs/react_baseline.local.yaml
```

运行后检查新目录的 `trace.json`、`prediction.csv`，再离线与 `data/public/output/<task_id>/gold.csv` 比较。CLI 退出码为 0 也需要检查失败原因和实际文件。

## 5. 迭代日志

### 2026-12-16 · V0 接入验证（模型连接受阻）

- **目标**：确认已有环境能独立完成一次真实 Qwen 调用、工具执行、输出落盘和个人分支推送。
- **对照**：保持 `4ea20d3` 的 Agent 代码与本地配置不变，复跑 `task_269`。先以本文作为试提交，不改动官方上游。
- **验收**：核实模型响应、轨迹、结果文件及远端分支提交。若访问受阻，记录失败所在层次并暂停性能优化。
- **运行结果**：`20261216T015836Z/task_269`，内部计时 19.065 秒。CLI 退出码 0，但 `trace.json` 显示 `succeeded=false`、0 步、`Model request failed: Request timed out.`，未生成预测文件。本次记为接入失败，不纳入算法效果比较。
- **诊断**：当前执行环境对配置中的模型主机调用 `getaddrinfo` 返回 11001，Git 命令行也无法解析 GitHub。密钥已配置，但身份认证与可用额度尚未验证。GitHub 连接器能读取个人分支，试提交仅包含本文。
- **决策**：暂缓 V1–V5。恢复执行环境的网络访问后，先复跑相同命令，再检查模型响应、工具调用和预测。

### 2026-12-16 · V0 复测通过（Qwen 直连，GitHub 经代理）

- 复测沿用 `4ea20d3` 的 Agent 代码、同一份本地配置和 `task_269`。模型主机已能正常解析，直连 TLS 握手成功。仅为本次进程设置 `NO_PROXY`，确认 HTTPX 为模型地址选择直连。无法仅凭这两次运行判断此前超时的根因。
- 运行 `20261216T020829Z` 的内部计时为 27.922 秒，9 步均收到模型回复。第 5 步缺少 `code` 字段，第 6 步 Python 读取了不存在的 CSV 路径。随后重新查看目录、执行 SQL 并提交，最终 `succeeded=true`。
- 运行结束后逐行读取预测和公开参考 CSV，1 列 7 行数据、表头及顺序均一致。该结果仅验证单题流程，整体准确率、可用额度和长期稳定性仍待评估。

在启用系统代理的 Windows 环境中，可在单独的 PowerShell 窗口中从 `PHASE_1/` 运行以下命令。模型主机从本地配置读取，Git 单次推送使用系统为 GitHub 选择的代理。推送前检查待提交内容，确保仅包含计划公开的文件。

```powershell
$modelHost = .\.venv\Scripts\python.exe -c "import yaml, urllib.parse as u; print(u.urlsplit(yaml.safe_load(open('configs/react_baseline.local.yaml'))['agent']['api_base']).hostname)"
if (-not $modelHost -or $modelHost -eq 'None') { throw 'Missing model host' }
$env:NO_PROXY = (@($env:NO_PROXY, $modelHost) | Where-Object { $_ }) -join ','
.\.venv\Scripts\dabench.exe run-task task_269 --config configs/react_baseline.local.yaml

$github = [uri]'https://github.com/'
$proxy = [System.Net.WebRequest]::GetSystemWebProxy().GetProxy($github)
if (-not $proxy -or $proxy -eq $github) { throw 'No GitHub proxy configured' }
git -c "http.proxy=$($proxy.AbsoluteUri)" push personal peihan/cdm-project
```

### 2026-12-16 · V0 全量基线

- 对照为 `19d0f8b`（算法同 `4ea20d3`）。先跑全部 50 题，保持提示、工具、模型、温度、单并发、16 步、600 秒不变。只加观测与调度修复。原单并发批量路径注入共享模型，跳过单题超时，改为与 run-task 一致的独立子进程。
- 假设独立计时和采集服务端 usage 可定位成本及失败来源。核查每题轨迹和落盘、失败分母、输入输出 token 及缺失数、错误动作和重复请求。按 UTF-8 CSV 的字段字符串、表头与行序严格比对，另报保留重复行的无序诊断。无官方评分器时不推算官方分数。
- 验收为 50 个独立终态和可重复离线汇总。若观测改变模型输入则退回。只推送代码、测试及去敏统计。

### 后续重大更新模板

1. 日期、版本、状态、基准提交和拟解决的具体失败案例。
2. 改动前的假设、作用模块、数据流变化、预期收益、风险及退回条件。
3. 固定任务清单、对照组、运行命令、配置、验收指标。
4. 实施后的提交、run ID、结果、异常和复核方法。
5. 是否保留改动、理由、报告可引用的证据与仍未验证的结论。
