# PPCA 系统架构

## 当前运行方式

第一版的目标是鉴定高分子热解与燃烧逸出气体中的候选物质。一个样品可以只提供一种仪器的数据。[开发分支的主控](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/orchestrator/analyze.py) 根据文件格式选择计算方法，按同一份输入和参考库组织结果。

```mermaid
flowchart TD
    A["仪器数据与采集条件"] --> B["提峰、选择相容参考谱"]
    C["已核查的参考库"] --> B
    B --> D["Py-GC/MS 峰顶谱检索"]
    B --> E["TG-FTIR 吸收带与谱图检索"]
    B --> F["TG-MS 多离子流解析"]
    D --> G{"逐峰证据检查"}
    E --> G
    F --> G
    G -->|"充分"| H["候选 ID 与匹配记录"]
    G -->|"不足"| I["保留备选及未归属原因"]
    H --> J["核对结构和来源"]
    H -->|"GC"| K["检查保留指数的适用条件"]
    H -->|"TG"| L["全温程拟合与残差"]
    I --> M["候选、证据及局限"]
    J --> M
    K --> M
    L --> M
```

### 首轮筛查之后

[补充分析](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/orchestrator/followup.py)只允许一次操作。大模型不接收谱图、文件名或用户文本。扩大参考库时，原有记录必须原样保留，样品与工况保持不变。前后两次报告单独保存，便于核查新增及消失的候选。

```mermaid
flowchart TD
    A["未归属峰及残差"] --> B{"有可用补充工具吗"}
    B -->|"无"| C["保留未归属"]
    B -->|"有"| D["Qwen 选择一次操作"]
    D --> E{"检查权限与输入"}
    E -->|"扩库"| F["重新筛查及全程拟合"]
    E -->|"可能共洗脱"| G["PyMassSpec 离子峰复核"]
    E -->|"停止或无效"| C
    F --> H["对照前后报告"]
    G --> H
```

### 工具如何衔接

常规配置提供 8 个接口，启动时绑定 DeepCPR 权重可使用第 9 个接口。整案分析直接复用相同的 Python 函数，避免在同一进程中反复传输谱图。另用真实 MCP 客户端检查工具之间的数据传递。

| 工具 | 接收什么 | 输出交给谁 |
|---|---|---|
| `screen_case` | 绑定的样品与参考库 | 输出各记录的扫描序号、候选物索引、证据和 TG 拟合摘要。扫描序号可用于逐峰复查 |
| `search_references` | 记录 ID、扫描序号 | 给出候选 ID、得分、所用谱库和未归属原因。候选 ID 供结构、保留指数及拟合工具使用 |
| `gc_ion_apices` | GC 扫描序列 | 按离子峰顶重建查询谱，交给同一 EI 检索与拒识程序 |
| `gc_resolve_segment` | GC 扫描起止位置和预先绑定的权重 | DeepCPR 预测轮廓，pyMCR 回归谱图，候选 ID 接入结构查询。该项由客户端按需调用 |
| `ei_weighted` | GC 扫描和已校准的 EI 参考谱 | 加权排序与同一扫描的余弦排序对照，必要时保留歧义 |
| `ftir_correlation` | 同一波数范围内的红外吸光度 | 相关排序用于单组分核查。混合谱还需检查各组分特征吸收带和残差 |
| `lookup_compounds` | 候选 ID 或精确结构字段 | 把当前模态的原记录号、分子式、结构标识和来源传给报告 |
| `get_retention_index` | GC 候选 ID、色谱柱、柱温、指数类型 | 单列条件一致、条件不同、缺少工况或无记录，不改变谱图排序 |
| `tg_nnls` | 同一条 TG 记录筛出的候选集合 | 输出全温程拟合、信号峰温及残差。整案与逐项调用使用同一候选集合核对 |

[接口与输入文件](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/architecture/QUALITATIVE-RUNTIME.md) · [常规工具联调测试](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/tests/test_paper_methods.py) · [查看报告](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/cases/qualitative-demo.md)

## 长期设计 V2.2

以下设计涵盖开放科研问答、九类专业角色及反应推理。规划器可以生成任务图，现有补充分析限于两个预设工具及停止选项。任意任务图执行、从头生成结构、多轮规划和独立科学复核仍待实现。

