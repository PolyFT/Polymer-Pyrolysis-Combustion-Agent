# 逸出气体定性解析 · 第一版

第一版只回答两个问题。哪些候选化合物得到现有信号支持？其余信号为什么无法归属？

## 一、当前执行架构

```mermaid
flowchart TD
    A["样品、测试条件和文件"] --> B["主控检查输入与参考谱"]
    B --> C["Py-GC/MS 提取峰顶谱"]
    B --> D["TG-FTIR 提取吸收带"]
    B --> E["TG-MS 提取离子流"]
    C --> F["EI 余弦与加权点积"]
    D --> G["红外相关检索"]
    D --> H["固定参考谱混合拟合"]
    E --> H
    F --> I["核对候选身份与元素来源"]
    G --> I
    H --> I
    I --> J{"证据是否足够列为候选"}
    J -->|"足够"| K["候选物、信号与出处"]
    J -->|"不足"| L["保留备选和未归属原因"]
    K --> M["汇总报告"]
    L --> M
```

[主控](../orchestrator/analyze.py) 读取任务文件，[数据接口](../integrations/acquisition.py) 检查仪器格式，[定性分析](../integrations/qualitative.py) 依据实测通道进行筛查，[论文方法](../integrations/paper_methods.py) 和 [MCP 服务](../orchestrator/paper_mcp.py) 共用数值实现。输入单个文件只走相应分支。

化学结构核对目前限于候选 ID、名称、分子式、可选 InChIKey 和元素来源。相同 ID 对应的身份字段冲突时拒绝汇总。元素来源疑问保留待核查。没有借助材料先验移除库外信号。

## 二、论文方法如何进入主流程

借鉴 [Paper2Agent](https://arxiv.org/abs/2509.06917) 的做法，按独立功能提供工具。每篇文献可以提供多个功能，同一个功能也可以比较不同文献的算法。新方法在核查论文、代码、许可证、依赖版本和适用域后，先通过单项测试，再用完整任务验证下游能否读取输出。工具发现、软件测试和独立科学验证分别记录。

| MCP 工具 | 方法及实现边界 | 输入与结果 |
|---|---|---|
| `ei_weighted` | [Stein 和 Scott，1994](https://doi.org/10.1016/1044-0305%2894%2987009-8) 的加权点积部分，按[公开公式](https://rformassspectrometry.github.io/MsCoreUtils/reference/distance.html)实现。标称 m/z 的三次方乘强度的 0.6 次方，归一化点积取平方。未复现完整商业检索程序 | 指定 GC 记录与扫描序号，输出前五条库谱得分 |
| `ftir_correlation` | [Morozov 等，2015](https://doi.org/10.18287/0134-2452-2015-39-4-614-621) 使用的 Pearson 相关检索，按公式实现。未移用原文的概率或阈值 | 指定 TG-FTIR 记录与扫描序号。常量谱返回无效，混合谱分数仅作参考 |
| `tg_nnls` | [Camp，2019](https://doi.org/10.6028/jres.124.018) 的 [pyMCR 原仓库回归器](https://github.com/usnistgov/pyMCR/blob/ad49381573c27a1e3502589f62f1817c988dcb13/pymcr/regressors.py)。使用 NNLS 固定参考谱回归，未运行完整交替优化 | 指定 TG 记录和候选 ID，返回信号峰温与相对残差。没有安装 pyMCR 时标明 SciPy 替代路径，Actions 验收要求实际使用 pyMCR |
| `screen_case` | 调用完整流程，按仪器类型选择上述方法，执行证据检查 | 返回报告、扫描序号、候选索引和复核状态 |

**读数原则。** 同一测量的两种算法共享数据来源。余弦和加权检索首选冲突时，程序保留两份排序并标记未归属。多组分红外谱整体相关性可能偏向主组分，因此多组分拟合不要求每个组分都排在第一。TG-MS 不套用孤立 GC 峰的单谱鉴定。只有同一候选标识经过身份核对才汇总展示，各方法的原始分数、时间和温度分别保留。未做跨仪器滞后校正或置信度标定。

## 三、GitHub Actions 功能验证

[工作流](../.github/workflows/qualitative.yml) 在临时 Linux 运行器中安装锁定的依赖，启动 MCP 服务并通过标准输入输出调用四个工具。服务只读启动时指定的样品，客户端无法传入任意文件路径。接着执行三条完整流程，把模拟输入重新读入，逐字节核对报告、数据表和 JSON。结果写入 Summary，不占用上传产物或依赖缓存配额。

当前 [模拟报告](../cases/qualitative-demo.md) 使用 A、B 和一个库外信号。已知组分和参考谱来自同一模拟器。它适合检查代码、数据传递与拒识逻辑，无法用来估算真实样品准确率。运行器结束后服务关闭。开发分支的自动触发依赖代码变更，网页手动启动通常需要工作流先进入默认分支。

### 复现接口

以下命令供查看工作流或复现故障使用。用户无需进行本地部署。

```bash
python -m orchestrator.analyze --demo --out local_data/demo
python -m orchestrator.analyze --case local_data/demo/inputs/case.json --out local_data/replay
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

## 四、运行证据

2026 年 12 月 16 日，[GitHub Actions 运行记录 49757638301](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49757638301) 对应[代码提交 088a838](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/commit/088a83815cf0d8f08655a70b5ea84306ad6f80e8)。44 项测试通过，无跳过。运行器使用 Python 3.12、NumPy 2.3.5、SciPy 1.17.0、MCP 1.29.0 和 pyMCR 0.5.1。四个工具完成调用，错误仪器、越界扫描和未知记录受到拦截，三种模拟输入均保留库外信号。三份输出复算一致，上传的构建产物为 0。

尚未验证独立实测样品的结构鉴定性能。没有接入厂商专有格式、全量参考库、独立科学复核和大语言模型自主规划。
