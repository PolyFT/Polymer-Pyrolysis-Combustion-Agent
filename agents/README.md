# 智能体与工具分工

实际部署范围见[系统架构](../architecture/SYSTEM-ARCHITECTURE.md)。当前由规则调度程序按仪器选择分析方法。8 个常规 MCP 接口与可选的 DeepCPR 接口共用谱图和结构证据。[补充分析](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/blob/feature/qualitative-screening/orchestrator/followup.py)可让 Qwen 根据首轮结果选择一次后续操作，执行范围由程序核验，结构归属仍由谱学证据决定。资源维护任务只负责来源、版本和许可核查，未自动参与样品判断。

## 长期角色设计

以 [registry.json](registry.json) 为机器可读角色定义和默认路线。包括首席智能体、9个专业角色（IR、MS、结构、文献、热解、气相燃烧、凝聚相、烧蚀、阻燃机理），以及全局综合科学研判和按复杂度审查。角色是按需能力而非独立常驻进程。fusion 保留为兼容角色定义，不进入默认任务图；程序直接合并证据。

共同约束：先阅读根 AGENTS.md；只调用与本任务相关的已核验工具；保留原始问题与工况，不臆造未知条件；输出约定 artifact 类型及证据出处，缺失与阻塞显式标明。候选工具不意味着已部署。每个角色的运行时提示、工具适配和真实案例需单独验收。

Chief Agent 负责理解、拆解、规划、重规划及综合回答；专业角色负责本领域证据，不互相替代。assessment 负责全局科学研判及反馈补充任务，见 [SCIENTIFIC-ASSESSMENT.md](SCIENTIFIC-ASSESSMENT.md)。review 独立检查，不以研判结果为既定事实；chief 回答原始问题。工具扩展维护是独立工程任务，不在普通科研问答中自动执行第三方代码。
