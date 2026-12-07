# 实验 EI-MS 万级谱库与预测谱扩充（2026-12-07）

目标：不依赖商业 NIST 建立至少 8,000 个去重、具有来源和条件信息的实验 EI 化合物参考集，优先覆盖热解燃烧小分子。目标不是当前实测入库量。

| 资源 | 来源核实的数量/版本 | 接入与限制 |
|---|---|---|
| Golm GMD | 2024 GCMS-ID 论文报道 >11,000 化合物的 EI-MS 数据 | https://gmd.mpimp-golm.mpg.de/download/ ；核查可下载格式、许可与衍生化 |
| MassBank EU | 同一论文报道约 12,000 化合物有 EI-MS 数据 | https://github.com/MassBank/MassBank-data ；从版本化文本提取明确 EI 记录，实际计数以导入为准 |
| MoNA HMDB 子集 | 当前下载页 7,415 张谱；历史 2019 协议 8,540 张 | https://mona.fiehnlab.ucdavis.edu/downloads ；谱数不等于物质数；与 HMDB/MassBank 重叠 |
| HMDB 实验 GC-MS | 2023-07-01 XML 16.9 MB | https://hmdb.ca/downloads ；免费研究访问，商业复用需许可；XML 适配待完成 |
| BinBase | 文献报道数千种化合物及混合物 | 核查获取和许可，去除未确定结构与衍生化混淆 |
| HREI-MSDB | 329 张高分辨 EI 谱，2026 | https://doi.org/10.6084/m9.figshare.29713460 ；m/z 40–500；适用性与许可待核实 |
| GCMS-ID | 下载页：工业 112,156；HMDB 144,327；植物 252,105；微生物 54,594；环境 183,427 条预测谱/RI 记录 | https://gcms-id.ca/downloads ；独立预测谱池；不同子库可能重叠；API 要联系作者：https://gcms-id.ca/api_access |
| NIST WebBook | >33,000 化合物质谱 | https://webbook.nist.gov/ ；在线可查，不默认允许批量采集或再分发 |
| AIST SDBS | 免费检索 | https://sdbs.db.aist.go.jp/Htmls/faq_eng.html ；官方 FAQ 表明通常不提供数字谱数据，非优先批量接口 |

原始依据：
- GCMS-ID, Nucleic Acids Research (2024): https://academic.oup.com/nar/article/52/W1/W381/7680620
- 2019 开放 EI 谱库构建协议：https://www.protocols.io/view/steps-for-building-an-open-source-ei-ms-mass-spect-eq2ly33rqgx9/v1
- HREI-MSDB: https://pubmed.ncbi.nlm.nih.gov/42690742/

## 计数规范
按完整 InChIKey、离子源、谱图出处、数据类型去重并保留复测谱；不能从名称直接推断结构，无法规范化的记录单独列出；衍生化分子与母体分开；预测谱、实验谱、MS/MS、EI 分开。优先以实验 EI 唯一化合物数为验收指标；逐库记录总记录、明确 EI、真实实测、结构可解析、许可核查、重复、最终入库及阻燃元素覆盖。任何数据库尚未下载和解析时只报告来源规模，不报告本地入库规模。
