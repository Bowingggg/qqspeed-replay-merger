# 第三方组件与资源边界 / Third-party notices

本项目代码以 MIT 许可发布（见 `LICENSE`）。

**许可范围说明**：MIT 只覆盖本项目的源代码与文档；QQ飞车游戏内容、游戏数据、以及第三方录像数据不在此许可范围内。下面逐项列出。

## 1. 随源码附带的编解码器

`savmerge/codec/` 与仓库根目录的 `qqtea.py`、`plain_6c7_r15.py`、`r15_child_grammars.py`
是冻结的编解码实现，用于解开 SAV 的加密块：

| 文件 | 说明 |
| --- | --- |
| `qqtea.py` | QQTEA 变体加解密 |
| `plain_6c7_r15.py` | 0x6C7 / R15 明文结构语法 |
| `r15_child_grammars.py` | R15 子语法 |

- 来源与历史哈希记录在 `savmerge/codec/PROVENANCE.md`、`PROVENANCE.json`、
  `R109_PROVENANCE_NOTE.md`；当前运行时文件的实际哈希记录在
  `savmerge/codec/R109_RUNTIME_PINS.json`，并由 `tests/test_portable.py` 校验。
- 这些文件最初来自经授权的 QQSpeed 源码交付物，随后被冻结并只做兼容性维护。
  历史来源清单里的 `plain_6c7_r15.py` 旧哈希对应的是一份更短的早期版本；当前
  运行时版本与 R081/R108/R109 一致，已单独登记，回退到旧哈希会破坏兼容性。
- **权利说明**：这些文件来自历史上经授权的 QQSpeed 交付物，但本项目没有取得可转授
  的书面许可；公开它们不构成对原始实现的授权主张。若你是权利人并认为不应在此分发，
  请通过 Issue 联系，我们会移除并改为安装式/可选依赖。

## 2. 游戏内容与录像数据

QQ飞车客户端、地图资源、物品数据、赛车外观等内容的版权归腾讯及相关权利人所有。
本项目是非官方的本地离线工具，与腾讯无隶属关系，不包含、也不分发游戏客户端资源。

`qqmerge/resources/official_game_maps.json` 是地图显示名对照表（ID → 中文名），
`savmerge/data/item_classes.json` 是物品类别对照表（ID → 粗分类），两者都是本工具
自行整理的事实性索引，供文件命名与诊断显示使用；它们不是游戏资源文件的副本。

## 3. 合并所需的两个固定录像资源

完整构建与合并功能需要两份压缩录像资源：

- `qqmerge/resources/native_double.sav.z`（固定双人底板）
- `qqmerge/resources/rose_reference.sav.z`（固定外观参考件）

它们**不在源码仓库里**，原因：这两份文件包含真实录像内容与游戏数据，其再分发
权利未在本项目范围内得到确认。

> **重要**：单独打包，或它们曾经被嵌入官方 EXE，**都不构成再分发授权**。本仓库不
> 主张对这两份录像的任何权利，也不为资源包提供担保；资源包只是为了"让本地重建可
> 复现"而提供的便利。使用者必须自行确认在所在场景下有权使用；不能确认时请改用自有
> 授权资源安装。

实际使用时请二选一：

1. `python tools/resources.py fetch`：从本仓库的 Release 附件下载资源包。该资源包
   与官方公开 EXE 中内嵌的资源**逐字节相同**，只是为了让源码构建可复现而单独打包；
   使用前请自行确认你所在地区/场景允许这样使用。
2. `python tools/resources.py install <目录>`：使用你自己有权使用的匹配资源。

资源哈希锁定在 `resource-lock.json`，`build.ps1` 会在构建前强制校验；缺失或不匹配
时构建会停止，不会生成假通过的程序。

## 4. 图标

`QQSpeed_Merger.ico` 为本项目自制图标，随 MIT 代码部分发布。
