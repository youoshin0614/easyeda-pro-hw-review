---
name: easyeda-modular-design
description: >-
  High-speed, modular, low-token collaborative schematic design and optimization SOP
  for EasyEDA Pro / JLCEDA Pro (嘉立创 EDA 专业版 V4.1+) via the official built-in CLI
  (`lceda-pro` / `easyeda-pro`) and Source APIs. Uses a Neon (master contract & final
  engineering audit) + parallel Hydrogen (Model: "flash" batch lookup, coordinate
  planning & `--code-file` script generation) architecture with `getByLcscIds` basic-parts
  caching, `SCH_SourcePin.getGeometry` zero-hallucination wiring, dual readiness barriers
  (`waitForPersistReady` / `waitForAllDocsConsistent`), title-block/detail-table keepout
  avoidance, directional dynamic-stub non-overlapping net labels, single-label-per-contiguous-net
  rules, `lceda-pro format validate`, and `easyeda-hw-review` handoff.
---

# 嘉立创 EDA 专业版极速模块化协同画图总控 SOP（官方 CLI 版，`easyeda-modular-design`）

本技能用于在 **嘉立创 EDA 专业版（JLCEDA Pro V4.1+，推荐半离线模式 `HALF_OFFLINE` + 本地 `.eprj3` 工程）** 中，通过 **官方内置 CLI（`lceda-pro`）+ Source APIs** 与 **“Neon 管主干与终审 + 多路 Hydrogen 并发查料与脚本落盘”** 架构，实现 **极速批量出图、低 Token 消耗、防上下文压缩降智、零幻觉** 的原理图绘制与重构。

---

## 一、全局红线（与 `AGENTS.md`、`cli-for-ai.md` 及 `easyeda-hw-review` 强对齐）

1. **严禁 GUI 自动化与直接篡改打开中的 `.eprj3` 文件**：绝不操作键鼠/截屏；半离线 `.eprj3` 工程由编辑器双向同步，**严禁**在编辑器打开工程时让 AI 直接读写磁盘上的 `.esch2`/`.epcb2`，所有画布编辑统一通过 `lceda-pro invoke --session <SID> --code-file <script.js>` 驱动。
2. **统一使用 CLI 封装脚本（规避 PowerShell 丢 stdout 坑）**：Windows PowerShell 5.1 直接捕获 `lceda-pro` 标准输出会得到空值，且 `--code` 易受 ~32 KB 长度与空格拆参限制。所有 CLI 调用一律通过本技能内置封装执行：
   ```powershell
   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs <subcommand> [args...]
   ```
   长脚本一律写入文件后用 `--code-file <path>` 执行，路径统一用正斜杠（`C:/...`），并支持 `--save-evidence <out.json>` 留证。
3. **零心算（Zero Mental Math）**：分压、LDO 温升、Buck 电感纹波/饱和、MOSFET 损耗、RC 滤波、I2C 上拉、晶振负载电容、RS485 偏置、光耦 CTR、PDN 阻抗，**必须**调用 `.agents/skills/easyeda-hw-review/scripts/calc_hw.py` 验算。
4. **先查文档、零幻觉坐标**：严禁凭猜测写 API 签名或计算引脚坐标。写脚本前用 `lceda_cli.mjs doc api --class-name <Class> --method-name <Method>` 以本机客户端为准核实签名；连线前必须通过 `eda.sch_SourcePin.getGeometry(...)` 读取真实引脚坐标。
5. **双等待屏障与会话安全**：
   - `SCH_Source*` 写入返回 `ok: true` 仅代表进入异步落盘队列：依赖磁盘文件前必须等 `eda.sch_SourceDocument.waitForPersistReady({ projectId })`；运行 DRC / 导网表 / 截图前必须先 `eda.sch_Document.save()` 再等 `eda.sch_Document.waitForAllDocsConsistent()`。
   - **严禁关闭或 abort 用户自己打开的会话（`origin: "user"`）**；仅清理 CLI 自行 `open` 创建的临时会话（`session close --session <SID> --destroy`）。

---

## 二、分工与提速核心：Neon 管主干审核 + 多路 Hydrogen 并发干活

### 1. 父子代理分工与模型配置

