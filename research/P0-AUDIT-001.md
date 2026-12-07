# P0 首轮准入核查（2026-12-07）

| 工具 | 官方证据 | 当前状态 / 下一步 |
|---|---|---|
| SciPy | https://scipy.org/faq/ | BSD；本地 1.17.0 NNLS smoke 通过；独立实验待验证 |
| RDKit | https://github.com/rdkit/rdkit | BSD；本地 2025.09.4 SMILES 标准化 smoke 通过；复杂结构测试待补 |
| pyMCR | https://pages.nist.gov/pyMCR/ ; https://github.com/usnistgov/pyMCR ; DOI 10.6028/jres.124.018 | NIST 许可说明允许使用复制修改分发，保留通知；本地未安装；下一轮测试 MCR |
| PubChem | https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest-tutorial ; DOI 10.1093/nar/gky294 | 官方 REST 接口；每秒不超过 5 请求，遵守动态限流和数据来源许可；实际请求未测试 |
| SpecQuant | https://github.com/pnnl/SPECQUANT | 官方仓库有许可证、指南和 zip 分发；交互式工具，未确认可用 Python API；不得假定直接 MCP 化 |

首轮基线仅调用 SciPy NNLS 和 RDKit，避免重复实现成熟算法。NumPy 用于数组。标准谱须提供一致网格和校准条件；拟合系数不等于浓度。人工矩阵用于检查计算链路和残差，不能用于评估真实物质鉴定准确率。

## 下一轮
优先核验 NIST WebBook/Quantitative IR、PNNL、MoNA 的逐条许可和真实参考谱获取方式；验证 pyMCR、SpecQuant；测试非同源真实参考谱、噪声、共线和开放集合未知组分；再连接逆向结构生成和正向谱图模型。引用数量暂不填写（没有统一索引审查）。
