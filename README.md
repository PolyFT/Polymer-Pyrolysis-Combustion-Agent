# PPCA · 高分子热解与燃烧逸出气体解析

给定高分子材料的 Py-GC/MS、TG-FTIR 或 TG-MS 数据，筛查可能的气相产物，列出支持该归属的谱峰、参考谱和未能解释的信号。三种方法可以分别运行，也可以按同一候选物对照结果。

**[运行代码](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/tree/main)　[模拟报告](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/cases/qualitative-demo.md)　[工具接口](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/architecture/QUALITATIVE-RUNTIME.md)　[GitHub Actions 验收](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49828906546)**

| 从哪里开始 | 当前内容 |
|---|---|
| [开发分支](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/tree/feature/qualitative-screening) | 后续开发分支；首版定性解析运行代码已于 2026-12-24 合入 main |
| [主分支](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/tree/main) | 可执行定性筛查、8 个常规 MCP 工具及可选的 DeepCPR 接口、公开资源核查、模拟用例和回归测试。运行记录见 [STATE.json](operations/STATE.json) |
| [研究路线](ROADMAP.md) | 现有证据、独立样品验证要求与后续方法选择 |
| [系统架构](architecture/SYSTEM-ARCHITECTURE.md) | 当前工具间的数据传递，以及尚待部署的科研智能体 |

## 从实验信号到候选物质

| 实验 | 主要计算 | 报告中可查的依据 |
|---|---|---|
| Py-GC/MS | 色谱提峰，比较峰顶谱余弦与 EI 加权点积排序 | 保留时间、特征离子、候选物、参考谱号和保留指数适用条件 |
| TG-FTIR | 提取吸收带，检索气相参考谱，对候选组分进行全温程拟合 | 波数、峰温、参考谱、相关系数及残差 |
| TG-MS | 识别离子流峰，按相容参考谱进行多组分拟合 | 离子通道、峰温、候选组分与未解释信号 |

候选 ID 连接原始扫描、匹配记录和结构信息。参考库自身的保留指数只在条件相符时显示数值。程序保留并列候选与未归属峰，不从拟合系数推断气体浓度。

## 首轮筛查留下未知峰时