| 角色 | 推荐模型 | 职责边界 | 严禁事项 |
| :--- | :--- | :--- | :--- |
| **父代理（主干总控与终审）** | **Neon**（主会话默认 `inherit`） | 1. Phase 0+1 连通检查，1 轮敲定《全局架构契约》与确认目标工程<br>2. 调度多路 Hydrogen 并行查料、验算、规划，并按模块串行执行 `--code-file` 落盘<br>3. Phase 4 接管全板 DRC、网表/BOM/PNG 导出及 `easyeda-hw-review` 终审 | **严禁**下场逐颗搜细碎器件；严禁把整页原始 JSON 塞进主上下文 |
| **子代理（多路并发执行）** | **多个 Hydrogen**（`invoke_subagent` 统一传 `TypeName: "self"`, `Model: "flash"`） | 1. 复用基础库速查表 + `getByLcscIds` / `batchSearchDevices` 批量定型器件<br>2. 运行 `calc_hw.py` 定量验算<br>3. 生成本模块批处理 JS 脚本（批 1 放器件+读引脚、批 2 连线+标签）并通过 `lceda_cli.mjs invoke --code-file` 落盘<br>4. 向父代理返回 **≤10 行精炼回执** | 严禁越界修改他模块坐标框/位号段/全局网络名；严禁猜测引脚坐标；严禁关闭用户会话 |

### 2. 极速出图 6 项硬规则

1. **基础阻容批量直取（零模糊搜库）**：常用 0603/0402 阻容、LED、二极管、按键、AMS1117 直接命中 [basic_parts_cache.md](./references/basic_parts_cache.md) 中的立创 C 编号，用 `eda.lib_Device.getByLcscIds([...])` 1 次调用批量拿到完整 `uuid` / `libraryUuid`；仅核心 IC/接插件才调 `batchSearchDevices` / `searchByProperties`。
2. **Source API 批处理（每批 20~25 颗，1 次 `invoke` 落盘）**：单模块器件放置 + 引脚坐标回读合并在**同一个** `--code-file` 脚本内完成，整模块连线 + 网络符号/标签合并在**第二个** `--code-file` 脚本内完成，彻底消除逐颗往返延迟。
3. **可控确认门控**：
   - Phase 1 向用户确认 1 次《全局架构契约》（目标工程、新建/修改、模块分区、核心选型）。
   - Phase 3 默认按模块在脚本落盘前展示紧凑变更摘要（或在用户明确授权“全自动连续落盘”后按模块连续执行并实时播报）。
4. **物理直连优先、零碎标签禁止、防压轮廓与避开明细表（高可读性 6 条铁律）**：
   - **同模块强制物理直连**：芯片与其外围阻容、功率电感、自举电容、反馈分压、限流/定时阻容、LED 限流电阻、背靠背 MOS、运放/采样电阻等**必须用正交导线物理直连**，严禁拆成多个孤岛靠内部网络标签“隔空飞线”；纯局部内部节点**不贴任何网络标签**。
   - **同网相邻多引脚必并线合并**：芯片/MOS 同侧相邻多个同名引脚（如多路 `IN`/`OUT`/`Source`/`Drain`）先用垂直母线物理并接，整条母线只引出 **1 个** 电源/地符号或 **1 个** 标签，严禁逐脚重复贴标。
   - **电源/地优先用 `NetFlag`，严禁竖排标签压器件**：`GND` 与主电源轨一律优先用 `addNetFlag`（朝下/朝上）；**禁止使用 `rotation: 90` 竖排网络标签**，竖直节点需引出信号时必须拉出水平 T 型分支再贴 `rotation: 0` 横向标签。
   - **按字符宽度动态短线 + 方向感知锚点**：所有横向网络标签（含 IC、接插件、测试点 TP、水平电阻）按 `textW = ceil10(len * 6)` 动态拉长短线，左引脚锚点放外侧左端 `pinX - textW`、右引脚放 `pinX + 10`，彻底杜绝文字压盖引脚号、器件边框与引脚名。
   - **分组框留白 + 严避右下角明细表禁区**：所有模块严格避开标题栏/明细表禁区（默认 A4 `[440, 0, 1170, 220]`），分组虚线框内顶部预留 `≥ 40` 单位防电源符号/标签撞标题，详见 [schematic_layout_rules.md](./references/schematic_layout_rules.md)。
5. **离线批量生成 + 双重校验（可选）**：当需离线生成 `.esch2` 模板或超大重复阵列时，先用官方 `lceda_cli.mjs format validate <file.esch2>` + `validate-source.js` 双重校验 0 error 再导入（见 [offline_batch_mode.md](./references/offline_batch_mode.md)）。
6. **分段进度播报与 2~3 分钟心跳兜底（拒绝黑盒干等）**：
   - 启动即用 `update_steps` 建立阶段清单，并用 `update_focus` 同步活跃动作。
   - 每当**任意 1 个** Hydrogen 完成规划或单模块落盘，Neon 立刻输出 ≤6 行紧凑进度播报。
   - 并行等待时可挂 `schedule`（`DurationSeconds: 150`, `TimerCondition: "any"`），超时未回立即汇报各模块状态。
   ```text
   [进度播报] 阶段：<Phase 2 并行规划 / Phase 3 CLI 批处理落盘>
   - ✅ 已完成：MOD_POWER（22 颗器件 + 34 段导线已落盘，persist & consistent 通过）
   - 🔄 进行中：MOD_MCU（Hydrogen 正在执行批 2 连线脚本）
   - ⏳ 待执行：MOD_COMM、MOD_IO
   - 👉 下一步：MOD_MCU 落盘完成后推进 MOD_COMM
   ```

