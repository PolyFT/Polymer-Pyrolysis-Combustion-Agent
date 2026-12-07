# EI-MS 资源与模型核查（二）—2026-12-07

## 真实实验谱与专项库

1. MassBank 2026.11：https://doi.org/10.5281/zenodo.24082491，2026-11-09 发布，CC BY 4.0，原始包 249795019 bytes，MD5 d82fe03140b1d86f1cddf59577ef5bad。已从固定 GitHub tag 读取 Empa 的苯实验记录（https://massbank.eu/MassBank/RecordDisplay?id=MSBNK-Empa_Air_Pollution-EAP__BENZENE&raw=），blob SHA 018ab5efec98beed10b351694e973d9b11286ce2；声明及实际峰行均为 62，基峰 m/z 78.04651，明确 EI 70 eV、MS_TYPE MS、CC BY。尚未完成 CI 整库统计；源记录核对不同于 Python 导入回归测试。以 automation/massbank_census.py 为入口，固定发行版本、校验包、按显式 EI/MS1 筛选及标准 InChIKey 去重。原始峰不提交公开仓库。
2. NIST Polymer Pyrolysis Search：Erisman 等，2026-06-29 在线发表，DOI 10.1021/acs.est.5c18872；https://pmc.ncbi.nlm.nih.gov/articles/PMC13374098/ 。论文报道 13 种常见聚合物的 168 个热解产物（pyrolyzates）。免费 Windows R-Shiny/AMDIS 程序及库，https://chemdata.nist.gov/dokuwiki/doku.php?id=chemdata:polymersearch ，250 MB。用于聚合物热解特征产物优先排序，而非通用未知化合物库。文件格式与独立复用许可待核实；本地 Q1 优先。
3. Golm 官方站 https://gmd.mpimp-golm.mpg.de/ 可显示、导出 JCAMP-DX 或 MSP 的参考谱；包含已知标准品以及未知谱图标签。不能把标签数直接等同于已鉴定化合物数。批量接口和许可待核查。
4. MoNA https://mona.fiehnlab.ucdavis.edu/downloads/ 支持 MSP/JSON/SDF；实验和计算子集可能重叠；以实际导入后明确 EI、实验来源、结构 ID 和谱图去重计数。
5. PNNL/NIST 定量气相红外数据库论文（2004）：https://www.pnnl.gov/publications/gas-phase-database-quantitative-infrared-spectroscopy 。真实谱文件及许可仍需核查。

## 预测模型

| 模型 | 证据 | 实施边界 |
|---|---|---|
| NEIMS | 2019，10.1021/acscentsci.9b00085；https://github.com/brain-research/deep-molecular-massspec | Apache-2.0 源码，2026-04-19 归档，权重条款及兼容性待查 |
| DeepEI | 10.1021/acs.analchem.0c01450；https://github.com/hcji/DeepEI | README 明示不提供 NIST 训练数据与权重；不能直接开箱运行 |
| CFM-EI | https://cfmid.wishartlab.com/data | 官方明确有 EI 补充数据、预测谱及训练模型，仍须核验模型许可与 CLI |
| ICICLE | 2026-10-30 在线，10.1021/acs.analchem.6c06136；https://github.com/coleygroup/icicle；https://huggingface.co/CRG-MIT/ICICLE | 70 eV 碎片结构约束的谱图预测；模型卡明确要求只向 NIST23 合法许可证持有人分发检查点。权重为 gated，不能作为无商业 NIST 条件的默认模型。训练依赖、许可证需分开处理。 |

ICICLE 论文报告同分子式最多 50 异构体、骨架划分的 top-1 为 43.0%，基线为 32.5%；87.3M PubChem 候选无分子式检索 top-1 为 3.3%，峰质量筛选后 5.3%。这说明预测库规模不等于鉴定置信度。模型卡指向预测库 DOI 10.5281/zenodo.22854374，但直接访问与许可未核实；仅登记为预测库候选，不下载权重、不上传数据。优先可复用实测 EI，再用获得授权的预测谱或公开训练集模型扩大候选。

## 本轮决定
- 固定版本整库统计先行，以可计数、可追溯为目标；不把多库名义规模相加。
- 先做显式 EI/MS1 的严格准入，暂不将未知能量、实验/计算来源不明、无结构 ID 的记录默认为标准品。
- 专项 NIST PPS 免费资源可优先审查，不依赖商业通用 NIST；特殊本地环境不代表已经完成部署。

## 实际整库筛查回填

Actions run 47821411453 已成功，实际产物已下载并核验：[原始统计存档](../benchmarks/massbank-2026.11-census.json)。144,947 条记录中 567 条符合当前严格显式 EI/MS1 及峰数据条件，521 个不同标准 InChIKey，107 条明确 70 eV，6 条最低报告峰 m/z≤15。555 条 CC BY、12 条 CC BY-SA。含 P 11 条、Si 97 条、B 2 条；元素计数不是独立化合物数。源数据库总量及历史文献统计不能替代当前实际筛查结果。当前筛查远不足七八千种已知标准品，后续优先 MoNA、Golm、HMDB 的真实导入与跨库去重，并区分衍生化物；低质量或缺失字段数据独立保存为待审候选，不能计入严格库。苯实测记录导入通过（62 峰）。未做真实独立物质识别与混合谱验证。
