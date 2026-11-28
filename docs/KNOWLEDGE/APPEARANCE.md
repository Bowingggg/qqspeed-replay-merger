# 外观：四部位、皮肤、换车一致性与宠物槽

> 图例：`[确认]` 有源码或字节级证据、可复现 ｜ `[推断]` 由多条确认事实推出、尚无单点证伪 ｜ `[假设]` 未验证假设，**不得**当结论 ｜ `[失败]` 已被实验或实机否定
> 证据等级：L1 文件字节 / L2 受控实验 / L3 游戏实机 / L4 已复现。外观是四个独立的东西，合并时禁止把它们折叠成一个「换装」概念（`savmerge/appearance.py` 模块 docstring）。

## 1. 每玩家外观块的位置与字段（36B）

```
block = 0x00000000 (4B) | 0x00000001 (4B) | entity (u32le) | car (u32le)
        | +16 head  | +20 back  | +24 wing  | +28 wheel | +32 kart_new
```

- `[确认]` 由 `savmerge/tail.py::parse_block` 定位：以「`0,1` + entity 白名单 + `1000 <= car <= 0x7FFFFFFF`」为签名，**不依赖 Profile 或 actor 顺序**（R76 核心问题表 IDENT-001：两条不同底板的 P2 块都命中）
- `[确认]` 槽位名与 VFS 资源目录一一对应：+16 `Avatar\car_head_root`、+20 `car_back_root`、+24 `car_wing_root`、+28 `wheel`、+32 `kart_new`（`appearance.py::SLOT_NAMES`；R76 EXT-001 结论）
- `[确认]` 四部位写回在单人受控样本里实机显示成功（EXT-001，全外改候选，L3）；在 6 人样本里只改目标玩家的四个槽位，目标玩家显示四部位全改，**人数与其他玩家是否不变未观察**（EXT-002，L3 仅对外观）
- `[确认]` +32 是独立的「整体皮肤/涂装」通道（`appearance.py` 归类为 `overall skin`），不是第五个外改部位；`[推断]` 皮肤世代从 2021 年起已存在于端游（外观改装历史与v37兼容判断.md 逐条带官方公告链接），因此本项目覆盖的版本距今足够晚、不必为皮肤再往更老版本追溯
- `[假设]` `kart_new` 同时控制「仪表/来源表盘」外观（`pipeline.py` 注释 "kart_new (+32) controls source gauge skin independently of model" 来自 HUD 实验，未有独立实机报告归档）
- `[推断]` 值 0 = 未装备该部位，不是「0 号部件」（受控样本里四槽全 0 的源文件游戏内确实无外改）。代码里「缺槽位」与「槽位为 0」必须分开报告，缺块时不写任何字节（`appearance.py` 的 `block_present`/`reason`）

## 2. 换车必须同时改三处

| 载体 | 字段 | 依据 |
|---|---|---|
| state 57B 表 | `57B[i]+4` LE u32 = `car_state_id` | `sav.py::state57`；`appearance.py::apply_to_container` |
| Profile 装备表 | 25B 记录的 item_id（BE，`+1..+5`） | `sav.py::parse_profile`；`F-004` |
| tail 外观块 | `block+12` LE u32 = car | `tail.py::parse_block` |

- `[确认]` 三处必须一致：`audit.py` D9 直接断言「57B 车号 == block car」，不一致即 FAIL；R76 事实表 F-004 记录换车 = 57B + Profile CAR 记录（+尾段载体），单人/六人/Legacy 三类样本均实机通过（E-001/E-002/E-003）
- `[确认]` 三处漏改的后果是有前例的：某次候选只改了 57B 而 tail 块仍是底板车/皮肤，实机「车辆可见但外观未同步」（R76 MERGE-001 根因段、X-009）；补齐 `block+12` 与 `+32` 后实机通过（C2/E-019）
- `[确认]` Profile 里的 CAR 记录是**按其 item_id 等于旧车号来定位**再改写的（`appearance.py` 用 `car_hits`；`pipeline.py::_patch_appearance` 用 `rec[1:5] in old_cars`）。找不到就把结论写成 `CAR_RECORD_ABSENT` 并只改 509 字段，**不新建记录、不改记录数**
- `[确认]` 记录数/Profile 长度是硬约束：合并输出要求「每条 Profile 的装备条数与原底板一致、总长度一致」，否则拒绝输出（`pipeline.py` 尾部校验；`_equipment_in_place` 的长度检查）
- `[推断]` 客户端可能还有第四处缓存（服务端/账号侧），当前证据不支持也不排除；「三处一致」是**文件内**的最小充分条件

## 3. 25B 装备记录结构

- `[确认]` 步长 25、共 count 条、从 `records_offset` 起；`+0` 类型字节、`+1..+5` BE u32 item_id、`+13` 非零 = 已装备（`appearance.py::read_reference` 的 `equipped`）
- `[确认]` `+18 == 0x20` 是 PET 类记录的掩码（`pipeline.py` 宠物段注释 "PET = source mask 0x20 25B record"）；`[假设]` 其余类型字节取值未系统标定
- `[确认]` 固定参考件（内置单人参考）恰好 16 条记录，合并时被整体覆盖到目标 Profile 的剩余槽位（跳过保留的宠物槽）。参考件不符 16 条即报错（`pipeline.py` 里那条「固定…装备参考结构不匹配」校验；原文含地图名，此处省略）
- `[确认]` 覆盖顺序：`target_slots = 除保留槽外的所有槽`，参考件逐条覆盖前 16 个，**其后槽位保留底板原值**；参考件里若带板车车型记录，只把那条 item_id 改写成目标车（`pipeline.py` `ref_car` 段）
- `[确认]` 目标 Profile 的原始记录数只允许 16 或 20（`pipeline.py` 明确检查），不等于这两个值就中止——这是为了避免「结构通过但单人回放」那类事故
- `[失败]` 把整套 1P Profile 直接替换进双人输出：结构和长度都可能过，但游戏内退化为单人（R76 台账 E-011 / X 系列的历史教训；`pipeline.py` 注释保留该结论）

