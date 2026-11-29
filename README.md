# QQ飞车录像合并器（QQSpeed Replay Merger）

把两份 QQ飞车 `.sav` 录像合并成一份双人回放录像的本地离线工具。Windows 单文件 EXE，不需要安装 Python，不联网、不需要账号。

> **项目状态：原作者已停止主动维护。**
> 现有版本继续免费提供；源码已按 MIT 许可开放，任何人都可以 Fork、修改、自行发布或接续维护。
> 目标不是继续堆功能，而是让**下一个人（或 AI）可以只拿源码和一份录像就继续做格式适配**。

| | |
| --- | --- |
| 最新版本 | **v0.8.17**（2026-11-29） |
| 对应源码 | `main` / tag **`v0.8.17-final`**（v0.8.17 标签指交接前快照；`v0.8.17-final` 之后的提交仅为文档与验收记录，不改变构建产物） |
| 下载 | [Releases](https://github.com/Bowingggg/qqspeed-replay-merger/releases) |
| 源码协议 | MIT（代码）＋ [NOTICE.md](NOTICE.md)（第三方与资源边界） |
| 接续维护入口 | [AGENTS.md](AGENTS.md) |
| 深入文档 | [FEATURES.md](FEATURES.md) · [docs/FORMAT.md](docs/FORMAT.md) · [docs/MAINTAIN.md](docs/MAINTAIN.md) · [docs/KNOWLEDGE/](docs/KNOWLEDGE/) |

---

## 给普通玩家：怎么用

1. 到 [Releases](https://github.com/Bowingggg/qqspeed-replay-merger/releases) 下载最新的 `QQSpeed_Merger_v*.exe`（单文件，约 10.8 MB）。
2. 双击运行。第一次打开 Windows 可能提示"已保护你的电脑"——程序没有购买数字签名，点「更多信息 → 仍要运行」即可。
3. 选「玩家 1 录像」和「玩家 2 录像」（只能选同一张地图的），选保存目录。
4. 多人录像可以在「玩家选择」下拉里指定具体玩家（显示昵称和成绩）。
5. 选播放方式：**同时起步**、**同时过线**、**皮筋式拉回**，点「开始合并」。
6. 想给结果写简介就在「简介」里填，留空会自动用输出文件名；也可以对已有录像「修改录像简介…」，不会覆盖原文件。

原始录像永远只读，输出自动编号，不会覆盖已有文件。

---

## 给 AI / 后续维护者：一句话接续

把本仓库、你手上的目标 `.sav`、以及一份同地图的已支持录像交给任意有本地文件与终端权限的 AI（DSH、Codex、Claude Code 等），发送：

> 按 AGENTS.md 接续维护，适配我提供的 QQ飞车 SAV 录像：先做结构识别与对照，再实现最小兼容桥，跑完现有功能回归并构建可实机验证的候选；未实机确认不得标记为稳定，不覆盖我的原始录像。

AI 应当自己完成：读文档 → 检查环境 → 定位样本结构 → 复用已有家族适配器 → 写最小适配 → 跑回归 → 构建 → 产出实验候选与报告。**用户不需要理解二进制结构，也不需要手工拼测试命令。**

没有真实样本时，AI 必须说明证据缺口，并把能独立完成的部分先做完（详见 AGENTS.md 的状态纪律）。

---

## 支持范围（软件 v0.8.17）

「SAV 版本」是录像文件内部的版本号，与游戏客户端版本无关。判定以**实际结构**为准，不是白名单。

| SAV 版本 | 运动帧宽度 | 合并支持 | 备注 |
| --- | ---: | --- | --- |
| v12 | 89B | 不支持合并，仅可单独改简介 | 2011 年早期结构，已停止适配 |
| v34 / v35 | 137B | 单人 | 2020 年，运行时补齐后投影到 230B |
| v37 | 141B | 单人 | 2021 年 |
| v47 | 218B | 单人 | 2025 年 |
| v53 | 230B | 仅结构已验证的单人 | 结构不一致的 v53 会被拒绝 |
| v55 | 230B | 单人 + 多人选人 | 主力格式 |
| v61 | 230B | 单人已测结构 | 前导 +72B、Profile +6B；**同时起步已实机播放通过**，同时过线 / 皮筋拉回未实机确认 |

- 跨版本、同地图可以混合合并；三种模式都可用。
- **v61 已适配的单人结构**：同图合并的**同时起步**模式已由用户在游戏内播放成功（`GAMEPLAY_PASS`）；**同时过线 / 皮筋拉回**与 **v61 多人**仍未实机确认，请按实验支持对待。
- 未知/未适配版本会明确报出版本号与拒绝原因，不会静默生成长得像成功的坏文件。

---

## 给开发者：从源码构建

需要 Windows x64、Python 3.12（x64）、Visual Studio Build Tools（MSVC）与 Windows SDK、以及 Python 的 Tk。

```powershell
git clone https://github.com/Bowingggg/qqspeed-replay-merger.git
cd qqspeed-replay-merger
powershell -ExecutionPolicy Bypass -File bootstrap.ps1 -Build
```

`bootstrap.ps1` 会：创建 `.venv` → 安装 Nuitka 等构建依赖 → 跑便携测试；只有传入 `-ResourceDir <目录>` 时才会安装两份锁定资源。

只验证环境与测试可用 `powershell -ExecutionPolicy Bypass -File bootstrap.ps1 -SkipResources`；构建时需要你自己有权使用的资源，用 `-ResourceDir <目录>` 安装，然后运行 `build.ps1`。之后所有命令建议显式使用 `.venv\Scripts\python.exe`，避免命中系统里的其它 Python。

### 资源不是源码的一部分

合并功能需要两份固定录像资源（固定双人底板、固定外观参考件）。它们**既不在 git 仓库里，也不作为公开附件分发**（原因见 [NOTICE.md](NOTICE.md)）：这两份文件包含真实录像内容（其中有录像自带的昵称等身份字段），本项目没有取得可再分发的授权，因此仓库和 Release 都**不再提供资源包**。

请使用你自己有权使用的匹配资源：

```powershell
python tools/resources.py install <授权资源目录>   # 从本地目录安装
python tools/resources.py verify                   # 校验哈希（build.ps1 也会强制校验）
```

没有资源时，便携测试、结构检查与简介工具仍可用；`--diagnose` 与合并/构建会明确报缺失。

资源哈希锁定在 `resource-lock.json`：文本资源按 **LF 规范字节**校验（Windows 换行、`core.autocrlf` 与 GitHub ZIP 下载结果一致），二进制资源逐字节校验。哈希不符会直接拒绝构建，**不会生成假通过的程序**。

缺少资源时：便携测试、结构检查（`tools/maintain.py inspect` / `familyctl.py`）仍可用；`launch.py --diagnose` 会**明确报出缺失的资源并以非零状态退出**；真正需要底板的合并功能不可用。

### 常用命令

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v     # 便携单元测试（无需录像）
.venv\Scripts\python.exe tools/maintain.py inspect my.sav      # 结构检查：版本/帧宽/前导/块/地图/身份
.venv\Scripts\python.exe familyctl.py scan <文件夹> --report local/scan.json   # 家庭聚类（只读）
.venv\Scripts\python.exe launch.py --diagnose                  # 运行时资源自检
.venv\Scripts\python.exe launch.py                             # 图形界面
powershell -ExecutionPolicy Bypass -File build.ps1             # 构建（前置资源已安装）
```

---

## 仓库结构

```text
AGENTS.md               AI 接续维护契约（最重要）
bootstrap.ps1           一键环境 + 资源 + 测试 + 可选构建
build.ps1               Nuitka 单文件构建（含版本/资源/大小校验）
launch.py               GUI / CLI 入口
VERSION                 当前软件版本
qqmerge/                合并运行时：GUI、CLI、三种模式、格式守卫、版本桥接、简介、批量修复
savmerge/               SAV 容器、Profile、尾部事件、外观、原生帧、审计
  codec/                冻结的编解码器（来源与哈希见 PROVENANCE.* / R109_RUNTIME_PINS.json）
  data/                 物品类别对照表
tools/
  maintain.py           结构检查 / 合并验证 / 回归矩阵
  resources.py          资源安装与校验
  familyctl.py（根级）   家族调查与实验候选（研究入口）
tests/                  便携单元测试（不依赖真实录像）
docs/
  FORMAT.md             SAV 结构与模块地图
  MAINTAIN.md           接续维护、验证与发布流程
  KNOWLEDGE/            逆向知识库（容器/版本/帧/身份/外观/失败实验/未解问题）
  ACCEPTANCE.md         本次停更交接的验收记录
  RELEASE_HISTORY.md    版本与维护历史
```

---

## 验证与诚实的边界

- 测试分两层：**STATIC_PASS**（源码/冻结 EXE 能生成结构合法、可重新解析、审计通过的输出）与 **GAMEPLAY_PASS**（在游戏客户端里实际播放成功）。
- 静态通过**不等于**实机能播放。没有实机证据的功能一律标注待确认，不会写成"已验证"。
- v0.8.17 的 v61 单人支持：**同时起步已实机播放通过**；同时过线 / 皮筋拉回与 v61 多人仍未实机确认。v34/v35、v37/v47/v53/v55 的历史链路有实机反馈记录（见 `docs/RELEASE_HISTORY.md`）。
- 2026-11-29 起，**全部 Release 的 EXE（v0.8.10–v0.8.17）都已用去隐私资源重建**（版本号不变，含固定录像身份字段替换）；请以 Releases 页面当前附件与 SHA-256 为准，旧构建哈希不再适用。
- 已知限制（普通小喷/氮气的结算口径、动态场景几何、部分多人影子归属等）在 [FEATURES.md](FEATURES.md) 与 [docs/KNOWLEDGE/OPEN_QUESTIONS.md](docs/KNOWLEDGE/OPEN_QUESTIONS.md) 中逐条列出。

---

## 许可与贡献

- 代码：MIT（[LICENSE](LICENSE)）；第三方编解码器与游戏内容边界见 [NOTICE.md](NOTICE.md)。
- 欢迎 Fork、二次开发、独立发布；衍生项目请保留版权与许可声明，不要暗示获得原作者背书。
- 原作者已停止维护，不再承诺响应时间；Issue / PR 由后续维护者按自己的节奏处理。
- 提交代码前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，尤其是"不要提交真实录像"的隐私要求。

**免责声明**：本项目是非官方离线工具，与腾讯及 QQ飞车运营方无隶属关系。合并产物仅用于本机回放分析，不代表真实比赛成绩，请勿用于任何认证或排名用途。
