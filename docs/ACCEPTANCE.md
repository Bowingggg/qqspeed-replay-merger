# 停更交接验收记录

验收对象：公开仓库 `Bowingggg/qqspeed-replay-merger` 的 v0.8.17 开源交接版本。
验收原则：**能在不接触原作者机器、不依赖原作者聊天记录的前提下，从公开仓库重新获取、构建、运行、测试。**

## 1. 基线与产物

| 项目 | 值 |
| --- | --- |
| 软件版本 | v0.8.17（`VERSION`、GUI 标题、启动日志、Windows 文件/产品版本一致） |
| 交接源码基线 | R109（v0.8.17 正式主线） |
| 公开仓库 | `main` 分支；最终可构建源码见 tag **`v0.8.17-final`**（`v0.8.17` 标签指向交接前快照，保留不动）。该标签之后的提交只修改文档与验收记录，`VERSION`、运行时代码、EXE 与资源哈希均未变化 |
| 官方发布 EXE（去隐私重建版） | `QQSpeed_Merger_v0.8.17.exe`，10,842,112 字节，SHA-256 `A6CD85593099724BA5C14BD8F006C50D65AE3BF2BFCA0C30C8E7244FAF5DF89F` |
| 历史重建记录 | 旧资源构建 10,842,624 字节，SHA-256 `EC80B156C56C8402BC9C6EE941B99F317C0B081A51F0CA23C89BA84FFA5AC2B7`（资源已替换，仅存档） |
| 资源 | **不公开分发**；构建需使用者自备授权资源（`tools/resources.py install`）。一次性资源包曾短暂上传，因隐私/权利边界已下架 |

两个 EXE 的版本号与功能一致。哈希不同是因为 Nuitka 单文件构建含时间戳等非确定内容，且公开源码包含 4 处非行为性修正（见 §2）。构建产物不要求字节级复现。

## 2. 源码完整性

- 与 R109 主线逐文件对比：50 个运行时文件哈希一致（含 `launch.py`、`qqmerge/*`、`savmerge/*`、codec 三件套）。
- 公开源码在 R109 基础上做了 4 处修正，均不改变正常路径行为：
  1. `qqmerge/map_names.py`：内置地图表缺失时降级为空表（此前 clone 后合并会在输出阶段抛 `FileNotFoundError`）。
  2. `savmerge/sav.py`：`item_classes()` 默认路径改为包内 `savmerge/data/`（此前指向父目录的 `tools/savmerge/data`），并允许缺表时全部返回 UNKNOWN。
  3. `qqmerge/family_merge.py`：移除未使用的导入。
  4. `qqmerge/secondary_repair.py`：标注为历史模块（运行时无引用，保留作知识）。