[补充分析](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/orchestrator/followup.py)默认再执行一步；通过 `--budget 3` 等参数可启用最多 1–8 次补充工具调用，逐轮更新可选动作，禁止重复扩库和重复复查同一 GC 采集，记录每轮依据、调用及停止原因。2026-12-25 [PR #5](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/pull/5) 的 [82 项软件回归](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/51764239560) 全部通过；多轮流程已完成模拟数据及注入策略的软件验证，真实多轮模型决策和独立实测验证尚未完成。Qwen 只读取未匹配峰、可能共洗脱峰和可用新增参考谱的数量，在扩库重检、复查 GC 离子峰、停止三项中选择。程序检查工况、输入哈希和工具权限，再执行选择。模拟测试中，首轮小库缺少 A，扩库重检后找回 A，三种仪器均保留了最后一个库外峰。

GC 复核另有两个入口。PyMassSpec 按离子流的局部极大值查询 EI 谱。指定短色谱片段后，[DeepCPR](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/integrations/deepcpr.py) 可预测色谱轮廓，再由 pyMCR 估算各轮廓对应的 EI 谱并检索。两项结果都保留为同一次采集的补充解释，不能独立确认化合物。

## 怎样看验证结果

2026-12-24，[PR #1](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/pull/1) 已合入 main。合并前 [CI 51654061839](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/51654061839) 的 65 项软件回归全部通过，两项作业成功；合并提交与验收代码树无文件差异。新增输入哈希复核，防止输入持续变化后输出带旧证据指纹的报告。该结果仍不代表独立实测鉴定性能。

[定性解析联调记录](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49828906546)中，61 项测试通过。27 条公开 EI 参考谱的分子式和 InChI 全部通过 PubChem 核对。库内回查命中 26 条，四氟化碳因强特征不足保留为未归属。主分支的[资源核查记录](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49768635364)另行统计。

- **功能验证**用独立存放的模拟参考库检查三种分析流程。MCP 客户端把上一步返回的候选 ID 传给下一步，再与整案输出对照。[测试代码](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/tests/test_paper_methods.py)
- **参考库验证**用 27 条 MassBank 记录检查来源、库内回查、PubChem 结构信息与色谱条件。[公开数据核查](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/main/cases/public_catalog.py)
- **气相红外核查**用两组公开水蒸气实测谱检查波数对齐、吸光度转换和相关检索。[核查记录](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49830213953)
- **科学性能验证**尚缺带独立组分标签的实测样品。上述测试都不能给出真实未知样品的鉴定准确率。

GitHub Actions 使用临时运行器。当前仅使用模拟数据及经授权的公开资料，公开仓库、运行日志和摘要均不存放未公开的实验数据。开放式多轮规划和独立科学复核尚未部署。

## 资源与维护

| 内容 | 入口 |
|---|---|
| 资源目录与来源 | [数据库与模型](tool_registry/) · [下载清单](resources/DOWNLOAD-MANIFEST.json) · [来源索引](research/SOURCES.md) · [EI 资源核查](research/EI-RESOURCE-AUDIT-002.md) |
| 开发与验证 | [执行约束](AGENTS.md) · [工具准入](architecture/TOOL-INTEGRATION.md) · [Actions](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions) · [本地部署备选](operations/LOCAL-INTEGRATION.md) |
| 长期研究设计 | [角色与职责](agents/README.md) · [任务调度](architecture/TASK-ORCHESTRATION.md) · [综合科学研判](architecture/SCIENTIFIC-ASSESSMENT.md) |

资源登记、接口可用、软件测试通过和独立科学验证分别记录。数据库与预训练模型保留原许可和适用范围。

## 本地定性解析工作台

在仓库根目录使用 Python 3.12。基础计算使用 NumPy 和 SciPy。另装 PyMassSpec 可复查疑似共洗脱的离子峰，缺少时保留未归属和缺件记录。默认不下载模型。网页仅监听本机。

```bash
python -m pip install numpy==2.3.5 scipy==1.17.0
python -m orchestrator.workbench
```

打开 http://127.0.0.1:8765/ ，可直接运行三仪器模拟案例。选择本地文件时，查库只需 catalog.json，筛查同时选择 case.json 和其中引用的 CSV、CDF 或 NC，可附加 expanded.json。网页只接受同一层级的文件与内含谱图的参考库，合计至多 17 MiB。仅使用模拟和已授权的公开材料。使用可信本机环境，结果保存在 local_data/ppca-history，网页显示最近 30 次记录。退出服务按 Ctrl+C。

命令行可以独立运行，以下各命令使用不同输出目录。

```bash
python -m orchestrator.agent --demo --ask "分析 TG-FTIR 和 TG-MS 未归属峰" --out local_data/first
python -m cases.empa_extended --out local_data/empa37/catalog.json
python -m orchestrator.agent --ask "查分子式 C2H2Cl2" --catalog local_data/empa37/catalog.json --out local_data/query
```

第二条命令联网获取带有作者与许可信息的 MassBank 2026.11 Empa 实测参考谱。若已备有原始文件可加 --offline 目录。原 27 条基线保持不变，扩展快照另加 10 条，含同分异构体。输入参考谱不能代替独立样品。查库按指定字段精确匹配，返回每条记录及来源，同分子式不合并。单个样品的筛查可将 --demo 替换为 --case、--catalog 和可选的 --expanded，--budget 取 1 至 8，--model 可绑定已核验的本地 Qwen 权重。

当前通过规则识别仪器名称、定性筛查、未归属信号与查库请求。只执行受支持的谱学流程。task.json 中 plan 是规划模板，execution 记录实际覆盖范围，跳过的文献检索、未完成的科学审查和未知峰均须保留。自动核对扫描位置、证据索引和参考记录，未对样品作独立确证。适用格式和实验条件见 [数据接口](architecture/QUALITATIVE-RUNTIME.md)。
