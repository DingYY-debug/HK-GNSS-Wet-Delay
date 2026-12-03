# 文献、软件与项目证据

下面按方法主张列出原始研究或维护机构资料。表内最后一列说明哪些结论必须用香港数据另行检验。

| 方法主张 | 一手来源 | 在本项目中怎样使用 |
|---|---|---|
| 三维气象场驱动的中性大气追踪、平面内近似、WRF 投影、同路径干湿分解 | Zus 等，2025，Geoscientific Model Development 18，4951–4964。[原文与方程](https://gmd.copernicus.org/articles/18/4951/2025/) · [DNS v1.0 归档](https://zenodo.org/records/15044588) | 确定输出物理量与几何接口；在本地用标准方向、干湿闭合和实际写入值验证。 |
| 区域网格、地理数据、GRIB 解包和大尺度场插值 | [NCAR WRF Preprocessing System 用户文档](https://www2.mmm.ucar.edu/wrf/site/documentation/users_guide/wps.html) | 解释粗网格驱动细网格的步骤；站间湿差的预报精度另用独立资料评价。 |
| 香港暴雨事件与区域差异 | [香港天文台 2025 年 7 月](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2025/mws202507.htm) · [8 月](https://www.hko.gov.hk/en/wxinfo/pastwx/mws2025/mws202508.htm) | 用外部记录登记日期及雨峰，分别评价基线、分站雨量与解状态。 |
| 固定环境中按观测方向建模短基线多路径 | Dong 等，Journal of Geodesy，2016。[原始论文](https://doi.org/10.1007/s00190-015-0870-9) | 提供半球图依据；具体训练标签、格距与正则取本项目代码。 |
| 反射路径长度、幅相和几何决定载波多路径 | Ray 与 Cannon，1999。[ION 原始研究](https://www.ion.org/publications/abstract.cfm?articleID=684) · [基于 SNR 的现场研究](https://doi.org/10.1029/2007JB005194) | 为独立反射证据设计观测，避免把方向稳定的所有残差直接标记为多路径。 |
| 重复几何随卫星和站点而变 | Choi 等，2004，Geophysical Research Letters。[原始论文](https://doi.org/10.1029/2004GL021621) | 用于解释逐星匹配和弧段断开；具体时间模板另用保留日验证。 |

软件身份、气象字段和输入散列见 [复现指南](reproduce.md)。两条研究线中的数值均来自仓库内标明的归档结果；上述文献给出理论与软件依据。

## 从项目文献库选出的七篇原始研究

选自项目已有的 26 篇书目和理论交接稿。以下采用正式卷期年份，按研究用途排序。每条给出适用范围和在香港实验中可以直接核查的量。完整作者、题名、卷页和 DOI 见 [BibTeX 书目](project-references.bib)。

| 原始研究 | 文献提供的依据 | 在香港怎样用 |
|---|---|---|
| 王巍，2018，《大地测量与地球动力学》38(5)，504–509。[期刊全文](https://html.rhhz.net/DDCLYDQDLX/html/11452.htm) | 比较五对 IGS 短基线，对流层估计策略影响大高差站对的长期高程序列。 | 支撑选取高差对照线。按基线报告有符号 U 偏差；文中的周年振幅不能外推为三小时暴雨的改正量。 |
| Kačmařík 等，2017，Atmospheric Measurement Techniques 10，2183–2208。[期刊全文](https://amt.copernicus.org/articles/10/2183/2017/) | 将 GNSS、数值天气模式射线追踪和辐射计的斜总延迟作跨技术比较，考察后验残差对重构的影响。 | 设计按仰角的路径验证，区分斜总延迟 STD 与斜湿延迟 SWD，并标明原始斜值或天顶尺度。 |
| Hunegnaw 等，2023，Atmosphere 14，219。[期刊全文](https://www.mdpi.com/2073-4433/14/2/219) | 在强天气过程中分析多路径图和后验残差对 GNSS 反演 SWD 的影响。 | 在雨峰前后检查低仰角残差和图改正；论文的主要终点是水汽反演，香港试验需另评坐标及停发。 |
| Cui 等，2026，GPS Solutions 30，117。[期刊原文](https://link.springer.com/article/10.1007/s10291-026-02081-1) | 结合 GFS 预报和 GNSS 导出的 ZWD，为区域 PPP-AR 提供约束。 | 若比较湿先验权重，可据此设计软约束扩展，并留出独立站验证。当前硬改正四组仍按冻结协议评分。 |
| Lu 等，2025，GPS Solutions 29，1，2024 年在线发表。[出版方摘要](https://link.springer.com/article/10.1007/s10291-024-01763-y) | 在多系统 PPP-AR 中，使用气象场和射线追踪构建对流层半球图，并改进多路径图。 | 是联合方向最接近的已有工作。研究差异落在单频短基线双差、标签支持域、参考高程和独立天气评价。 |
| Chen 等，2022，GPS Solutions 26，96。[出版方原文](https://link.springer.com/article/10.1007/s10291-022-01281-9) | 从长基线无电离层组合的双差残差恢复站星残差，再处理对流层及重复误差。 | 对照标签恢复和约束选择。本站使用 L1，残余电离层和零点约束都要进入解释。 |
| Li 等，2026，Measurement 270，120838。[作者机构库全文入口](https://ira.lib.polyu.edu.hk/handle/10397/118014) | 在滑坡 NRTK 中用互补集合经验模态分解（CEEMD）和多通道奇异谱分析（MSSA）提取重复成分。 | 对应本仓库三轨道重复周期模板的算法来源。论文的大气项可含电离层与对流层；本项目逐星几何匹配和测试期单频坐标是改编验证。 |