### 顶层开放科研任务

顶层控制以 [TOP-LEVEL-CONTROL.md](TOP-LEVEL-CONTROL.md) 为准。详见 [TASK-ORCHESTRATION.md](TASK-ORCHESTRATION.md) 和 [SCIENTIFIC-ASSESSMENT.md](SCIENTIFIC-ASSESSMENT.md)。Chief Agent 识别开放科研意图、分解任务与调度；九类专业能力按需共享工具，程序合并证据后直接进入全局综合科学研判，按复杂度审查后由 chief 组织答案。研判与审查均可反馈补充任务。以下谱图流程是其中一类路线，而非所有问题的必经流程。结构化 DAG 已定义；开放科研问题的综合研判和通用执行器仍待部署。

### 定位

面向高分子热解、燃烧及阻燃材料的实验谱图解析、化学结构鉴定与反应机理推理。以成熟科研成果集成为主，不重复训练或开发已有模型。

```mermaid
flowchart TD
 A[材料结构 / 实验谱图 / 工况] --> B[主智能体与数据质控]
 B --> C[质谱引擎]
 B --> D[红外引擎]
 B --> E[材料与文献知识引擎]
 C --> F[统一候选化学结构池]
 D --> F
 E --> F
 F --> G[参考谱及正向预测]
 G --> H[动态联合拟合与残差评价]
 H --> I{证据充分或预算终止}
 I -->|否| F
 I -->|是| J[反应推理与程序化证据合并]
 J --> N[全局综合科学研判]
 N --> O[按复杂度审查]
 N -->|补充任务| B
 O -->|需修订| B
 O --> K[Chief Agent 回答原始问题]
 L[工具注册库 / 数据库 / Paper2Agent] <--> B
 L <--> E
 K --> M[人工验证后知识入库]
```

### 五层架构

| 层 | 内容 |
|---|---|
| L5 科研交互 | 自然语言任务、文件导入、报告及审阅 |
| L4 调度与研判 | Chief 任务规划、动态调度、全局科学研判及独立审查 |
| L3 专业智能体 | IR、MS、结构、文献、热解、气相燃烧、凝聚相、烧蚀、阻燃机理 |
| L2 工具 | Python API、CLI、MCP、数据库 API |
| L1 资源 | 谱库、结构库、反应库、文献、经许可的实验数据 |

### MS 引擎

参考谱：NIST EI 库、WebBook、PPS、MoNA、MassBank；GC 分离：AMDIS/MS-DIAL；在线混合：pyMCR/NNLS/NMF；检索：GCMS-ID、Hybrid Search；逆向：SpecTUS、MASSISTANT；正向：RASSP、NEIMS、CFM-EI、QCxMS。逐项验证离子源、电子能量、元素范围、m/z 窗口及权限。

### IR 引擎

实验谱：NIST Quantitative IR、PNNL；谱线：HITRAN/HITEMP；分离与拟合：SpecQuant、pyMCR、SpectroChemPy；逆向：IR-Agent、IBM MultimodalAnalytical；正向：Chemprop-IR、PASGeN、HAPI、RADIS、DFT。使用检测气室温压、光程、分辨率，不直接使用燃烧炉设定温度。

### 材料与反应知识

Paper2Agent/Paper2Skill 按任务学习文献；PubChem/RDKit 统一结构；NIST PPS/F-Search 提供热解先验；RMG/Reaction SMARTS 提供候选反应；LLNL/CRECK/Cantera 处理适用气相网络；ATcT、Arkane、KinBot、AutoMeKin、xTB、ORCA 用于专项验证。特殊元素、高分子凝聚相及真实火焰反应不可默认被通用模型覆盖。

### 核心自主开发

统一接口、统一候选池、残差驱动混合谱迭代、证据融合与任务调度。候选取并集而非交集；中性物质、离子、自由基分开表示。缺失模态不自动淘汰。任何新增工具通过注册协议扩充，不改动主架构。

### 能力扩充

发现论文及代码 → 核查来源与许可 → 封装 → 复现 → 目标体系测试 → 审查准入。优先已有 API；Paper2Agent 按需调用，不必将每篇论文变成 Agent。工具清单含待验证的研究资源，已接入的功能见文首工具表。
