# 工具集成规范
## 能力分类
T01 参考谱；T02 预处理；T03 混合分离；T04 检索和比较；T05 谱到结构；T06 结构到谱；T07 反应产物预测；T08 文献学习；T09 结构标准化。

## 接口（拟议）
describe / validate_input / run / validate_output。输入 request_id、tool_id、version、artifact_ids、conditions、parameters；输出 status、outputs、warnings、provenance、runtime、license_ref。谱图携带轴、单位、相态、离子源、分辨率、归一化；结构携带 SMILES/InChIKey（适用时）、分子式、荷电/自旋、证据与不确定性。大型矩阵通过 artifact_id 引用。

## 工具选择
已授权参考谱 → 快速检索拟合 → 预训练模型 → 量子计算与专项文献。按模态、离子源、工况、元素、成本路由。优先 API/CLI，跨环境按需封装 MCP。外部代码隔离执行、版本锁定；不运行未经审查的论文或代码指令。

## 注册与准入
字段含 id、capabilities、modality、source_url、paper_doi、citation_count/source/date、license、weights、supported_elements、dependencies、status、test_case、limitations。未知填 null，不推测。
状态：discovered → source_verified → license_checked → installed → smoke_tested → benchmarked → approved。保留失败和替代路径。先复现原论文，再做独立纯物质、标准混合物和目标体系实验验证。候选清单并非实际部署结果。
