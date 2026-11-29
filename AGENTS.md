# AGENTS.md — 接续维护契约

本文件是任何 AI（DSH / Codex / Claude Code / 其它具备本地文件与终端能力的工具）进入本仓库后的**唯一任务入口**。人也可以按它执行。

项目已停止原作者主动维护。你面对的是一个**可独立运行、可独立构建、可独立研究**的仓库：不要依赖原作者的聊天记录、个人目录或某个 AI 产品；一切以本仓库代码、`docs/` 与用户提供的真实样本为准。

## 0. 三句话任务模板

用户通常只说一句，按对应流程执行：

1. **适配新/旧录像格式**
   > 按 AGENTS.md 接续维护，适配我提供的 QQ飞车 SAV 录像。
   → 走 §3 全流程，产出"实验候选 + 报告"，实机确认前不标稳定。

2. **修一个具体问题**
   > 按 AGENTS.md 修一下：<现象/复现步骤/样本路径>。
   → 复现 → 最小修复 → 全量回归 → 构建 → 报告；不改无关行为。

3. **构建/发布**
   > 按 AGENTS.md 打一个 vX.Y.Z 版本。
   → 改 VERSION/标题/CHANGELOG/支持矩阵 → 回归 → 构建 → 生成发布清单；**只有用户明确要求且授权资源边界已确认时才推送/发 Release**。

## 1. 铁律（违反即视为任务失败）

- **不伪造证据**：没有在游戏客户端里实际播放成功的，不得写 `GAMEPLAY_PASS`；可以写 `STATIC_PASS`、`GAMEPLAY_PENDING`、`SKIP`、`FAIL`。
- **不覆盖原始录像**：所有写操作进临时目录或用户指定目录；结束前核对源文件 SHA-256 未变。
- **不靠"放宽校验"制造兼容**：不允许关掉守卫、改版本号绕过白名单、随便替换底板、跳过哈希校验来让新格式"通过"。
- **不擅自上传**：不把用户录像、真实昵称、本机路径、账号/密钥推到任何地方；发布由用户明确授权。
- **不改许可与历史**：不替换 LICENSE、不改写历史版本说明、不删除旧 Release。
- **不提交个人信息**：报告、Issue、提交信息里一律用匿名占位符（`sample-A`、`vNN`、`<entity>`）。
- **不做真实比赛认证**：合并产物仅用于离线回放分析，不用于排名或认证，不替用户伪造身份。

## 2. 先读什么（按顺序，10 分钟）

1. 本文件。
2. `docs/FORMAT.md` —— 容器、块、帧、版本家族、模块地图。
3. `docs/MAINTAIN.md` —— 验证、回归、构建、发布流程。
4. `docs/KNOWLEDGE/` —— 已沉淀的逆向知识：`SAV_CONTAINER.md`、`VERSIONS_AND_FAMILIES.md`、`MOTION_FRAMES.md`、`IDENTITY_AND_EVENTS.md`、`APPEARANCE.md`、`CLOCK_AND_SECONDARY.md`、`MERGE_MODES.md`、`FAILED_EXPERIMENTS.md`、`OPEN_QUESTIONS.md`。
5. `docs/RELEASE_HISTORY.md` —— 每个版本做了什么、哪些已实机确认。
6. `FEATURES.md` —— 面向用户的功能与限制。

**先查知识库再动手**：`OPEN_QUESTIONS.md` 里可能已经写明你要查的事；`FAILED_EXPERIMENTS.md` 里可能已经证明某条路走不通。

## 3. 格式适配流程（核心工作流）

### 3.1 环境

```powershell
powershell -ExecutionPolicy Bypass -File bootstrap.ps1        # 建环境+取资源+测试（可加 -SkipResources / -ResourceDir）
.venv\Scripts\python.exe tools/resources.py verify             # 合并功能需要的两份资源
```

### 3.2 识别真实结构（禁止先猜版本）

```powershell
python tools/maintain.py inspect <新样本.sav> [<已支持同图样本.sav>]
python familyctl.py inspect <新样本.sav>
python familyctl.py scan <文件夹> --report local/scan.json     # 多份样本聚类
```

记录并写进报告（不要贴路径/昵称）：

- 公共头 255B 关键字段：版本号、录制日期、简介、6 个 Profile 长度。
- Profile 实际长度、人数（旧前导 +68 / 现代 +74）、描述符、地图 ID。
- 前导长度与结构（267/272/350/422……），块表：kind 集合、长度、509/511/513 vs 1500/1501。
- 运动帧宽度、帧数、时间戳范围、actor、辅助时钟 185/193。
- 尾部五类事件数组、外观块、身份链（Profile 实体 ↔ 513 ↔ 57B）。
- 至少一份**同地图已支持样本**做对照；没有对照就只能做"只读结构结论"，不能接合并。

### 3.3 判断是否可复用已有家族

按**帧宽 + 前导 + 块结构**归族，不按版本号：

- 137B → `legacy_v2020.py`；141B → `legacy_v37.py`；218B → `legacy_v47.py`；230B → `legacy_v53/55/61` 的既有结构。
- 指纹与置信度见 `qqmerge/format_fingerprint.py` 与 `docs/KNOWLEDGE/VERSIONS_AND_FAMILIES.md`。
- 只有**逐字段等价**才能复用；"长度一样"不等于结构一样。

### 3.4 实现最小适配器

