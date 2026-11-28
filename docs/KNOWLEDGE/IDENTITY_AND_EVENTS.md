# 身份链、成绩绑定与尾部事件结构

> 图例：`[确认]` 有源码或字节级证据、可复现 ｜ `[推断]` 由多条确认事实推出、尚无单点证伪 ｜ `[假设]` 未验证假设，**不得**当结论 ｜ `[失败]` 已被实验或实机否定
> 证据等级沿用项目台账：L1 文件字节 / L2 受控实验 / L3 游戏实机 / L4 已复现。下文描述的是「已被多份真实样本验证过的 v55 结构」，不是任何未来版本的规范。

## 1. 四类身份载体 + actor 表（顺序互不相同）

| 层 | 位置 | 关键字段 | 依据 |
|---|---|---|---|
| Profile（每玩家一段） | 容器 head 后 6 段变长 blob | 昵称、25B 装备表、trailer entity | `savmerge/sav.py::parse_profile` `[确认]` |
| 描述符 Descriptor | `prefix[75+24*i]`，24B | 首 u32「成绩关联值」、20B 昵称 | `sav.py::descriptor/desc_uid/desc_nick` `[确认]` |
| 513 加密块明文 | 成对 BE u32（entity, 成绩关联值） | 无昵称、无车 | `sav.py::pairs_513` `[确认]` |
| 57B 状态表 | `state[0xDB]` 数量、`0xDC` 起 57B/条 | +0 entity、+4 car_state_id | `sav.py::state57` `[确认]` |
| actor | 运动帧 +4，小整数 | 索引 `state[0x31+4*(a-1)]` | `qqmerge/player_view.py::_mapping` `[确认]` |

`[确认]` 三处顺序不同是这条链最容易踩的坑：Profile 槽位顺序、描述符槽位顺序、帧段顺序互不保证一致（R76 核心录像问题总表 F-003；`native.py::ACTOR_ORDER=(4,3)` 记录内置双人底板首段是 actor 4）。任何「第 N 个 Profile 就是第 N 个玩家」的写法都是错的。

## 2. Profile 内部布局（偏移按声明长度算，不按版本号写死）

- `[0:2]` BE u16 = 块0 长度 l0；`[l0:l0+2]` BE u16 = 块1 长度 l1；随后 1B flag；随后 u16le 装备条数 count；随后 `25*count` 条记录；其余为 trailer（`parse_profile`）`[确认]`
- 昵称 `[2:20]`（18B GBK、NUL 终止，`NICK_OFF/NICK_LEN`）`[确认]`
- 已验证样本里 `l0+l1=337`：flag 在 337、count u16le 在 338、记录区 340 起、trailer = `340+25*count`（R76 事实表 F-005，132 份 Profile；`pipeline.py` 里 340 是硬编码常量，但只对这份固定 Profile 语法成立）`[确认]`
- trailer：`trailer+3` BE u32 = 玩家 entity，`trailer+7` BE u32 = 宠物 item 引用（`TRAILER_ENTITY_OFF/TRAILER_PET_OFF`）`[确认]`；两个值同为 0 表示「未知」，审计允许 0 但不允许指向不存在的玩家（`audit.py` D8）
- flag 字节语义 `[假设]`：解析器只读取不解释，无样本对照

## 3. 描述符区 = 前导区，不是固定长度

- 玩家数读 `prefix[74]`；prefix 总长 = `75 + 24*players + 251`（`sav.py` `PREFIX_FIXED_TAIL=251`；`format_guard.py` 用同一式子做越界检查）`[确认]`
- 地图 ID：`prefix[37:39]` LE u16；同一地图 ID 另存于 `state[4:8]` LE u32，两处必须一致才有意义（`native.py`、`audit.py` D2/MAP-001）`[确认]`
- `prefix[44]` 起 6 个 LE u32 = 每段运动帧行数表；v55 双段样本里 `sum(表) == 容器行数` 且按段排序相等（`audit.py` D3）。旧单段样本存在不满足者，审计对单段样本降级为 NOT_APPLICABLE `[确认]`
- `prefix[232+24*players]` 起是镜像区（`MIRROR_BASE/MIRROR_LEN=68`），本项目不写只搬 `[假设]`

## 4. 描述符首个 u32 是「成绩关联值」，不是账号 UID

