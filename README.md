# PPCA · 高分子热解与燃烧逸出气体定性解析

输入一份或多份 Py-GC/MS、TG-FTIR、TG-MS 数据，输出候选物质、支持信号、备选解释和未归属原因。单份数据可独立解析。

**[查看 GitHub Actions 验证](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49762214237)** · [阅读模拟报告](cases/qualitative-demo.md) · [查看运行架构与接口](architecture/QUALITATIVE-RUNTIME.md)

## 第一版的工作方式

一个主控按数据类型选择方法。质谱和红外工具计算匹配与残差，结构核对环节检查预先登记的候选身份和元素来源。规则检查候选冲突、工况相容性和证据缺口，最后汇总报告。目前不做浓度、反应机理或未知结构从头推断。

| 输入 | 可调用方法 | 如何判断 |
|---|---|---|
| Py-GC/MS | 总离子流提峰、峰顶谱余弦与 EI 加权点积 | 两种排序冲突时保留未归属和备选 |
| TG-FTIR | 气相红外吸收带、Pearson 相关、固定参考谱拟合 | 单组分比较排序，混合谱检查各组分特征和残差 |
| TG-MS | 多离子流联合拟合 | 检查共享通道、近共线参考谱和未解释信号 |

主控按任务绑定一份可复用的参考库，样品文件可以完全不含候选名单。`search_references` 检索相容的 EI 或气相红外谱，`lookup_compounds` 查结构与来源，`get_retention_index` 查保留指数与实验条件。三个方法工具 `ei_weighted`、`ftir_correlation`、`tg_nnls` 和完整流程 `screen_case` 继续共用同一组计算函数。

[数据库接口与限制](architecture/QUALITATIVE-RUNTIME.md#catalog) · [MassBank 固定样本清单](cases/empa-2026.11.json) · [PubChem 核对程序](cases/public_catalog.py)

当前可执行的是规则调度和结构化证据核对，大模型自主推理和独立科学复核尚未部署。

## 在 GitHub Actions 中看结果

打开最近一次成功运行的 Summary。专用工作流在同一作业内生成模拟输入、调用七个 MCP 工具、核对三个输出文件，并单独检查九条公开 EI 记录。报告显示在运行摘要里，不上传构建产物，不保存依赖缓存。测试使用临时进程，任务结束时关闭。运行日志和摘要对仓库读者可见，不得写入未公开实验数据。

本分支只在相关代码改动时运行定性筛查，不增加定时任务。原有资源维护工作流单独保留。以下历史资料介绍更广的科研规划及工具清单，不代表当前版本已经提供这些能力。

## 主分支既有项目状态

以 [STATE.json](operations/STATE.json) 的 `current_ci_evidence_pointer` 定位最新已核查的开放资源集成 CI；详细验收保留在对应历史记录。独立 MassBank census 的 `last_actions_run` 不代表最新开放资源集成运行。最新已审查的 [Actions 49656232762](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49656232762) 为 2026-12-15 21:50 UTC 的定时运行；10 项作业、27 项软件回归测试和 10 个产物完整性验证通过。与上次已核查定时运行 [49444357741](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49444357741) 间隔 19 小时 41 分 33 秒。检出提交及产物验证见状态文件；此为软件回归和运行证据，不是状态文档更新后 main 的重新测试或独立科学性能验证。资源可访问性、候选文献、真实数据导入、工具准入和独立科学性能分别记录。完整运行时验收仍未完成，两小时定时周期尚未稳定验证。现阶段只使用公开且授权的数据，用户自有实验数据不属于验证依赖。

## 项目入口

- [AGENTS.md](AGENTS.md)：项目执行规则
- [系统架构](architecture/SYSTEM-ARCHITECTURE.md)
- [分析流程](architecture/ANALYSIS-WORKFLOW.md)
- [顶层控制与简洁性规范](architecture/TOP-LEVEL-CONTROL.md)
- [开放任务编排](architecture/TASK-ORCHESTRATION.md)
- [综合科学研判](architecture/SCIENTIFIC-ASSESSMENT.md)
- [专业角色注册](agents/registry.json)
- [本地下载清单](resources/DOWNLOAD-MANIFEST.json)
- [工具集成与准入](architecture/TOOL-INTEGRATION.md)
- [调研与来源索引](research/SOURCES.md)
- [实施路线](ROADMAP.md)
- [状态](operations/STATE.json)
- [本地部署队列](operations/LOCAL-INTEGRATION.md)
- [开放 EI 资源核查](research/EI-RESOURCE-AUDIT-002.md)
- [Actions](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions)：自动资源核查、文献候选检索、回归测试和 MassBank 发行版筛查

本仓库为公开科研项目。仅提交可公开的代码、架构和来源索引；未公开的实验谱图、配方及其他科研资产保存在独立私有环境。未经许可不得上传商业谱库、受限模型权重或第三方论文全文。第三方工具保持原许可证；项目初始化不意味着授予任何第三方许可。
