# SAV 格式维护地图（基线 R109 / 软件 v0.8.17）

本文是"改代码前先看哪"的地图，不是格式规范。所有数值为字节，来自已验证样本；未来版本可能不同。
更细的逆向知识在 `docs/KNOWLEDGE/`。

## 1. 版本家族速查

| SAV 版本 | 运动帧 | 单人前导 | 合并支持 |
| --- | ---: | ---: | --- |
| v12 | 89 | 未维护 | 不支持；仅通用简介可尝试 |
| v34 | 137 | 267 | 单人（补齐到 141 → 230 视图） |
| v35 | 137 | 272 | 单人 |
| v37 | 141 | 272 | 单人 |
| v47 | 218 | 350 | 单人 |
| v53 | 230 | 350 | 仅结构已验证的单人 |
| v55 | 230 | 350 | 单人 / 多人 |
| v61 | 230 | 422 | 已测单人结构（1500/1501），同时起步已实机通过 |

判定按**帧宽 + 前导 + 块结构**，不按版本号。详见 `docs/KNOWLEDGE/VERSIONS_AND_FAMILIES.md`。

## 2. 容器骨架

- 通用头 255B：版本 +0，录制日期 +28（6×u16LE），时钟 +42/+46，简介 0x48..0xC7（GBK/NUL，127 字节有效），其后 16 字节密钥（不可动），+216 起六个 Profile 长度。
- Profile 区（6 条：玩家资料、车辆、装备等）。
- 前缀区：Profile 结束后 +37 地图 ID；人数在旧短前导 +68、现代前导 +74；描述符 24B（首个 u32 是成绩关联值、随后昵称），**不是账户 UID**。现代前导长度 = 75 + 24×N + 251。
- 块表：块数，然后 (kind, aux, length, payload) 若干；常见 509/511/513 与 1500/1501 两类，语义不同不可混用。
- 运动数据：帧数 + N×帧（宽度随家族）。
- 尾部：五类事件数组、车辆外观块、记录表。

加密块必须用 `savmerge/codec/` 的冻结实现解码，禁止猜测明文。

## 3. 运动帧

- 230B：+0 主时钟，+4 actor，+8 四元数 A，+24 坐标 A，+36 剩余距离，+40 速度，+52 接触状态，+56 集气，+60..67 输入字节，+145 四元数 B，+161 坐标 B，+173 速度，+185/+193 双 64 位辅助时钟，+218 行号。
- 137B/141B/218B 旧帧：核心字段位置相近但整体更短；转换策略见 `qqmerge/legacy_v2020.py`、`legacy_v37.py`、`legacy_v47.py`。
- v34/35：137B → 141B 补 4 个零字节，v34 额外前导 5 个零字节，再复用 v37 投影。
- v47：218B → 230B 适配。
- v53：结构检查通过时虚拟成 v55。
- v61：前导 350→422（新增 72B 全零），六个 Profile 各 +6B，1500 密文 280/明文 265 不变，1501 密文 40→48、明文 29→37；严格桥接、保留其余全部原始字节。单样本，不能推断所有 v61 变体；同图合并的同时起步模式已实机播放通过，同时过线 / 皮筋拉回与多人结构仍未实机确认。
- 原文件永远只读；合并输出统一为 v55 双人容器。

## 4. 身份与事件

- 身份链：Profile 真实 entity、actor、509 状态、513 成绩匹配、尾部五类事件及外观。
- **同成绩不等于同一玩家**：v0.8.14 起按 Profile 实体 / 509 状态实体 / 513 成绩记录一一核对；歧义必须报错，不能静默绑第一个实体。
- 部分单人 1500 的 state57 为空，按 Profile 实体定位尾部。
- 地图匹配使用 SAV 内 GameMapID，不用"资源 ID+100"或文件名推定。

## 5. 三种模式与副视角

- 同时起步：只做整体时间平移（逐帧比对证明只有时间列与 actor 变化）。
- 同时过线：在起步静止帧处插入保持帧，让快车等待；随后整体后移。
- 皮筋拉回：领先方播放头回退，不重播片段；受上限与去抖约束。
- 副视角修复：只允许副玩家 +0 的 4 字节时间戳变化，不增删帧、不缩放时间轴；主/备时钟选择与严格递增投影见 `clock_repair.py`、`legacy_clock.py`；批量入口 `repair_batch.py`。

## 6. 模块导航

| 模块 | 职责 |
| --- | --- |
| `savmerge/sav.py` | 容器、Profile、身份、简介偏移 |
| `savmerge/tail.py` | 五类事件数组、外观块、记录表 |
| `savmerge/native.py` | 运动行解析、按 actor 分段、行数 |
| `savmerge/audit.py` | 输出审计门禁 |
| `savmerge/appearance.py` | 外观/装备/换车解析 |
| `qqmerge/format_guard.py` | 正式准入（含未知帧宽拒绝） |
| `qqmerge/format_fingerprint.py` | 结构指纹（研究用） |
| `qqmerge/legacy_v*.py` | 各家族到 230B 视图的桥接 |
| `qqmerge/player_view.py` | 多人录像玩家选择与成绩 |
| `qqmerge/pipeline.py` | 合并主流程 |
| `qqmerge/clock_repair.py`、`legacy_clock.py` | 副视角时间轴 |
| `qqmerge/repair_batch.py` | 批量修复与失败隔离 |
| `qqmerge/replay_description.py` | 简介读写（0x48..0xC7） |
| `qqmerge/map_names.py` | 地图显示名（内置 437 条 + 本地覆盖） |
| `qqmerge/output.py` | 命名、原子写入、回读校验 |
| `qqmerge/gui.py`、`cli.py` | 入口 |
| `qqmerge/family_merge.py`、`family_router.py` | 实验路由（非正式入口） |
| `qqmerge/secondary_repair.py` | 历史模块，运行时未引用（保留作知识） |

## 7. 资源

- `qqmerge/resources/asset_manifest.json`：底板/参考件哈希与契约（随源码提交）。
- `qqmerge/resources/official_game_maps.json`：地图显示名对照（随源码提交，可选）。
- `qqmerge/resources/native_double.sav.z`、`rose_reference.sav.z`：合并必需，**不随源码提交**，由 `tools/resources.py` 安装（见 NOTICE.md）。
- `savmerge/data/item_classes.json`：物品类别对照（随源码提交，可选，仅诊断显示）。
- 合并资源校验在 `qqmerge/embedded_assets.py`；`python launch.py --diagnose` 会自检。
