# 在新工作目录复现

从包根目录运行。先选择验收层次，记录输入版本、终端命令、输出路径和退出状态。Windows 下使用 PowerShell；离线端点核对只需 Python 标准库。路径 X:/data 和 X:/runs 为示例。

## 一　读者无原始数据时

```powershell
python scripts/verify_storm_records.py
python scripts/hk_measurement/verify_endpoint_scores.py --reference experiments/hk_joint_position_20261126/fixed_posterior_orts/position_scores.csv --observed docs/paper_reproduction/rerun_scores.csv --output .cache/score_check
```

第一条检查已打包冻结文件的 SHA-256、两场两线四组的 16 行评分的 SHA-256 和组别结构、4 份逐小时 DNS 审计是否在协议容差内。第二条比较两份独立留存的十月评分表，10 天加合并行 × 6 组，共 66 行。计数须完全相同，高程与三维 RMS 允许绝对误差 10⁻⁵ mm。检查结果仅覆盖随包已有记录。

## 二　安装、重建与回归测试

十月参考环境为 Windows x64、CPython 3.14、Git、MinGW-w64 GCC；数值依赖采用归档的 wheel 散列。另安装 pytest 运行测试。气象积分额外依赖 WSL/Linux 下的 Fortran、NetCDF、WPS、WRF 和相应地理数据，雨天 Python 读取还使用 netCDF4。

```powershell
python -m venv .venv-paper
.\.venv-paper\Scripts\Activate.ps1
python -m pip install --only-binary=:all: --require-hashes -r scripts/hk_measurement/requirements-windows-lock.txt
python -m pip install pytest
$env:CC = 'C:/rtools45/x86_64-w64-mingw32.static.posix/bin/gcc.exe'
$env:RTKLIB_CC = $env:CC
$env:Path = (Split-Path $env:CC) + ';' + $env:Path
python scripts/hk_measurement/prepare_kernel.py --cc $env:CC
python -m pytest -q tests
python experiments/hk_rinex_epoch_fix_20261202/build.py
```

使用离线 RTKLIB 源码压缩包时在 prepare_kernel.py 后加 `--archive X:/data/rtklib.zip`。程序验证 31 项固定源码映射，并应用账本和 RINEX 信号表更新补丁。雨天构建生成 replay.exe、trace.exe、ledger.exe、gap.exe 和 reader_probe.exe，分别用于物理解、诊断解、原模型、间断检查和读取器检查。

## 三　暴雨试验的数据契约

| 输入或阶段 | 取得或生成方式 | 检查位置 |
|---|---|---|
| 双站观测与广播星历 | 从 SatRef 下载对应采样、日期和站点文件，用外部 CRX2RNX 解压 Hatanaka（环境变量 CRX2RNX 指向可执行文件，或放入 PATH）。按事件目录的 observations/YYYY-MM-DD 放四站 .obs 与 gps.nav；另备相应 ANTEX | [七月准备程序](../experiments/hk_reference_wet_replication_20250729/prepare_inputs.py) · [八月准备程序](../experiments/hk_stable_rain_validation_20250805/acquire.py) |
| 小时三维气象场 | 每个事件 model/sources.json 指定 GFS 起报和对象。用冻结的 namelist 和 WPS 地形库生成 WRF 小时场，核对投影、时刻和 wrfout 身份。八月模板有工作目录、编译器与库布局约定 | [七月数据源](../experiments/hk_reference_wet_replication_20250729/model/sources.json) · [八月数据源](../experiments/hk_stable_rain_validation_20250805/model/sources.json) |
| 斜延迟与接入表 | 用 [DNS 原版构建](../experiments/hk_dns_v1_20261201/bootstrap_dns.py) 建包，再调用 hk_dns.build() 生成实际视线适配版。validation.run_dns 和七月 replay.py 读 WRF，核对原版及适配版，并保存逐视线三分量；B 使用 paths.bin 的 SWD | [八月实现](../experiments/hk_stable_rain_validation_20250805/validation.py) · [七月实现](../experiments/hk_reference_wet_replication_20250729/replay.py) |
| 重放和评分 | 按相对路径恢复原始观测、A/sight.csv、B/paths.bin 与 B/applied.csv 等冻结输入。历史差异报告另读取两组旧 solution.pos、两事件的 epochs.csv.gz 或 july_epochs.csv.gz，以及整数诊断 integer_subset_check.csv | [逐文件 SHA-256](../experiments/hk_rinex_epoch_fix_20261202/frozen_inputs.json) · [回放实现](../experiments/hk_rinex_epoch_fix_20261202/rerun.py) |

先运行 `python scripts/verify_storm_records.py --archive X:/data` 核对外部输入。随后在**独立的可写工作副本**中按清单还原这些文件，再运行下面命令。rerun.py 读取脚本所在目录树；--archive 只用于前述散列核查。assess.py 会写出 scores.csv 等文件，需将工作副本生成的分数与候选包留存的同名文件比较。研究档案中的各阶段脚本含站点、日期和 WSL 布局约定；新站点按流程另建配置。若仅有气象场，先从 A 的几何生成视线，再运行 DNS，才能提供 B 所需的输入。

```powershell
python experiments/hk_rinex_epoch_fix_20261202/rerun.py
python experiments/hk_rinex_epoch_fix_20261202/assess.py
```

## 四　十月联合建模从观测复现

[输入清单](paper_reproduction/reference_inputs.csv) 提供相对路径、大小和散列。需具备双站小时 CRINEX、广播导航及相邻日期几何输入、ANTEX、带发布时间证据的 IFS 节点和外部 CRX2RNX 解码器。已有归档可从输入核验开始执行如下命令。

```powershell
python scripts/hk_measurement/run_paper.py --data X:/data --output X:/runs/hk-october-01 --cc $env:CC --decoder X:/tools/crx2rnx.exe --jobs 4
```

该入口依次核对输入、准备内核和观测、生成几何、训练、核对模型散列、跑六组并评分。输出位于 work/、verification/ 和 evaluation/。支持 `--upstream-zip` 指定离线 RTKLIB 包、`--archived-positions` 附加已有 POS 对照。若已有六组逐日 POS，并保留两组 ORT 每日的 application.csv，可直接使用以下入口重算指标。

```powershell
python experiments/hk_joint_position_20261126/fixed_posterior_orts/score_runs.py --experiment X:/data/experiments/hk_joint_position_20261126 --output .cache/rescored
```

十月入口始于归档的 IFS 节点；从原始 GRIB 重新生成节点需要恢复气象侧输入。将此流程移到新的监测网时，先用 check_site_pair.py 和 [站对示例](paper_reproduction/site_pair.example.json) 验证两站文件、GPST 交集、采样和信号，再登记参考坐标、天线、预报覆盖和新的训练/测试日期。
