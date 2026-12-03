# Codex 工作指南

先读根 README，根据用户问题选择方向。历史目录名属于脚本接口，若要移动，须同时验证相对路径、输入散列与编译入口。保持可重放的历史版本，新假设另设实验标识与输出目录。

## 按任务找代码

| 要回答的问题 | 先读 | 验证产物 |
|---|---|---|
| 湿项究竟加在何处？ | `experiments/hk_stable_rain_validation_20250805/validation.py` 的 run_dns、`paths.h` 和 `rtkpos_pilot.c` | 单站逐星 SWD、应用日志、两站四视线双差、A/B solver.conf |
| 基站信号表变化后为何读出旧历元？ | `scripts/hk_measurement/rinex_header_events.patch`、`tests/test_rinex_header_events.py` | 合成 RINEX 2/3 更新与截断回归、逐历元年龄 |
| 为什么固定、为什么停发？ | `experiments/hk_rinex_epoch_fix_20261202/build.py`、rerun.py、assess.py 和八月目录的 score.py | pairing、ambiguity、参考星/目标星、解状态、连续合格计数 |
| 哪个残差可以训练方向图？ | `experiments/hk_joint_position_20261126/fixed_posterior_orts/labels.py`、extract.py | 匹配历元与星对、最终固定状态、双差标签和支持域 |
| 模型怎样回放和验收？ | `scripts/hk_measurement/run_paper.py`、train_reproduction.py、evaluate_reproduction.py、verify_endpoint_scores.py | 输入收据、冻结模型散列、逐日指标和 pooled 行 |
| 在线诊断怎样取得？ | `software/hk_realtime/postfit.c`、postfit.py 和对应测试 | 浮点与固定候选的后验残差及其状态；本包范围为香港解算与研究代码 |

## 修改约定

1. 从 [复现命令](docs/reproduce.md) 建立基准。记录代码版本、输入清单、模型及编译器版本、站对、时段和运行命令。历史文件含精确字节散列，保留换行与编码。
2. GPST、UTC、香港地方时分列。先确认每个键的站、星、历元和量纲。气象场按当时已经可得的预报选取，站高及天线偏心须与观测参考点一致。
3. 调整 RINEX 读取器时运行原生读取回归。调整观测模型时同时检查零改正、站星改正表、双差符号与实际接入日志。改变发布器时逐历元核对计数清零、断档及恢复。
4. 比较改正时保留相同观测、卫星筛选策略、整数策略和冷启动。输出实际参与的卫星与历元，允许它们随处理发生变化，另做共同支持域诊断。均值上移、RMS 降低、可用率提高是三个不同结果。
5. 方向图、模型选择和阈值只可使用训练与开发资料。无训练覆盖时记录回退。保留共同比较、原生覆盖和全计划历元的统计。
6. 将散列核验、现成评分表比较、从原始观测重解、独立天气事件验证分别标明。新的阶段有各自的收据；已有汇总表只能用于相应层次的核查。

## 交付记录

记录输入来源、修改位置、具体命令、通过与跳过项目，并列出尚需外部数据的步骤。大文件、原始站点流、凭据和平台相关编译产物放在候选源码包以外。涉及授权及对外发布时，以 [发布状态](docs/distribution.md) 和权利人的最新指示为准。
