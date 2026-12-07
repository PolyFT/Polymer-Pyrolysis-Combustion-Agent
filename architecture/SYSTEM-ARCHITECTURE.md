# PPCA-Agent 系统架构 V1.0

## 定位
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
 I -->|是| J[反应推理与独立审查]
 J --> K[鉴定结果 / 未知信号 / 机理假设]
 L[工具注册库 / 数据库 / Paper2Agent] <--> B
 L <--> E
 K --> M[人工验证后知识入库]
```

## 五层架构
| 层 | 内容 |
|---|---|
| L5 科研交互 | 自然语言任务、文件导入、报告及审阅 |
| L4 调度 | 任务规划、工具路由、预算、迭代、独立审查 |
| L3 分析引擎 | MS、IR、材料知识、结构鉴定、反应推理 |
| L2 工具 | Python API、CLI、MCP、数据库 API |
| L1 资源 | 谱库、结构库、反应库、文献、经许可的实验数据 |

## MS 引擎
参考谱：NIST EI 库、WebBook、PPS、MoNA、MassBank；GC 分离：AMDIS/MS-DIAL；在线混合：pyMCR/NNLS/NMF；检索：GCMS-ID、Hybrid Search；逆向：SpecTUS、MASSISTANT；正向：RASSP、NEIMS、CFM-EI、QCxMS。逐项验证离子源、电子能量、元素范围、m/z 窗口及权限。

## IR 引擎
实验谱：NIST Quantitative IR、PNNL；谱线：HITRAN/HITEMP；分离与拟合：SpecQuant、pyMCR、SpectroChemPy；逆向：IR-Agent、IBM MultimodalAnalytical；正向：Chemprop-IR、PASGeN、HAPI、RADIS、DFT。使用检测气室温压、光程、分辨率，不直接使用燃烧炉设定温度。

## 材料与反应知识
Paper2Agent/Paper2Skill 按任务学习文献；PubChem/RDKit 统一结构；NIST PPS/F-Search 提供热解先验；RMG/Reaction SMARTS 提供候选反应；LLNL/CRECK/Cantera 处理适用气相网络；ATcT、Arkane、KinBot、AutoMeKin、xTB、ORCA 用于专项验证。特殊元素、高分子凝聚相及真实火焰反应不可默认被通用模型覆盖。

## 核心自主开发
统一接口、统一候选池、残差驱动混合谱迭代、证据融合与任务调度。候选取并集而非交集；中性物质、离子、自由基分开表示。缺失模态不自动淘汰。任何新增工具通过注册协议扩充，不改动主架构。

## 能力扩充
发现论文及代码 → 核查来源与许可 → 封装 → 复现 → 目标体系测试 → 审查准入。优先已有 API；Paper2Agent 按需调用，不必将每篇论文变成 Agent。上述所有具体工具仍为候选，未部署。