## 4. 宠物槽：双载体 + 一个保留位

- `[确认]` 宠物选择由两个载体同时表达：Profile trailer `+7` 的 BE u32 item 引用，以及该 item 对应的 25B 记录（`type_byte`/mask `0x20` 且 `raw[18]==0x20`）。两者对不上就拒绝（`pipeline.py` "来源宠物记录与尾部引用不一致"）
- `[确认]` 合并输出把来源宠物记录写进**固定的保留位**（0-based index 6，即第 7 条），并同步 trailer+7；这只在 `len(recs) in (16,20)` 的前提下成立，因为保留位与参考件覆盖区间被刻意错开
- `[确认]` 写入后必须回读校验 Profile 长度未变（`pipeline.py` "宠物注入改变了双人Profile长度"）
- `[确认]` 宠物之后的「 baby 相关字节」不得触碰（`pipeline.py` 注释 "Do not touch any baby-related bytes after +11"）；`pet_baby_battle_state` 在报告里固定为 `UNKNOWN`
- `[假设]` 上阵是否真的生效仍未证实：R76 PET-001 只有「换 ID 后游戏内表现异常」的观察，SP2 实验因源文件四槽位本就为 0 被标 `INVALID_EXPERIMENT`（X-001）

## 5. 板车模式的原理与限制

- `[确认]` 勾选「替换车型为板车」后：`car = 10020`（固定板车车型 ID），四部位槽全部清零，`+32 kart_new` 保留来源值；Profile 里那条板车车型记录被改写成目标车（`pipeline.py` `replace_board` 分支；GUI 文案「替换车型为板车（不勾选则保留原车型与外改）」）
- `[确认]` 报告里同时记录 `gauge_kart_new`、`source_exterior`、`output_exterior`，便于事后判定是「模型被换」还是「皮肤被换」
- `[推断]` 板车模式的实际用途是「统一车型、避免跨车部件 ID 不匹配」：外改四部位是**按车型合法部件集合**取值的，跨车型写入未标定的部件 ID 属于未验证区域（`appearance.py` 把「是否客户端识别/是否适配该车」显式列为 UNKNOWN）
- `[假设]` 板车模式下清空四部位是安全的——这一点只有结构证据（长度不变、字节 allowlist 内变化），没有针对板车模式的实机验收记录
- `[失败]` 「用装备表改外改」和「改 509 的 0x3E0 组当外改总开关」两条老路都已被否定（依据充分、可复现）：7 份受控录像的装备表逐字节相同；R63 三版实机外改仍保留（R76 已排除路线表）

## 6. v37 / v34 旧外观块差异

- `[确认]` 旧版（v34/v35/v37 同类短前导家族）也有 36B 车/外观块，**字段布局相同**，但位置在 `tail+24`、位于事件 section **之前**（`legacy_v37.py` 注释 "In old files the 36B car/skin block is at tail+24"；`legacy_v2020.py` 用同一 `parse_block(tail, 24)` 定位）
- `[确认]` 桥接做法是**搬字节而不是重解释**：把 `tail[24:60]` 搬到 section 之后，并插入 25 字节 `0xFF` 占位，凑成新语法期望的 records 头；随后校验「section 数组逐字节相同 + block 的 car/slots 相同」，任一不符即拒绝（`experimental_view`）
- `[确认]` 旧块里的槽位值**尚未标定**到具体皮肤/外改 ID：已知同一车型的两份旧录像槽位一致、另一份全 0，但不能把「非零槽位」当成「已证明支持某款皮肤」（外观改装历史与v37兼容判断.md §与现有 v37 的关系）
- `[确认]` v34 与 v35 的区别只在玩家前导（单人 267 vs 272），帧长都是 137；v35→v37 帧长 137→141（2020年_v34_v35_SAV_家族比对.md）。因此旧外观块的**绝对偏移随前导长度变化**，必须由解析器算出 `tail` 起点后按 `+24` 取
- `[假设]` 旧块第 5 槽（+32）在旧版是否等同于新版 `kart_new`：布局相同、样本里常见非零值，但没有跨版本实机对照

## 7. 安全规则（写外观时不许省）

- `[确认]` 版本化差异审计：`appearance.py::diff_only_expected` 只允许 `changes` 报告过的 4 字节区间变动；state / Profile / frames 任何 allowlist 外差异都算失败
- `[确认]` 无块不造块：目标玩家在 tail 里没有外观块时，返回 `block_present: False` 并说明「不要凭空生成字节」，而不是补一个 36B 块（`appearance.py` 的 reason 文本；`native.py` 对 `replaced != 2` 直接报错）
- `[确认]` 输出后仍要跑 `savmerge/audit.py` D9（实体集合、块唯一、car 一致）与容器 roundtrip，结构通过 ≠ 游戏通过（`AGENTS.md` 状态标签纪律）
