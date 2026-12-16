# 逸出气体定性解析 · 第一版

第一版只回答两个问题。哪些候选化合物得到现有信号支持？其余信号为什么无法归属？

## 一、当前执行架构

[系统架构与工具关系图](SYSTEM-ARCHITECTURE.md)展示常规接口与可选模型之间的数据传递。这里说明调用时的输入、输出和验证方法。

[主控](../orchestrator/analyze.py) 读取任务文件，[数据接口](../integrations/acquisition.py) 检查仪器格式，[定性分析](../integrations/qualitative.py) 依据实测通道进行筛查，[论文方法](../integrations/paper_methods.py) 和 [MCP 服务](../orchestrator/paper_mcp.py) 共用数值实现。输入单个文件只走相应分支。

化学结构核对目前限于候选 ID、名称、分子式、可选 CID、InChI、InChIKey 和元素来源。相同 ID 对应的身份字段冲突时拒绝汇总。元素来源疑问保留待核查。没有借助材料先验移除库外信号。

## 二、论文方法如何进入主流程

借鉴 [Paper2Agent](https://arxiv.org/abs/2509.06917) 的做法，按独立功能提供工具。每篇文献可以提供多个功能，同一个功能也可以比较不同文献的算法。新方法在核查论文、代码、许可证、依赖版本和适用域后，先通过单项测试，再用完整任务验证下游能否读取输出。工具发现、软件测试和独立科学验证分别记录。

| MCP 工具 | 方法及实现边界 | 输入与结果 |
|---|---|---|
| `gc_ion_apices` | [PyMS 论文](https://doi.org/10.1186/1471-2105-13-115)及 [PyMassSpec 2.7.0.post1](https://github.com/PyMassSpec/PyMassSpec/tree/v2.7.0.post1) 的 Biller–Biemann 离子极大值矩阵 | 指定 GC 记录，使用五帧窗口，不合并相邻扫描，重新检索峰顶离子谱。弱峰及肩峰仍需复核 |
| `gc_resolve_segment` | [DeepCPR 论文](https://doi.org/10.1021/acs.analchem.6c04440)的[官方 ONNX 轮廓模型](https://github.com/YuChuanxiu/DeepCPR/releases/tag/v1.2.0)，后接固定轮廓 NNLS 和 EI 检索 | 预绑定模型，传入 GC 记录及从 0 开始的半开区间，5 至 128 帧，等时间间隔，标称 m/z 1 至 800。限制见下文 |
| `ei_weighted` | [Stein 和 Scott，1994](https://doi.org/10.1016/1044-0305%2894%2987009-8) 的加权点积部分，按[公开公式](https://rformassspectrometry.github.io/MsCoreUtils/reference/distance.html)实现。标称 m/z 的三次方乘强度的 0.6 次方，归一化点积取平方。未复现完整商业检索程序 | 指定 GC 记录与扫描序号，输出前五条库谱得分 |
| `ftir_correlation` | [Morozov 等，2015](https://doi.org/10.18287/0134-2452-2015-39-4-614-621) 使用的 Pearson 相关检索，按公式实现。未移用原文的概率或阈值 | 指定 TG-FTIR 记录与扫描序号。常量谱返回无效，混合谱分数仅作参考 |
| `tg_nnls` | [Camp，2019](https://doi.org/10.6028/jres.124.018) 的 [pyMCR 原仓库回归器](https://github.com/usnistgov/pyMCR/blob/ad49381573c27a1e3502589f62f1817c988dcb13/pymcr/regressors.py)。使用 NNLS 固定参考谱回归，未运行完整交替优化 | 指定 TG 记录和候选 ID，返回信号峰温与相对残差。没有安装 pyMCR 时标明 SciPy 替代路径，Actions 验收要求实际使用 pyMCR |
| `screen_case` | 调用完整流程，按仪器类型选择上述方法，执行证据检查 | 返回报告、扫描序号、候选索引和复核状态 |

**读数原则。** 同一测量的两种算法共享数据来源。余弦和加权检索首选冲突时，程序保留两份排序并标记未归属。多组分红外谱整体相关性可能偏向主组分，因此多组分拟合不要求每个组分都排在第一。TG-MS 不套用孤立 GC 峰的单谱鉴定。只有同一候选标识经过身份核对才汇总展示，各方法的原始分数、时间和温度分别保留。未做跨仪器滞后校正或置信度标定。

<a id="catalog"></a>

## 参考库与实验数据分开管理

样品文件只需要提供测试数据、采集条件和来源。运行时由主控绑定一个版本固定的参考库，样品无需附带候选物质名称。参考库按来源保存版本、原记录标识、许可和采集信息。库文件与样品文件分别计算哈希。换库后必须重新生成查询结果。

| 工具 | 输入 | 可回答的问题 |
|---|---|---|
| `search_references` | run_id 与从 0 开始的 scan | 当前扫描有哪些相容谱，哪些支持候选，哪些信号未归属？ |
| `lookup_compounds` | field 和 value | 在当前快照中，通过名称、分子式、SMILES、InChIKey、CID、记录号或候选 ID 精确检索。分子式相同的多个候选全部保留，SMILES 按字符串匹配。 |
| `get_retention_index` | candidate_id，可选 column、temp_c、index_type | 从已有谱库元数据读取保留指数。仅在三项明确且完全相同时标记条件匹配。未把保留时间换算为指数，未用其自动确认结构。 |

### 按一次运行核查调用关系

1. 调用 `screen_case`，保留返回的 `snapshot`、记录 ID 和 `scans`。主控在内部调用共享计算函数完成整案分析。单项复查应使用同一快照。
2. 对每个扫描调用 `search_references`。按返回的 `paper_search.method` 选择 `ei_weighted` 或 `ftir_correlation`，检查单项排序与整案一致。无对应方法的扫描跳过此步。
3. 仅对状态为 `candidate` 的命中提取候选 ID。将它交给 `lookup_compounds`，按 MS 或 IR 对照原记录号。Py-GC/MS 再调用 `get_retention_index`，传入该次采集的 `chromatography.column`、`temperature_c` 和 `index_type`。缺少条件或不相容时不使用指数数值。
4. 对每次 TG 采集汇总其自身的候选 ID，调用 `tg_nnls`，检查整案 `fits` 中的候选集合和相对残差。结果通过 `evidence[run_id][candidate_id]` 追溯到实际参考谱。未归属扫描保留在事件列表，不写入命中表。

[客户端回归测试](../tests/test_paper_methods.py)通过标准输入输出执行上述复查。[证据测试](../tests/test_catalog.py)分别检查模态、参考库缺项、色谱条件不符及结构标识冲突。PubChem 在参考库准备阶段核对结构，分析阶段读取核对结果。

### 公开数据的获取与限制

[公开参考库导入器](../cases/public_catalog.py) 按[固定清单](../cases/empa-2026.11.json)下载 [MassBank 2026.11 Empa](https://github.com/MassBank/MassBank-data/tree/2026.11/Empa_Air_Pollution) 的 27 条 CC BY 记录，校验 SHA-256、记录号、EI MS1、能量、峰数和采集条件。作者信息随每条记录保留。谱图只在作业临时目录中处理。只向 [PubChem PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) 发送这 27 个公开 CID，核对分子式和标准 InChI。接口未响应时保留“未核对”状态，若结构冲突则中止生成参考库。按 CID 核对结构没有提供新的实测谱证据。

**适用范围。** 同一条公开谱作为查询谱和库谱的回查只能验证程序。它不能评估新样品的鉴定准确率。公开实测库和模拟库须分开，尚未接入完整的实测气相红外谱库。TG 仍适用于小候选集合，超过 24 个重叠参考谱保留未归属。各模态内候选 ID 唯一，跨模态同一 ID 的结构身份需预先核对。当前每次使用一个完整快照，不支持在不同站点无限制地实时搜索。

### 气相红外实测谱的处理范围

[DLR 水蒸气数据](https://doi.org/10.5281/zenodo.14756766)由 Christian Röske、Manfred Birk 和 Georg Wagner 提供，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。[导入器](../cases/dlr_water.py)只选第 10 和 11 次采集及相应工况文件。两次均为 294.2 K，水蒸气分压分别为 15.34 和 20.05 mbar，光程分别为 40.1785 和 14.5677 m。首次整包下载超时后改用 HTTP 分段读取，按文件逐一检查 ZIP CRC 和 SHA-256。整包 MD5 只在完整下载时核验。

[实测谱对照](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49830213953)采用 1350–1900 cm⁻¹ 区间，最近波数偏差上限 0.00048 cm⁻¹。两谱均满足 0.05 < T ≤ 1 时才换算为 −log₁₀(T)，丢弃重复配对。保留 479085 对，排除 105005 对，调用现有 `ftir_correlation` 得到 Pearson r = 0.99656。结果只描述该波段经过筛选的两条水蒸气谱的相似程度。压力和光程存在差异，不能用于组分定量或证明其他气体不存在。未将其混入 TG-FTIR 默认参考库。

### 复用参考库

参考库为 JSON 文件，schema 取 `ppca.references.1`，scope 与样品一致，release 标记版本，records 保存参考谱。使用 `--catalog` 时拒绝同时提供非空的样品内 references。旧的样品内清单仍可单独使用。

```bash
python -m cases.public_catalog --out local_data/empa/catalog.json
python -m orchestrator.analyze --case local_data/public/case.json --catalog local_data/empa/catalog.json --out local_data/results
```

第二条命令用于另行准备的授权公开样品，示例路径不随仓库提供。默认 Actions 运行不需要用户数据。

## 三、GitHub Actions 功能验证

[工作流](../.github/workflows/qualitative.yml) 在临时 Linux 运行器中安装锁定的依赖，启动 MCP 服务并通过标准输入输出调用 8 个常规工具，再单独绑定权重验证第 9 个工具。服务只读启动时指定的样品，客户端无法传入任意文件路径。接着执行三条完整流程，把模拟输入重新读入，逐字节核对报告、数据表和 JSON。结果写入 Summary，不占用上传产物或依赖缓存配额。

当前 [模拟报告](../cases/qualitative-demo.md) 使用 A、B 和一个库外信号。已知组分和参考谱来自同一模拟器。它适合检查代码、数据传递与拒识逻辑，无法用来估算真实样品准确率。运行器结束后服务关闭。开发分支的自动触发依赖代码变更，网页手动启动通常需要工作流先进入默认分支。

### 复现接口

以下命令供查看工作流或复现故障使用。用户无需进行本地部署。

```bash
python -m orchestrator.analyze --demo --out local_data/demo
python -m orchestrator.analyze --case local_data/demo/inputs/case.json --catalog local_data/demo/inputs/catalog.json --out local_data/replay
python -m orchestrator.paper_mcp --demo
```

每次使用新的输出目录。演示保留输入和任务文件。report.md 给出逐峰结果，report.json 保留条件、参数、哈希、匹配分数、排除原因、不同解释与残差，profiles.csv 保存总信号及可拟合的 TG 候选信号曲线。没有参考谱时仍报告检测到的峰。输入、结果和本地参考谱留在 local_data 下。

### 数据接口

- 每个任务仅对应一个样品。以演示生成的 case.json 为模板，runs 可仅含一条记录。仅处理 synthetic 或已获许可的 authorized_public 数据。许可、来源与参考谱身份由数据准备者核查。代码检查声明，不验证授权真实性。
- CSV 为 UTF-8 逗号分隔，升序时间或温度，至少五帧。首列 rt_min 加 mz_31 等列表示 Py-GC/MS，temp_c 加 mz_31 等列表示 TG-MS，temp_c 加 wn_1080 等列表示 TG-FTIR。另支持 NRC 温度导出及未缩放、无填充值、时间单位为秒或分钟的 ANDI-MS 质心 CDF 子集。仅支持已校准的 EI MS1 标称质量与气相红外吸光度。未适配厂商专有二进制格式。
- blank_frames 为开头已确认的空白帧数，默认 0。min_signal 是扣除空白后的逐通道噪声阈值，须按数据单位指定。负值截零。未自动校正基线漂移、传输延迟或饱和。TG 相邻两帧以内同一归属、特征与标志的重复峰顶合并，保留扫描索引。
- 参考谱以 profile 的坐标和信号对输入。红外要求升序密集谱覆盖观测区间，MS 在所采集的标称质量通道投影。不同模态使用相同 id 时必须指向同一化学实体并预先核对，name 和 formula 一致。可选 elements 应包含气氛与配方可能引入的元素。
- 公开实测参考谱需 origin 为 measured、reviewed 为 true，并提供不同于本次采集的 acquisition、source 和 license。EI 可用相对路径 file 和 record_id 代替 profile，读取 MSP、单条 MassBank TXT 或 open_spectra 生成的 JSONL。核对原记录能量、身份、来源及许可后方可声明 reviewed。IR 使用 signal=absorbance、resolution_cm1 和 cell_temp_c，MS 使用 ionization=EI、ms_level=1 和 energy_ev。可在参考记录的 requires 中指定其他需逐项相等的工况。未声明的条件无法自动验证。
- 仅用于小规模候选库。TG 同时命中超过 24 条重叠参考谱、参考谱近共线、有效特征少于两处或拟合残差较大时保留未归属。阈值见代码 LIMITS，尚未用独立样品标定。首尾不完整峰和复杂共洗脱需另行审查。

### 补充分析与色谱轮廓

```bash
python -m orchestrator.followup --demo --model /path/to/qwen.gguf --out local_data/decision
python -m orchestrator.paper_mcp --demo --deepcpr /path/to/DeepCPR.onnx
```

[权重与版本](../resources/DOWNLOAD-MANIFEST.json)只在运行器临时目录使用。第一条命令也可以把 `--demo` 换成 `--case`、`--catalog` 和可选的 `--expanded` 所指定的文件。Qwen 仅根据三个计数选择一次操作。只有新增工况相容的参考谱且存在未匹配或高残差峰才允许扩库。仅有疑似共洗脱的 GC 记录可进入离子峰复核。无可行操作时跳过模型，非法响应保留未知，权重校验失败则终止。输出 initial、final 两份报告与 decision.json。离子峰复核只写入诊断记录。

第二条命令提供可选的片段复核接口。主机预先绑定权重，客户端仅选择扫描范围。沿用本项目的扣空白和逐通道去噪，按作者的整数质量偏移与居中方式输入模型。截回原扫描区间后，保留最大响应超过 0.003 的轮廓。近共线时停止，其他情况沿时间维度对各 m/z 进行非负回归。估算谱送入同一 EI 检索，保留残差及各轮廓，不写入正式候选表。未启用 DeepCS 自动分段、作者的 airPLS 及完整迭代解卷积。估算谱不可作为独立参考谱。

## 四、运行证据

[本轮 Actions](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49828906546) 对应 [e34c992d](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/commit/e34c992d42ca17872b9735a4c3157fc30191c9d9)。61 项回归测试通过。另通过 MCP 传入模拟 GC 第 5 至 70 帧，DeepCPR 输出 5 条轮廓，经 pyMCR 回归得到相对残差 0.01816，各估算谱首选 ID 去重后为 A、B。该数值只表示该片段的重构误差。独立的 Qwen 作业选择扩库，补回 A，三个末峰仍为未归属。27 条 Empa 参考谱通过来源校验和 PubChem 结构核对，26 条库内回查命中。四氟化碳在当前阈值下强特征不足。

### 历次验证

[七工具串联复核](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49826243227) 对应 [df7f599e](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/commit/df7f599e11722411d3e1901918419a47bdde2f34)。53 项测试通过。客户端使用上游返回的候选集合完成结构和色谱核查、TG 复算与报告比对。模拟数据三种输出逐字节复现。九条 MassBank 谱库记录回查命中，九条 PubChem 核对一致，未上传构建产物。现有测试未覆盖独立未知样品的鉴定性能。

[七工具验收](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49762214237) 对应 [代码版本 106764e9](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/commit/106764e925d5f9c22794ad0cc88c6b3312e8e383)。50 项测试通过。模拟库为每种谱提供 A、B 和干扰项 D，样品文件没有候选名单。三条流程均找到 A、B 并保留库外信号。另测删除 A 后首个 GC 峰是否回到未归属。九份 MassBank 原件哈希通过，九条库内回查命中，PubChem 结构核对成功 9/9。

2026 年 12 月 16 日，[GitHub Actions 运行记录 49757638301](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49757638301) 对应[代码提交 088a838](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/commit/088a83815cf0d8f08655a70b5ea84306ad6f80e8)。44 项测试通过，无跳过。运行器使用 Python 3.12、NumPy 2.3.5、SciPy 1.17.0、MCP 1.29.0 和 pyMCR 0.5.1。四个工具完成调用，错误仪器、越界扫描和未知记录受到拦截，三种模拟输入均保留库外信号。三份输出复算一致，上传的构建产物为 0。

尚未验证独立实测样品的结构鉴定性能。没有接入厂商专有格式、全量参考库、独立科学复核和开放式多轮自主规划。