- `[确认]`「该字段随赛道/成绩量级变化、同一玩家不同场次不同」的实物反证：同一玩家两场同图录像分别为 2:09.703 与 2:07.813 量级；另一玩家在不同地图分别约 130.6s / 85.5s（R102_UID字段冲突_无源文件排查记录.md §"对含义的实物反证"）。另有同一场比赛两名不同玩家该字段完全相同，而按运动帧推算的成绩两人只差几十毫秒（R103_…同成绩冲突深入调查与实验记录.md §1）
- `[确认]` 因此「同分 = 同一个人」是错误建模，v0.8.12 及以前确实据此直接拒绝合并（`pipeline.py::merge_pair` 旧检查 + `audit.py` D10 `descriptor_uids_distinct`）。v0.8.14 改为：以 **Profile trailer entity** 为主键，再回到 513 里查同 entity 的那一对（`sav.py::identity()` 注释与实现；`docs/RELEASE_HISTORY.md` R104 条目；`FEATURES.md`「两人的成绩恰好相同时也分得清」）
- `[确认]` 保留原值：不改成绩、不 +1ms、不随机造 UID（R102 §"面向后续修复的优先方案" 第 3 条；R103 §3 "两人都不改"）
- `[假设]` 该 u32 的官方语义仍未完全定名：可能是「成绩毫秒」或「成绩相关时间量」，与按帧推算的 GUI 成绩可差约 0.5 秒（R102 同一节），不宜写成「就是成绩」
- `[确认]` 生成器把目标值写入描述符的同时必须同步 513 明文，否则列表身份会残留旧值（`pipeline.py` 513 重写段）
- `[确认]` 内置底板里 513 的两个「实体→值」绑定槽固定在明文 `+5` 与 `+204`，缺唯一槽即报错（`pipeline.py`）。这两个偏移是**这份底板**的观察结论，换底板必须重测 `[假设]`

## 5. 同成绩绑定的一对一校验与歧义拒绝（五道门，缺一不可）

1. `sav.py::identity()`：先要求「Profile 自己的 trailer entity + 描述符值」能在 513 里命中**恰好一条**；命中 1 条才写 `identity_source='profile entity + 513 score match'`。命中 0 条时仅在描述符值是唯一候选时回退，绝不「取第一条」
2. `player_view.py::_mapping()`：同分时只允许用「该 entity 所属 Profile 的昵称」去消歧；仍不唯一则把原因塞进 `reasons`，该玩家 `eligible=False`
3. `player_view.py::select()`：`reasons` 非空直接 `SelectionError('所选玩家不可完整提取：…')`
4. `audit.py` D10：值重复时不再简单 FAIL，而是要求「昵称唯一 + entity 唯一 + 513 实体↔值一一对应 + 两 Profile 实体与 57B 实体一致 + 每个 racer 的 `identity_source` 必须是 entity 主路径」全部成立；这就是 `duplicate_score_entity_binding`
5. `pipeline.py`：记录 `source_descriptor_score_tie`，输出前再按「Profile 实体 → 513 槽」复查每个玩家的 UID

`[确认]` 反向破坏已在 R103 §4 验证：把第二个描述符昵称改成第一个 → 审计 FAIL；把 513 第二个实体值改成 +1 而描述符不改 → 同一门禁 FAIL。`[失败]` 「无条件跳过 D10」会让两份 Profile 都被绑到第一名玩家实体（R102 复现步骤 4、R103 §2）。

## 6. 尾部段结构（walker 不假设顺序）

```
tail = <lead 原始字节> [ 每玩家槽：section | block | records ] <trailer 原始字节>
section : entity u32le + 五类计数数组（步长 5/9/24/8/8，各自 u32le 计数在前）
block   : 0x00000000, 0x00000001, entity, car, 5×u32 槽位      → 36B
records : 25B 头（+21 处 u16 记录数）+ count × 85B 记录
```

- `[确认]` 常量：`NODE_STRIDES=(5,9,24,8,8)`、`BLOCK_LEN=36`、`AFTER_BLOCK_LEN=25`、`REC_COUNT_OFF=21`、`RECORD_LEN=85`（`savmerge/tail.py`）
- `[确认]` section 合法性靠自校验：5B 数组每条第 5 字节必须是 0/1、总数非空、数组长度是步长整数倍；block 靠 `0,1` 魔数 + `entities` 白名单 + `1000<=car<=0x7FFFFFFF`；records 靠 count≤4096 且不越界。**没有校验和的段一律作为 `raw` 原样保留**，因此 `build_tail(parse_tail(x))==x` 恒成立——任何误解析表现为 offset 错或节点缺失，不会静默改写字节
- `[确认]` `75B 记录组` 里 `+0` = entity（写入时被改成目标实体），`+80` = u32 时间（随玩家时间位移平移），头部 `+21` 的 u16 计数必须同步（`native.py` records 移植段注释）
- `[推断]` 尾部段是「按玩家分槽」的，不是按时间交错；`audit.py` D9 要求 section 实体集合等于 57B 实体集合且不重复、block 的 car 与 57B 的 car 一致
- `[确认]` v37/v34 的 36B 外观块位置不同（在 `tail+24`、section 之前），桥接时把块搬到 section 之后并插入 25×`0xFF` 占位以满足新语法（`qqmerge/legacy_v37.py::experimental_view`），而不是照着新语法重新解释旧字节