---

## 三、极速 4 阶段 SOP

### Phase 0 + 1：CLI 连通检查 & 1 轮敲定《全局架构契约》（Neon 主代理）

1. 第一轮并行运行环境自检（确认 V4.1+ 客户端、半离线模式与活跃会话）：
   ```powershell
   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doctor
   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs mode query
   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs session list
   ```
   - 若 `connected: false`，提示用户先打开嘉立创 EDA 专业版（半离线模式）或由 CLI 执行 `open` 创建新会话（并记住 `sessionId`，任务结束若为 CLI 自建会话需 `session close --destroy`）。
   - 若已有活跃会话，复用其 `sessionId` 并只读查询 `getCurrentProjectInfo()`、`SYS_FileSystem.getProjectsPaths()`，以及目标图页的图框（`componentType === 'sheet'` 的 `Width` / `Height` / `Title Block Position`）与已有 `TABLE` 明细表范围，确定**安全可画区**与**标题栏/明细表避让禁区**。
2. 输出 ≤40 行的《全局架构契约》供用户一次确认（遵循 `cli-for-ai.md` 第 3 节）：
   - **目标工程与操作方式**：修改当前已打开工程，还是在指定工程根目录新建 `.eprj3` 工程（不替用户编造工程名/描述）。
   - **板型等级**：`L1` / `L2`（默认 55 °C）/ `L3`。
   - **核心器件表**：主控/电源/接口核心 IC 型号与已知 LCSC C 编号。
   - **电源树与全局统一网络名契约**：如 `VIN_24V -> +5V_SYS -> +3V3_MCU`、`UART1_TX`、`I2C1_SCL`、`NRST`、`SWDIO`（子代理严禁自造别名）。
   - **画布分区、明细表禁区与位号段**（坐标系单位 `10mil`，左下角原点 Y 向上；嘉立创标准图框右下角标题栏/明细表尺寸 `700 × 180`，含安全留白的通用禁区为 **`[W - 730, 0, W, 220]`**；标准 A4 `1170 × 825` 禁区为 **`[440, 0, 1170, 220]`**，A3 `1655 × 1170` 禁区为 **`[925, 0, 1655, 220]`**；**严禁**任何模块、导线、标签落入禁区，若单页拥挤优先按功能拆多页或升级 A3 图幅）：

| 模块名 | A4 安全坐标框 `[x1, y1, x2, y2]`（严格避开明细表 `[440, 0, 1170, 220]`） | 位号段 | 执行模型 |
| :--- | :--- | :--- | :--- |
| `MOD_POWER` | `[50, 510, 570, 780]` | `U100~199, R100~199, C100~199, L100~199, D100~199` | Hydrogen (`flash`) |
| `MOD_MCU` | `[610, 510, 1130, 780]` | `U200~299, R200~299, C200~299, Y200~299` | Hydrogen (`flash`) |
| `MOD_COMM` | `[50, 50, 420, 470]`（位于明细表左侧） | `U300~399, R300~399, C300~399, J300~399, D300~399` | Hydrogen (`flash`) |
| `MOD_IO` | `[460, 230, 1130, 470]`（位于明细表正上方） | `R400~499, C400~499, LED400~499, SW400~499, J400~499` | Hydrogen (`flash`) |

### Phase 2：多路 Hydrogen 并行查料、验算与坐标规划（只读并发）

用户确认契约后，Neon 父代理**同一轮并行**派发所有模块的 Hydrogen 子代理（`invoke_subagent`, `TypeName: "self"`, `Model: "flash"`）：
- 各 Hydrogen 子代理并行完成：
  1. 查库定型：基础阻容查速查表 C 编号，通过 1 个只读 `--code-file` 调 `eda.lib_Device.getByLcscIds` + `batchSearchDevices` 拿到真实 `libraryUuid` / `uuid` / `name`。
  2. 零心算：调用 `calc_hw.py` 验算关键参数。
  3. 规划框内 10mil 栅格坐标，并在工作目录的临时脚本文件夹（如 `review_output/cli_scripts/<MOD_NAME>/`）中准备好批 1 器件放置脚本，返回 **≤10 行精炼回执**。

### Phase 3：串行按模块 CLI 批处理落盘（2 脚本/模块）

