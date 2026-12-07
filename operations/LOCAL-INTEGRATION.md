# 本地工具部署队列

云端 Actions 不承担所有模型和计算任务。GPU、量子化学、商业可选软件、复杂依赖均保留本地部署路线。默认开放数据库优先，不要求购买 NIST。

| 队列 | 优先工具 | 环境与验收 |
|---|---|---|
| Q1 EI 开放谱库 | MassBank、MoNA GC-MS、Golm、BinBase | 逐库检查来源许可；保留 EI、实验/预测、衍生化、能量及物质 ID；不重复计数 |
| Q2 红外气相库 | PNNL、HITRAN/HITEMP、ExoMol、公开 WebBook | 区分实验吸收谱与谱线，记录温压与分辨率；本地引用原文件 |
| Q3 分析算法 | SciPy、pyMCR、matchms、SpectroChemPy、SpecQuant | 独立环境，已知混合物、共线、噪声及未知组分测试 |
| Q4 正向模型 | RASSP、NEIMS、Chemprop-IR、RADIS、CFM-EI | 固定版本与权重；测试气相、EI、含 P/N/Si/B 适用域 |
| Q5 逆向模型 | SpecTUS、MASSISTANT、IR-Agent、IBM MultimodalAnalytical | 分别核验代码/权重；许可不满足时优先开放替代；不将 MS/MS 当作 EI |
| Q6 反应与量子 | Cantera、RMG、KinBot、QCxMS、xTB、Psi4、ORCA（可选） | CPU/GPU/HPC；验证具体元素和反应域 |
| Q7 科学智能体 | Paper2Agent、ChemCrow 方法 | 本地 LLM/API 可选，工具调用与证据追溯；不将密钥上传 |

本地安装不能由当前 ChatGPT 连接直接执行。先审查来源、锁版本、隔离环境，再在本地运行。公开仓库不注册带有私有科研数据或密钥的 self-hosted runner；如确需自动化本地执行，使用独立私有执行仓库，按需同步经审查的代码及公开指标。不要把未验证第三方代码交给有私有数据访问权的环境。

## 本地数据导入
运行 `python integrations/open_spectra.py massbank /path/to/records /path/to/local_data/massbank-ei.jsonl` 或 `python integrations/open_spectra.py msp /path/to/mona.msp /path/to/local_data/mona-ei.jsonl`。仅导入明确标为 EI 的记录，保留原始元数据与源路径，不自动将下载许可视为再分发许可。输出留在本地。


## MassBank 固定版本实测筛查
- 下载源：https://doi.org/10.5281/zenodo.24082491 （2026.11）。先核对大小及 MD5，不能仅凭文件名。
- 运行 `python -m pip install -r requirements-baseline.txt` 后，`python automation/massbank_census.py --archive /path/to/MassBank-data-2026.11.zip` 可输出整库统计；也可使用 `--download` 从官方源下载。该命令先做线上苯谱样本检查，需要网络。
- 如需生成本地逐条缓存，先创建 local_data 目录，在命令中加 `--local-output local_data/massbank-2026.11-ei.jsonl`。原始记录和逐条缓存禁止提交，保留 DOI、原文件校验值及结构身份。此步骤的筛查对象是明确 EI/MS1 的记录，并不意味着全部为独立标准品；许可、实验/预测来源须继续审查。
- 将免费 NIST PPS（13 种聚合物、168 个热解产物，论文 DOI 10.1021/acs.est.5c18872）纳入 Q1 专项热解先验；Windows/R/AMDIS 本地验证。
- ICICLE、NEIMS、CFM-EI 进入 Q4 但先审查权重许可；ICICLE 权重模型卡明确仅向 NIST23 合法许可证持有者分发，DeepEI 官方源码不提供预训练权重，均不作为默认无授权运行链路。ICICLE 的 87.3M 预测谱另行核查许可，不计入实测库。