## 7. 五类事件数组的已知语义与禁区

- `[确认]` 只有步长 5 与 9 的数组在 `+0` 带 u32 小端时间，时间平移只允许作用于这两类（`tail.py::shift_section_times`）；24/8/8 三类的字段语义未定
- `[确认]` 5B 数组 = `{u32 ms, u8 0/1}`，严格 1→0 成对（全库 32 份样本共 1826 对；1P 样本 84 条 = 42 对）。客户端反汇编里 `RecordPlaybackSoundController` 用同形表驱动：`flag 1 → playSound(soundId 0x38b, loop)`，`flag 0 → 停止`，日志串 `[MultiRecordPlayback][Audio] drift event skipped cursor=%u`（`AUDIO-001` README §10.2）`[确认]`（L2 静态 + 结构同形）
- `[推断]` 5B 即「漂移类持续音的开/关事件」；但「哪名玩家的」仍需 57B/实体归属，且 6 人样本里事件与漂移窗口的重合度显著分散（AUDIO-001 §4 全样本精确率中位数 0.61），不能反推「5B 就是漂移判定」
- `[确认]` 9B 数组 = `{u32 time, u8 flag, float}`，float 集中在 2001.0 / 1.0 / 777.0，不是时间/速度量纲；`[假设]` 与氮气类事件有关（同一反汇编里有「initial no2 sound」日志，但未证明该表就是它）
- `[假设]` 8B 数组可能是 `(u32 time, u32 entity)` 对（AUDIO-001 §13.5 提到 `arr4` 的（时间, entity）用途）；24B 数组语义完全未知
- `[失败]` 用事件注入（改 5B flag / 插 1→0 对）去验证链路：三次实机投放全静音，且「看录像」链路本身不产生音频（AUDIO-001 §15.2/§17.1），注入类实验不能再当证据

## 8. 多人录像里「选哪个玩家」的规则

- `[确认]` 帧段推导：连续相同的 `frames[+4]` 是一个段（`native.segments`）；`format_guard.py` 额外要求同一 actor 的段必须连续、actor ∈ (0,64]、同 actor 时间不得倒退
- `[确认]` 单人（players==1）走快速路径：不要求 509、不要求 513，`select()` 也要求恰好 1 段
- `[确认]` 多人必须显式指定 actor；`_mapping()` 要求该段同时满足：entity 属 57B 表、513 里该 entity 恰好一条、有 trailer entity 匹配的 Profile、tail 里该 entity 有 section、有 block。任一条不满足 → `eligible=False` 并列出中文原因
- `[确认]` 显示名优先取「用成绩值唯一定位到的描述符昵称」，同分时才用 Profile 昵称；两者冲突时以 `_mapping` 的消歧结果为准，不做「取第一个」
- `[确认]` 列表排序：可选的在前 → 已完赛优先 → 成绩升序 → actor 升序（`player_view.py::choices`）
- `[确认]` 成绩计算用「该玩家自己的首次过线 − 该玩家自己的起步」，不是文件终点、不是整体时长：`_score_ms()` 取段内第一处 `frames[+36]` f32 ≤ 0 的行，再减 `native.first_movement_row()` 的起步时刻；未完赛返回 `None` → 显示「未完赛」`[确认]`（偏移 `+36` 是代码事实，该 float 的语义 `[假设]`）
- `[确认]` 选中后生成 `RacerView` 是内存投影：`state[0xDB]=1`、把该玩家的 57B 记录拷进第一条、只切该段帧、只留该 Profile；源文件不被改写、header 时钟保留。`[推断]` 因此下游 runner 必须按「起步时刻」而不是「header 起点」对齐，否则会出现整段提前/滞后（与 R76 MERGE-001 的 M1「提前起跑」同源，见 FAILED_EXPERIMENTS F-03）
- `[确认]` 摄像机（默认视角）不通过改 actor 编号或换 head 主人来切换：`pipeline.py` 明确保留底板的 actor/entity 映射与回放摄像机