按 `MOD_POWER → MOD_MCU → MOD_COMM → MOD_IO` 顺序，父代理通过 `send_message` 复用已有 Hydrogen 子代理依次落盘（避免多路同时写同一图页产生竞态）：
1. **脚本 1（整模块器件放置 + 引脚坐标采集）**：
   - 执行 `lceda_cli.mjs invoke --session <SID> --code-file <mod>_step1_place.js --timeout 120000 --save-evidence <mod>_placed.json`（超 25 颗时按 20~25 颗拆批）。
   - 脚本内每放一颗 `eda.sch_SourcePrimitiveComponent.add(...)`，立即调 `eda.sch_SourcePin.getGeometry(...)` 读取所有引脚真实 `(x, y)`、`side`、`direction`、`bodyBBox` 并返回落盘。
2. **脚本 2（基于真实引脚坐标的导线 + 电源地符号 + 网络标签 + NC 标记）**：
   - Hydrogen 读取 `<mod>_placed.json` 中的真实引脚坐标（严禁手算坐标），生成 `<mod>_step2_wire.js`：
     - `eda.sch_SourcePrimitiveComponent.addNetFlag(...)` 放电源/地符号；
     - `eda.sch_SourcePrimitiveWire.add(...)` 按精确端点画水平/垂直折线（T 型节点必拆段，引出标签短线须按字符宽度动态加长）；
     - `eda.sch_SourcePrimitiveAttribute.addNetLabel(...)` 放跨模块标签（局部直连不贴、连续总线只贴 1 标；左引脚锚点放短线外侧左端、右引脚放 `pinX+10`，严禁文字压住引脚号或器件框）；
     - `eda.sch_SourcePin.setNoConnect(...)` 标定刻意悬空引脚。
   - 执行 `lceda_cli.mjs invoke --session <SID> --code-file <mod>_step2_wire.js --timeout 120000 --save-evidence <mod>_wired.json`。
3. **屏障同步与局部复核**：
   - 脚本末尾或紧接调用 `eda.sch_SourceDocument.waitForPersistReady({ projectId })` 与 `eda.sch_Document.waitForAllDocsConsistent()`，随后返回 ≤10 行精炼回执，立即推进下一模块。

### Phase 4：Neon 主代理全板工程审查收口（无缝衔接 `easyeda-hw-review`）

全部模块落盘后，交回 **Neon 主代理**通过 1~2 个收口脚本完成全板验证与交付：
1. **保存 + 重建画布 + 原生 DRC + 版面避让复核**：
   - `eda.sch_Document.save()` → `eda.sch_Document.waitForAllDocsConsistent()` → `eda.sch_Drc.check(true, false, true)`（要求 0 Error）+ `eda.sch_Document.checkComponentOverlaps()`（要求 0 重叠）。
   - 用 `eda.sch_Document.getElementsInRegion(...)` 检查标题栏/明细表禁区（如 A4 `[440, 0, 1170, 220]`）内无误放器件/导线/标签，并**必须导出高清 PNG 并通过 `read_file` 逐页目视审查**：确认无“标签压轮廓/引脚名”、无“竖排标签压电阻/电感”、无“外围阻容电感未直连芯片被拆散”、无“标签撞分组框标题”，发现任何一处即场修正后再交付。
2. **一键导出审查与交付物**（写入工程目录白名单内或以 Base64 返回）：
   - 网表：`eda.sch_ManufactureData.getNetlistFile('<Name>_NET', 'Protel2')`
   - BOM：`eda.sch_ManufactureData.getBomFile('BOM', 'csv')` / `'xlsx'`
   - 全页高清截图：`eda.sch_ManufactureData.getPngFile('<Name>', { width: 2000 })`
3. **衔接 `easyeda-hw-review` 终审**：
   - 对照 [schematic_layout_rules.md](./references/schematic_layout_rules.md) 核查 JLCPCB SMT 基础库占比、MCU 启动链与电源热裕量。
   - 将导出的网表 + BOM（或 `.epro2`）交由 `.agents/skills/easyeda-hw-review/SKILL.md` 的 `run_pipeline.py` 与 `calc_hw.py` 完成全板 `P0/P1/P2` 审查与 A4 PDF 报告交付。

---

## 四、按需加载参考文档（Progressive Disclosure）

- **Windows PowerShell 零丢输出 CLI 封装脚本**：[scripts/lceda_cli.mjs](./scripts/lceda_cli.mjs)
- **JLCPCB 高频基础库速查表（`getByLcscIds` 零模糊搜库）**：[references/basic_parts_cache.md](./references/basic_parts_cache.md)
- **Hydrogen 子代理任务书、Source API 脚本模板与 ≤10 行回执**：[references/subagent_prompts.md](./references/subagent_prompts.md)
- **原理图分区布局画法 + Source 走线红线 + 禁重标规则 + HEA 清单**：[references/schematic_layout_rules.md](./references/schematic_layout_rules.md)
- **离线批量格式生成与官方 `format validate` / `ajv` 双重校验模式**：[references/offline_batch_mode.md](./references/offline_batch_mode.md)
