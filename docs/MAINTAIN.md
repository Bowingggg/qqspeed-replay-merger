# 接续维护、验证与发布流程

配合根目录 `AGENTS.md` 使用。本文是操作手册，AGENTS.md 是纪律与流程契约。

## 1. 第一次拿到仓库

```powershell
git clone https://github.com/Bowingggg/qqspeed-replay-merger.git
cd qqspeed-replay-merger
powershell -ExecutionPolicy Bypass -File bootstrap.ps1   # 加 -SkipResources 可只建环境+跑测试；-ResourceDir 用自有授权资源
```

无资源时也可以完成：便携测试、`launch.py --diagnose` 之外的静态检查、`tools/maintain.py inspect`、`familyctl.py scan`、简介工具。

需要合并功能时再准备资源（见 NOTICE.md）：

```powershell
python tools/resources.py install <你有权使用的目录>   # 仓库不公开分发录像资源
python tools/resources.py verify
```

## 2. 只读检查一份新录像

```powershell
python tools/maintain.py inspect <新.sav> <同图已支持.sav>
python familyctl.py inspect <新.sav>
```

输出会包含：版本号、字节数、SHA（本地报告用，不要公开）、指纹（帧宽/块/人数/置信度）、生产守卫结果、简介容量。

## 3. 判定与适配

- 先按 `docs/KNOWLEDGE/VERSIONS_AND_FAMILIES.md` 判断是否属于已知家族。
- 已知家族：直接 `python tools/maintain.py verify a.sav b.sav`（多人加 `--actor1/--actor2`）。
- 未知家族：先补证据（前导、块、帧宽、身份链、事件、外观），再写 `qqmerge/legacy_vNN.py` 最小适配器，接入 `format_guard → player_view → pipeline → map_picker → format_fingerprint → gui/cli`。
- 研究入口 `familyctl.py candidate ... --allow-new-header` 只用于生成**实验候选**，不代表正式支持；正式支持必须走 `format_guard`。

## 4. 回归矩阵

```powershell
python -m unittest discover -s tests -v
python tools/maintain.py regress local/fixtures.json
python tools/maintain.py regress local/fixtures.json --exe dist/QQSpeed_Merger_vX.Y.Z.exe
```

`local/fixtures.json` 结构见 `fixtures.example.json`：

```json
{
  "pairs":      [{"a": "fixtures/new.sav", "b": "fixtures/known.sav", "actor1": null, "actor2": null}],
  "repairs":    ["fixtures/multiplayer.sav"],
  "descriptions": ["fixtures/old.sav"]
}
```

`regress` 自动覆盖：合并矩阵（三种模式 × 给定配对）、副视角修复、独立简介。多人选人、同成绩身份、地图名、批量修复的失败/取消/重名/坏文件隔离、GUI 与 EXE 一致性需要专用测试或人工核对；没有对应测试的项标 `SKIP`，不要写成 PASS。源文件 SHA 不变是硬性要求。

## 5. 构建

```powershell
python tools/resources.py verify
python launch.py --diagnose
powershell -ExecutionPolicy Bypass -File build.ps1
```

构建脚本会校验：资源哈希、`VERSION` 与 GUI/launch 版本号一致、EXE < 99 MB，最后打印 SHA-256 与文件版本。

## 6. 发布

1. 更新 `VERSION`、`qqmerge/gui.py` 标题、`launch.py` 日志、`CHANGELOG.md`、`README.md` 支持矩阵。
2. 全量回归 + 构建 + `--diagnose`。
3. 生成实验候选时写入用户指定目录；文件名带版本与标注，不覆盖原录像。
4. Release 说明只写本版变化；不贴附件清单、不写维护政策套话、不写未验证的实机结论。
5. 新 Tag `vX.Y.Z` 指向源码提交；交接/收尾文档提交另打 `vX.Y.Z-final`。不覆盖历史 Tag/Release；**不发布录像资源包**，只上传 EXE 与版本说明。
6. 发布后核对：页面可访问、附件可下载、SHA-256 与本地一致、`releases/latest` 指向新版本。

## 7. 状态记录

所有报告、Issue、CHANGELOG 使用统一状态词：`STATIC_PASS` / `GAMEPLAY_PENDING` / `GAMEPLAY_PASS` / `FAIL` / `SKIP`。只有用户实机反馈能升级到 `GAMEPLAY_PASS`。

## 8. 资源与权利

- 两份固定录像资源不在 git 中；`tools/resources.py` 负责安装与校验，`resource-lock.json` 锁定哈希。
- 游戏内容、第三方编解码器与资源的边界见 `NOTICE.md`；新增第三方素材前必须确认再分发权利。
- 不要把真实录像、路径、昵称、账号信息提交到仓库或 Issue。