- 运行时依赖闭包完整：`codec` 三件套与 `R109_RUNTIME_PINS.json` 三哈希一致；`tests/test_portable.py` 校验。
- 全库扫描无 `D:\` / `C:\Users` / 邮箱 / token / 私钥；无真实玩家昵称、录像文件名、样本哈希。

## 2b. 内置录像去隐私化（2026-11-29）

- 固定双人底板原本就是匿名样本（`玩家甲`/`玩家乙`、`甲队_1`/`乙队_2`、合成实体 `0x5A01A101`/`0x5A02B202`），未改动。
- 固定外观参考件含真实录像身份字段（昵称、描述符成绩关联值、57B 实体、513 实体→UID 对）。已用 `tools/anonymize_assets.py` 全部替换为占位值：昵称 `合并器_2`、UID 900002、实体 `0x5B03C303`；运动帧、事件、外观记录、宠物记录等其余字节原样保留。
- 回归：去隐私资源下源码与重建 EXE 的 v55×v55、v61×v55 三模式均 3/3 STATIC_PASS，`--diagnose` 通过。
- 最终 EXE 为 10,842,112 字节 / `A6CD8559…`（与上一轮 10,842,624 / `95251BFA…` 的差异来自清单文本规范化）。新旧 EXE 仅内置参考件的身份字段与清单文本不同，合并行为不变；版本号仍为 v0.8.17。

## 2c. 全部历史 EXE 去隐私重建（2026-11-29）

用去隐私资源重新构建了每个版本的官方 EXE，并替换对应 Release 附件（版本号、Tag、Release 说明与历史记录保留；旧构建哈希不再适用）：

| 版本 | 大小（字节） | SHA-256 |
| --- | ---: | --- |
| v0.8.10 | 10,644,992 | `7749EAFE2149F3C6C80474B3C4CF45ADD994D75ADFF1D02C4CB4F687C2BAFA9B` |
| v0.8.11 | 10,649,600 | `D0ECF49A5BAA4FD425ACA7C6405F2D8AB8B7665138FA2A609091E2F22208F18E` |
| v0.8.12 | 10,708,480 | `A49818C24623471F4AA1402881A392093C3CBCB2F39F84DAFC1A0E309D1E8AAB` |
| v0.8.13 | 10,779,136 | `71AF3A532AD0E2E71BA15EF8BB0E55DF52AD96168FFB27428078D65864163F60` |
| v0.8.14 | 10,786,304 | `2133FB6E9134C085894A0CCDA0E3C037DF49237C951EC02DE62AAB63581DF453` |
| v0.8.15 | 10,820,608 | `0B15FB249DF5F6188E2CE8B996D5E14C7BB269E48627C087F5C9E394BEBB6FB5` |
| v0.8.16 | 10,829,312 | `7D3B95F4FDFEC77FFA8A5768E4FFDC0D2FF1A5E78FF238CED92E675FB4F568EF` |
| v0.8.17 | 10,842,112 | `A6CD85593099724BA5C14BD8F006C50D65AE3BF2BFCA0C30C8E7244FAF5DF89F` |

- 每个版本均从对应源码树（`_release_v090/v091/v094/v102/v104/v107/v108`）重建，仅替换内置参考件与清单；
- 每个重建 EXE 的 `--diagnose` 均为 0；v0.8.17 另外通过 v55×v55、v61×v55 三模式 3/3 STATIC_PASS；
- 各 Release 附件摘要已与上表核对一致，且匿名下载抽查（v0.8.10 / v0.8.16）哈希与 `--diagnose` 通过。

## 3. 独立环境复现（从公开仓库）

步骤（在不含任何原作者目录的临时目录执行）：

```powershell
git clone https://github.com/Bowingggg/qqspeed-replay-merger.git
cd qqspeed-replay-merger
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe tools/resources.py install <你的授权资源目录>
.venv\Scripts\python.exe -m unittest discover -s tests -v
powershell -ExecutionPolicy Bypass -File build.ps1
```

结果：

| 步骤 | 结果 |
| --- | --- |
| clone | 成功，HEAD `466e122` |
| 依赖安装 | 成功（Nuitka 4.3.1 / ordered-set / zstandard） |
| 资源准备（本地授权目录） | `RESOURCES_VERIFIED 5` |
| 便携单元测试 | 5/5 OK |
| 构建 | 成功，10,842,624 字节，`0.8.17.0`，< 99 MB |
| `--diagnose` | 退出码 0，`ASSETS_VERIFIED` |
| 便携测试数量 | 15 项（5 项运行时/编解码 + 10 项资源锁与文档契约） |

## 3b. GitHub Actions 独立构建（公开日志）

- 触发方式：`workflow_dispatch` → `checks` 工作流。
- 运行记录：https://github.com/Bowingggg/qqspeed-replay-merger/actions/runs/46203015751 （jobs：`portable` success、`build` success）。
- 产物 `QQSpeed_Merger_v0.8.17.exe`：**10,801,664 字节**，SHA-256 `C1F6C866F397D2A703ADD526EB4529F41E44BED668449ADFBEB8A268D7072A1E`。
- 产物校验：`FileVersion/ProductVersion = 0.8.17.0`，`--diagnose` 退出码 0，构建过程执行了资源哈希校验（`tools/resources.py install`）与 99 MB 上限检查。
- 该构建不依赖任何本机开发目录；当时使用的临时资源包随后已因隐私/权利边界下架。当前工作流改为需要仓库变量 `RESOURCE_PACK_URL`（私有源），否则构建步骤会明确失败。

## 4. 功能验收（干净重建 EXE，使用本机真实录像，不上传）

| 项目 | 结果 |
| --- | --- |
| v55 单人 × 同图 v55 单人，同时起步 / 同时过线 / 皮筋拉回 | **3/3 STATIC_PASS**（输出双人、容器 roundtrip 一致） |
| v61 单人 × 同图 v55 单人，三种模式 | **3/3 STATIC_PASS**（结构/审计） |
| v61 单人 × 同图 v55 单人，**同时起步** | **GAMEPLAY_PASS**（用户 2026-11-29 实机播放成功） |
| 原文件只读 | 合并前后源文件 SHA-256 未变 |
| 未知版本 / 损坏文件 | 由 `format_guard` 与既有负例测试拦截（源码测试覆盖） |
| 文本资源换行 | `core.autocrlf=true/false` 克隆、GitHub ZIP 下载、手工强制 CRLF 三种情况均 `RESOURCES_VERIFIED 5` |

v61 的实机证据目前只覆盖"已测单人结构 + 同图 v55 + **同时起步**"这一组合，状态为 `GAMEPLAY_PASS`；**同时过线 / 皮筋拉回、v61 多人、其它 v61 变体**仍只有静态证据，状态保持 `STATIC_PASS` / `GAMEPLAY_PENDING`。

实机证据来源：用户 2026-11-29 反馈，将 v0.8.17 生成的 v61 实验候选（同时起步）放入游戏录像目录后播放成功，确认双人列表、轨迹与特效正常。软件、EXE、资源与候选源码未因此改动。

## 5. 资源边界

- git 仓库内**不含**两份固定录像（`native_double.sav.z` / `rose_reference.sav.z`）。
- 仓库与 Release **都不再提供**两份录像资源包；请使用 `tools/resources.py install <本地目录>` 安装自己有权使用的匹配资源。官方历史 EXE 中内嵌过同样资源，但"曾嵌入 EXE"不构成再分发授权。
- 哈希锁定在 `resource-lock.json`；缺失或不匹配时 `build.ps1` 直接失败，不会生成假通过的程序。
- 代码许可 MIT；游戏内容、第三方编解码器、录像数据的边界见 `NOTICE.md`。

## 6. 尚未完成 / 已知缺口

1. **v61 仅同时起步取得实机确认**——同时过线 / 皮筋拉回、v61 多人、其它 v61 变体仍未实机验证。
2. **旧版多人录像的副视角修复**仍缺真实文件实机反馈（合成样本 + 逐字节审计通过）。
3. **普通小喷 / 氮气结算口径未闭合**——只发布原生区间数并标注。
4. **编解码器历史来源**：`plain_6c7_r15.py` 的旧来源清单与 R109 运行时版本不一致，已单独登记运行时哈希；权利归属仍建议后续维护者复核。
5. 仓库内没有真实测试录像；回归矩阵需要使用者用自己有权使用的样本运行（`fixtures.example.json` 提供格式）。
6. 资源锁对文本资源使用**规范 LF 字节**校验，二进制资源逐字节校验；`.gitattributes` 强制文本 `eol=lf`，因此 Windows 克隆、`autocrlf` 任意设置与 GitHub ZIP 下载结果一致。

## 7. 复现一句话

```powershell
powershell -ExecutionPolicy Bypass -File bootstrap.ps1 -Build
```

该命令在干净 clone 上完成：建环境 → 取资源 → 跑测试 → 构建 EXE → 输出 SHA-256。
