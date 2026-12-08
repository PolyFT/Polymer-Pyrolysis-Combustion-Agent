# PPCA-Agent | 高分子热解与燃烧分析智能体

面向高分子及阻燃材料的热解、燃烧和高温反应过程，集成现有科研工具、谱图库、预训练模型与文献证据，实现实验谱图解析、候选化学结构鉴定及反应机理推理。

## 核心原则

**工具集成优先，而非重复开发。** 能调用现有 API 就不重写软件；能使用预训练模型就不重新训练；优先利用已发表、可复现、可授权的研究成果。仅在仪器适配、多模态证据融合、动态混合谱解析及任务调度方面开展必要开发。

## 总体路线

研究任务与实验数据 → 质谱/红外/材料知识并行分析 → 统一候选结构池 → 实验及预测谱图联合拟合 → 残差驱动的迭代分析 → 热解燃烧反应推理 → 独立证据审查。

支持在线 FTIR–MS、Py-GC/MS、TG-FTIR、TG-MS、TD-MS 等；优先解决气相产物鉴定，不将 EI 碎片离子等同于真实燃烧自由基。

## 项目状态

截至已审查的 [Actions 48009572295](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/48009572295)（2026-12-08 UTC，push）：10 项作业、22 项软件回归测试通过，10 个产物已下载并通过 SHA-256 校验。文献请求限速及分片内延期策略的两项离线回归通过；本轮 64/64 次文献请求成功、无 HTTP 429 或延期，跨分片去重后 1,086 个候选 DOI（679 个有宽松题名信号，不是最终相关性审查），尚未精读。单次成功不证明长期限流已消除。此前 [47980436435](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/47980436435) 首次核实 schedule 触发，尚不能证明稳定的两小时周期。170 条候选资源记录（含子库及别名）不代表已集成工具。MassBank 发行版筛查是资源覆盖统计，不是独立科学性能 Benchmark；MoNA 全库导入、独立性能验证、LLM 意图识别、专业执行器及科学研判运行时仍未完成。详见 [STATE.json](operations/STATE.json)。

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
