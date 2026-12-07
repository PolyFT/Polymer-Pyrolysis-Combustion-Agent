# 本地下载与集成入口

## 原则
仓库只存可公开的源码、接口、来源索引和小样本验收指标。大规模结构库、谱库、模型权重在用户本地按需下载。下载不等于获得再分发授权；先阅读供应方条款。默认不自动下载全量资产，不向公开 Git 历史提交本地资产。

统一清单：[DOWNLOAD-MANIFEST.json](../resources/DOWNLOAD-MANIFEST.json)。每项记录官方入口、具体文件名（已知时）、规模、校验值（已知时）、许可注意事项及本地执行类型。未知字段保留 null；不把入口页面伪装成直接下载地址。

## 本地启动
```bash
git clone https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent.git
cd Polymer-Pyrolysis-Combustion-Agent
python -m pip install -r requirements-baseline.txt
python integrations/baseline.py
python -m unittest discover -s tests -v
```

优先下载：
1. GDB-20 50k（470 KB）和后续 50M（484 MB）：https://zenodo.org/records/17368725 。文件名与官方 MD5 见 manifest；GDB-13/17：https://gdb.unibe.ch/downloads/ 。
2. MoNA GC-MS JSON/MSP（13.3/8.3 MB）、HMDB 子库（4.0/2.6 MB）：https://mona.fiehnlab.ucdavis.edu/downloads 。先筛实验 EI 及来源，不能以 GC 自动推断 EI。
3. MassBank：https://zenodo.org/records/24082491 。运行已有 massbank_census.py 检验版本及实际 EI 覆盖，缓存留在 local_data。
4. GDB 不覆盖 P/Si；补充 VQM24、PubChem、PubChemQC，并单独管理自由基及无机小分子。
5. 预测谱库 GCMS-ID、RASSP/NEIMS、SpecTUS、Chemprop-IR、IBM IR 模型按 manifest 官方页面安装。代码、数据和模型权重三类权利分别核验。

## 交接及接口验收
下载后把文件放在 local_data/ 或 weights/（已被 .gitignore 排除），记录本地路径、版本、校验和、来源。每项工具先做一至两个小案例，确认输出可由下游接口消费，再扩大规模。待实现的导入器不可标为已就绪。GDB 大规模索引和正向预测连接尚需实际提交及回归测试；不以全量下载为前置条件。