- 新建或扩展 `qqmerge/legacy_vNN.py`：**只在内存**把源结构转换成合并内核使用的视图；原文件只读；转换必须可逆（输出仍保留原版本号与原始未知字节）。
- 接入顺序：`format_guard`（准入）→ `player_view`（玩家选择）→ `pipeline`（合并）→ `map_picker`（同图筛选）→ `format_fingerprint`（研究识别）→ `gui/cli`。
- 多人证据不足时，**不要**动 `legacy_clock.py` / `clock_repair.py` / `repair_batch.py`。
- 保留未知字节、保留原采样节奏；禁止插帧、缩放时间轴、改毫秒绕过问题。
- 负例同样重要：错误 actor、非零扩展、缺实体、超长/截断必须被明确拒绝。

### 3.5 证明它正确

- 原文件 SHA-256 前后不变。
- 转换可逆：从输出能恢复出与输入等价的原始结构（或逐字节回归原版本）。
- 逐帧：时间戳单调、姿态守恒、事件与外观数量一致。
- 容器往返：`Container.read(x).build() == x`；审计 `savmerge.audit.audit()` 通过。
- 负例拒绝。

### 3.6 回归（必须全跑）

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe tools/maintain.py regress local/fixtures.json            # 源码路径
.venv\Scripts\python.exe tools/maintain.py regress local/fixtures.json --exe dist/QQSpeed_Merger_vX.Y.Z.exe
```

矩阵：三种模式 × 各已支持版本（含跨版本）× 同地图；多人选人；同成绩身份；地图名；独立简介；副视角修复与批量修复（成功/失败/取消/重名/坏文件）；GUI 与 EXE 行为一致。缺样本的项写 `SKIP`，不许写成 PASS。

### 3.7 构建与候选

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

产物 `dist/QQSpeed_Merger_vX.Y.Z.exe`（< 99 MB，单文件，离线）。生成实机候选时写入用户指定目录，文件名带版本与标注，绝不覆盖原录像。

### 3.8 报告模板（贴给用户）

```
结论：STATIC_PASS / GAMEPLAY_PENDING / GAMEPLAY_PASS / FAIL（逐项）
样本：<匿名编号>，版本 vNN，帧宽 NNB，前导 NB，地图 ID <id>，人数 N，帧数 N
对照：<已支持样本编号>（同地图）
改动：文件列表 + 一句话说明；是否新增适配器
证据：源 SHA 未变 / 往返一致 / 逐帧检查 / 负例 / 回归 N 项
需要用户做：把 <候选文件> 放进游戏录像目录并播放，反馈双人列表/排序/视角/轨迹/喷气/外观/闪退
剩余风险：<未覆盖的变体>
```

## 4. 状态词与升级规则

| 状态 | 含义 |
| --- | --- |
| `STATIC_PASS` | 源码/EXE 生成的文件结构合法、可重解析、审计通过 |
| `GAMEPLAY_PENDING` | 已生成候选，等待用户实机反馈 |
| `GAMEPLAY_PASS` | 用户报告在游戏里实际播放成功（注明地图/模式/版本） |
| `FAIL` | 明确失败，附原因与证据 |
| `SKIP` | 缺样本/缺环境，未验证 |

只有用户的实机反馈能升级到 `GAMEPLAY_PASS`；自己的静态测试永远不能升级。

## 5. 资源与发布纪律

- 合并需要 `native_double.sav.z` / `rose_reference.sav.z`；它们不在 git 里。
  - `python tools/resources.py install <你有权使用的目录>`（仓库不公开分发这两份录像）
  - `python tools/resources.py fetch --url <你自己的私有源>`（可选，校验仍强制）
  - 哈希锁定在 `resource-lock.json`，`build.ps1` 强制校验；不得跳过。
- 发布前：`tools/resources.py verify`、全量回归、版本三处同步（`VERSION`、`gui.py` 标题、`launch.py` 日志）、`CHANGELOG.md` 与支持矩阵更新。
- `tools/maintain.py regress` 覆盖的是合并矩阵、副视角批量修复与独立简介；GUI 交互、取消、坏文件隔离、重名保护等仍需专用测试或人工核对，不要把它当成"全量自动化"。
- 发布打 `vX.Y.Z` 标签并指向源码提交；交接/收尾类文档提交另打 `vX.Y.Z-final`，让使用者能明确取到最终可构建源码。
- 不覆盖旧 EXE / 旧 Release；Tag 用 `vX.Y.Z`；Release 说明只写本版变化，不贴附件清单，不写维护政策套话。
- 涉及再分发新素材（游戏资源、他人录像）时，必须交由用户确认权利。

## 6. 知识库维护

- 新发现的结构事实写进 `docs/KNOWLEDGE/` 对应文档，并标注证据等级：`[确认] / [推断] / [假设] / [失败]`。
- 走不通的方向写进 `FAILED_EXPERIMENTS.md`，附"为什么失败"，避免后人重走。
- 未解决问题写进 `OPEN_QUESTIONS.md`，并给出下一步取证建议。
- 不要把整个逆向工程的原始数据、路径清单、真实样本搬进仓库；只保留结论与可复现方法。

## 7. 常用命令速查

```powershell
python launch.py                       # GUI
python launch.py --diagnose            # 资源/环境自检
python tools/maintain.py inspect a.sav # 只读结构检查
python familyctl.py scan <dir> --report local/scan.json
python -m unittest discover -s tests -v
powershell -File build.ps1
python descriptionctl.py ...           # 独立简介工具
```
