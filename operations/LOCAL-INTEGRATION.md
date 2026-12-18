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

## MoNA MSP 元数据审查（2026-12-07）
公开样本 [GCMS000029](https://mona.fiehnlab.ucdavis.edu/spectra/display/GCMS000029) 的 comments 含明确实验 EI 标签；[matchms 的 MoNA MSP 测试文件](https://github.com/matchms/matchms/blob/master/tests/testdata/MoNA-export-GC-MS-first10.msp)（blob ae465de850d07bed9c33f6fdf2b5971d15f63ee6）将电离方式、MS 级别、记录 ID、许可写入带引号的 Comments 键值对。部分记录为 CC BY-NC-SA，不能假定所有 MoNA 数据均可自由再分发。仅查看元数据和文件格式，未将第三方谱图写入仓库。MSP 适配器现识别限定字段并排除矛盾 MS 级别、峰数不全的记录；experimental_reported/predicted_reported/unreviewed 是来源标签而非标准物质认证。实际全库导入、分组统计、衍生化和跨库去重待完成。Golm 样本中的 METB InChIKey 为母体身份而不一定是实际检测的 TMS 衍生物，不能直接将其用作去重键。

2026-12-07 复核：Actions [47832569229](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/47832569229) 共18个回归测试通过、10个产物已审查；其中 MoNA 引号 Comments 解析和峰数校验用合成数据测试通过，不是实际谱库导入。公共测试文件的元数据已复核，但本轮本地网络无法解析下载域名，未运行真实样本。新增 CI 电离方式冲突及全零信号的拒收规则，新增合成回归待 CI；不增加库规模计数。后续仅在民用、授权数据上验证真实案例及既有公开测试协议。

## 实测 TG–FTIR 输入检查（2026-12-09）

使用 [NRC 固定数据记录](https://doi.org/10.4224/40003458) 中的 PE、PET 两个原始成员分别实跑本地入口：

```sh
python -m integrations.tgftir_preflight /path/to/observed.csv --reference /path/to/reference.csv
python -m unittest discover -s tests
```

两个成员均为 260 帧，每帧 1,660 个波数点（800.3385–3999.7638 cm⁻¹），文件首列为记录温度，不是时间轴。通过成员 CRC 和 SHA-256 核对，不宣称已核验整个下载档案。原始谱及任何截取数组不入仓。按源协议使用公开数据，保留来源许可证。

实测执行分别在缺参考谱、同一采集自比、相同导出波数但没有对应组分真值和工况契约三种情形停止；另用改动单一波数点的受控软件用例核验不兼容网格。26 项本地回归通过（原有 24 项、新增 2 项）。这些结果证明入口能识别不具备匹配条件的输入，**不是化学组分识别验收**。PE／PET 指进料；520 帧不能等价成 520 个独立试件，也不能直接提供混合气真值。后续以独立、带标签、可比工况的实测谱进入识别评估；已知组分的实测混合气单独核验。

## 实测固体混合谱辅助基线（不属于 TG–FTIR 气体验收）

Zachary Holt 的 [NIR/SWIR Spectral Library of Plastic-Substrate Mixtures v2](https://doi.org/10.5281/zenodo.14419753)，CC BY 4.0。用户自行取原版 `__Mean_Spectra_Reflectance.csv`，原数据不进入仓库。

```sh
python -m integrations.holt_presence_baseline /path/to/__Mean_Spectra_Reflectance.csv
```

固定反射光谱一阶差分、Pearson 最近邻 1NN，依次整组留出六种基底；排除六个独立纯塑料参考，不把重复光谱帧当独立样品。同一来源共 222 个留出条件均值（216 有塑料、6 无塑料），独立实物批次数未知。没有训练和留出间的完全重复谱，也没有调参。1NN 查出 204/216 个有塑料条件，却把 5/6 个空白误报为有塑料。平衡准确率 **55.56%**，恒报多数类为 50.00%；阴性仅六个，不宜据此主张稳定提升。这是在固体近红外测“有没有塑料”，不评估类型、浓度、气相分子或热解混合物。入口使用固定数据 SHA-256，实际做过同大小改动拒收测试，只输出汇总。

下一步优先复用同领域公开标签。[NRC 原研究](https://doi.org/10.4224/40003458)讨论的添加已知塑料组分的样品可以另核，但需拿到原始测试成员及单独的样品组成标签，且不得拿进料组成代替气相产物标签。检验热解气体识别仍要独立成分确证、可比参考谱和可复现评价。

## 2026-12-09 Evening public-case validation: solid FTIR input only

**Source.** [Villegas Camacho et al., Data in Brief](https://doi.org/10.1016/j.dib.2024.110612); [the original Zenodo file version](https://doi.org/10.5281/zenodo.10736650), CC BY 4.0. The later [documentation record](https://zenodo.org/records/11176740) supplies the dataset description and calibration certificate; it does not expose the original spectral ZIP directly. For the local run only, the C8 CSV member was fetched by public byte ranges and its ZIP CRC-32, byte count and SHA-256 were checked. This is not a whole-archive checksum claim. The open metadata says 1,884 coordinates, whereas the pinned CSV contains 1,869 common monotone coordinates per row. Use the observed axis for this file; do not fabricate the gap.

**Source audit.** The 3,000 reported row/sample IDs are unique, but 1,218 rows fall into 608 groups with byte-equivalent numeric spectra. Of those groups, 495 span different ordinal blocks. No group mixed polymer labels. All rows belonging to exact duplicate groups were withheld, leaving 1,782 spectra. These are identifiers in a single public dataset, not independently sourced batches or instruments.

**Executed baseline.** Six solid polymer labels, five contiguous held-out ordinal blocks shared across classes. Learn one normalized average of first-difference spectra per class from each training split, then score by cosine similarity; no tuning. 1,632/1,782 correct (91.58% accuracy; 86.66% balanced accuracy); a majority-label control achieved 27.95% accuracy and 16.67% balanced accuracy. PS had the lowest recall (48/98, 48.98%; 50 confused with PP). Removing duplicates changed the class sizes sharply; overall accuracy is not a universal material or instrument claim.

[Local runner](../benchmarks/ftir_plastics_c8_baseline.py) · [metric and split receipt](../benchmarks/ftir-plastics-c8-2026-12-09.json). Run with Python 3 and NumPy via `python benchmarks/ftir_plastics_c8_baseline.py FTIR_PLASTIC_c8.csv` after extracting that named C8 member from the author-provided archive. Local rerun gave identical JSON; a wrong-file fixture was rejected prior to scoring. No raw spectra, supplementary PDFs, label-level individual predictions or user experimental data are committed.

**Gas test remains unscored.** [NIST Quantitative IR](https://webbook.nist.gov/chemistry/quant-ir/) contains measured reference gases, not independent labelled polymer-release mixtures. In the separate [closed-path FTIR open dataset](https://zenodo.org/records/18608659) the checksummed archive contains published calibration composition and retrieved concentration tables, not wavelength-resolved test spectra. The [ACS supplement for 5c03975](https://doi.org/10.1021/acs.analchem.5c03975.s002) was inspected locally: it has text, figures and presentation assets, not paired raw spectra and measured labels. Neither can yield a verified gas recognition score. Do not use this solid-source result for pyrolysis gas validation or plug the offline test into automatic inference.

### Closed-path FTIR public dataset: newer release (reviewed 2026-12-11 UTC)

The earlier conclusion above applies to v1 only (DOI 10.5281/zenodo.18608659, 6.5 kB ZIP). The author released [v2](https://doi.org/10.5281/zenodo.21811447) on 2026-08-31: `FTIR_tests.zip`, reported 7.5 GB, publisher MD5 `fe329e91a029e7f94b690dfe847cb952`. The official description explicitly includes raw environmental FTIR data and calibration gas observations. The v2 landing page lists MIT, whereas v1 lists CC BY 4.0; inspect archive-specific rights before use. The official v2 ZIP preview returned “Too many files inside the ZIP file”; local DNS prevented access. No v2 member, spectrum or hash was checked against downloaded bytes.

Prioritize a bounded, data-only inspection of this pinned release in a public-data-only local environment: inventory archive members without executing any bundled code, verify applicable rights, acquisition provenance and independent calibration labels, and establish whether the environmental calibration observations include wavelength-resolved files and independent reference acquisitions. Keep instrument/phase/conditions and sample-level independence separate from prior TG–FTIR tests. Do not count ambient or biomass retrieval outputs as independent composition truth. Only eligible civil environmental samples may enter the existing validation queue; no full archive download in CI, raw data in Git, user-owned data, or score before file-level admission. The earlier v1 result remains unchanged.

### RODBUK FCC recycling file-level review (2026-12-12 UTC)

The separately recorded public-data audit in [STATE.json](STATE.json) (`latest_fcc_rodbuk_byte_and_modality_review_2026_12_12`) supersedes the earlier access-only blocker for [RODBUK v3.1](https://doi.org/10.57903/UJ/2KXBJ0). Both the 49,038,968-byte archive and 1,229-byte readme matched publisher MD5; SHA-256 and member inventory are in that record. Of 42 files, six are numeric IR matrices and four are FID exports, not per-frame molecularly labelled gas spectra. An internal PP header conflicts with a PS filename. Keep identity unresolved; do not infer a label from file names or broadcast a chromatography label to an IR series. This is a provenance/modality rejection example, not an independent gas recognition benchmark. No repeat download or new model score in this documentation reconciliation. The existing NRC preflight already stops on missing validated identity/condition evidence; do not create an equivalent new validator solely for this source. Preserve NRC unique-member mapping and closed-path FTIR v2 bounded member admission as distinct open tasks. The current local runtime still cannot resolve the three relevant public hosts; that limitation does not invalidate the previously recorded archive checksum verification.

### Public gas label intake: independent references (2026-12-14 UTC)

- **NIST/NOAA open-path near-IR.** [Release](https://doi.org/10.18434/mds2-3323) and [original model-evaluation paper](https://doi.org/10.1016/j.jqsrt.2025.109567). The complete ZIP passed member CRC checks. Its numeric array has 103,430 points by 17 hourly spectra; column order is given by `dcs_metadata.csv`. All 17 timestamps join one-to-one to finite NOAA CO₂ and CH₄ CRDS references in `mlo_met.csv`. These are independent, time-matched point measurements, not the same sampled air volume as the open path. Treat this as intake verification, not a mid-IR or polymer-release performance test.
- **KCL closed-path mid-IR.** The [v2 release](https://zenodo.org/records/21811447) supersedes the earlier access-only finding, not the v1 record. Eleven selected raw ASCII spectra were verified by ZIP member CRC, size and SHA-256; their parsed axes match point for point. The entire archive was not downloaded or checksummed. The [cylinder specification](https://d197for5662m48.cloudfront.net/documents/publicationstatus/308236/preprint_pdf/8f6f84667cb1a50e615c07c797898e9a.pdf#page=37) and `Calibration_Composition.csv` are independent of the spectral fits. A run directory called CalGas2 contains files named CalGas1. Neither filename nor a stable instrument log or fitted plateau establishes cylinder identity. No labelled plateau or independently scoreable blank has been admitted.
- **Admission guard.** The author's [v2 I/O](https://github.com/NAEO-KCL/PyroSpectra/blob/v2.0/io_utils.py) documents the original pressure/temperature column-order and unit error. Use the original log and actual per-frame grid, without nominal-condition fallback. Per the author's [preprocessing](https://github.com/NAEO-KCL/PyroSpectra/blob/v2.0/preprocessing.py), a raw single-beam spectrum is not absorbance: verify the background, and never score the same background as a held-out blank. Exclude transitions and keep certified absence, a certified positive below detection, and an unknown label separate. No third-party code was executed.
- **Excluded mixed-gas archive.** The [Optica release](https://doi.org/10.6084/m9.figshare.30597290.v1) has 73 byte-identical spectra under two different mixture labels; the remaining mixture's directory and label also disagree. Withhold all three mixed groups; do not repair labels by inference.

See [the pinned intake receipt in STATE.json](STATE.json) under `latest_public_gas_label_intake_2026_12_14` for hashes, times and held items. Only public provenance metadata was committed; no spectra, raw archives, model output or user experimental material were added. No gas recognition, pyrolysis or ablation result was scored.

### 2026-12-16 · Dryad TD-GC/MS 实测标准混合物候选

[数据集](https://doi.org/10.5061/dryad.jh9w0vtkr)（2025-02-17）与[原文](https://pmc.ncbi.nlm.nih.gov/articles/PMC11799395/)第2.3节相互对应：公开清单包括 69.91 MB 的原始 NetCDF ZIP 与 9.37 KB 元数据 CSV，标准混合物和多类空白有独立采集条目，标准在分析批次前后重复测量；[补充表 S2](https://pmc.ncbi.nlm.nih.gov/articles/instance/11799395/bin/EMI-27-e70049-s001.xlsx)用于核对真实加入的标准成分。Dryad 平台条款为 CC0；单独核验原数据与补充表许可。论文所述 443 个 VOC 峰中只有 48 个经真实标准确证，其余 167 个暂定结构、228 个暂定类别不作独立真值。

仅将标准混合物及独立空白作为下一批候选。待实际取得文件，核对采集 ID、样品日期、标准组别、表 S2、原始 CDF SHA-256、明确 EI 能量及扫描范围；参考谱与查询谱按独立采集/来源分组，禁止把同一文件的不同帧拆为训练测试。作者未在第2.3节明确报告 EI 能量，不能默认 70 eV。数据属于 TD-GC/MS，不代表高分子热解或 TG-FTIR 的实测验证。此次公共下载未返回 CSV/XLSX 字节，容器 DNS 临时失败；未下载原始谱、未评分、未执行外部代码。详见 STATE.json 的 `latest_dryad_td_gcms_standard_admission_review_2026_12_16`。

### 2026-12-16 · 实测 operando FTIR 与 TIC 数据准入核查

[Vottero 等公开数据](https://doi.org/10.5281/zenodo.20812847)（2026-06-23，CC BY 4.0）列有 33.9 MB 原位红外归档，发布方 MD5 为 `4a1a7305cd24b7252bad71af8376b47b`，对应[论文](https://doi.org/10.1016/j.jcat.2026.117024)及[预印本](https://doi.org/10.26434/chemrxiv.15005433/v1)。该研究同时测量气相与催化剂表面物种，归档包括实测参考谱和 MCR-ALS 分析文件。下一步仅审查气相参考谱的数据结构、条件、原始采集标识及标签来源；表面吸附谱另列，作者同谱拟合的浓度曲线不能自动作为独立真值。未取得归档字节，未验证公布 MD5 或实际文件成员。

[GC-MS Screening Data](https://doi.org/10.6084/m9.figshare.28635920)（2025-04-21）虽明确 70 eV 全扫描采集，公开说明只列总离子流、保留时间与实验设计 CSV，未列逐 m/z 质谱矩阵。排除出结构鉴定评分队列，不开展仪器优化。既有 [Flow Matching IR 数据](https://doi.org/10.17632/m7d9bmgjbj.1)仍只作模拟/合成参考，重复发现不计新增。Dryad 标准混合物的原始文件仍待取得。此次未新增实测谱或科学测试；主分支最近运行仍为 [49768635364](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49768635364)，10 项作业成功，10 个产物未过期，原件核验沿用上一轮记录。详见 STATE.json 的 `latest_operando_ir_and_tic_admission_review_2026_12_16`。

### 2026-12-16 · 定性解析开发分支的独立日志回读

[DLR 水蒸气正样本 QC](https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/49830213953) 已在开发分支实际运行，两个独立采集编号但同一公开来源；回读日志确认 479,085/584,090 个窗口波数点满足筛选条件，相关系数 0.99656。仅一个正参考和一个正查询，不能估计物质鉴定准确率、阴性误报或混合气识别能力。两个谱及对应元数据的固定成员 SHA-256 由运行代码检查；未见整档校验输出，不作整档核验声明。主分支尚未合并该开发代码。本轮只回读既有运行，不重复执行；[STATE.json](STATE.json) 中 `latest_qualitative_branch_evidence_audit_2026_12_16` 记录此结果及 61 项软件测试、库内回查和 Qwen 模拟补充分析的边界。Q2 后续优先独立阴性及有独立真值的气相混合样本；不以此水蒸气正例替代气相组分验证。NRC、Dryad 真实文件及 KCL 校准样品标签仍待核验。

### 公开气相谱来源核验（2026-12-18 UTC）

- **Purdue：有独立浓度读数，没有归档原始谱。** [数据档](https://doi.org/10.4231/06W5-J904)的四张工作表为浓度、方法偏差与气象等结果。图 7 工作簿重算得到 N₂O 363 对、CO₂ 326 对，相对偏差均值分别为 +1.336% 和 −0.870%；[论文](https://amt.copernicus.org/articles/12/3403/2019/)报告未过滤的 CO₂ 为 327 对，两种口径分别保留。补件所述 60 条实验室谱未在该档案找到；不得把浓度序列当作波数谱，也不把重算结果当作 PPCA 表现。
- **PNNL SpecQuant：可作模拟数值对照，不可作实测验证。** [固定发布包](https://github.com/pnnl/SpecQuant/blob/2e9cfd64fc630bf7ddd1d9f71dec651155e8345d/SpecQuant_V00075.zip)的五个数值成员均属说明书标注的模拟输入，不能替代[论文](https://doi.org/10.1177/00037028231169304)中的 14 条实测谱。对模拟文件的普通最小二乘对照只检查读入、对齐与数值恢复。

两项均未增加合格实测混合样；KCL 仍须取得原始采集记录，把具体气瓶与帧绑定，并核到独立空白。固定资产校验值见 [STATE.json](STATE.json)。
