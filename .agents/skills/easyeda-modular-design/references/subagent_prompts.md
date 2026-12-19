# Hydrogen 子代理任务书模板、CLI 脚本骨架与精炼回执规范

为确保 **Neon 父代理**上下文始终极简、**多路 Hydrogen 子代理**（`invoke_subagent` + `TypeName: "self"` + `Model: "flash"`）全速并行规划并可靠通过 `lceda-pro` CLI 落盘，所有子代理必须遵循本文件的输入契约、CLI 封装调用方式与 ≤10 行回执格式。

> **CLI 调用统一入口**（规避 PowerShell 5.1 stdout 丢失与引号拆参）：
> ```powershell
> node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs <command> [args...]
> ```
> 脚本中的路径统一用正斜杠（`C:/...`）；不确定 API 参数时先用 `doc api --class-name <Class> --method-name <Method>` 核实，**严禁猜签名**。

---

## 一、Phase 2（多路 Hydrogen 并行查料、验算与规划）任务书模板

Neon 父代理在同一轮并行派发多个 Hydrogen 子代理时，仅传递与该模块直接相关的最小契约：

```markdown
你现在是模块 `<MOD_NAME>` 的 Hydrogen 快速规划与画图子代理（当前为 Phase 2 只读规划阶段，严禁向原理图写入任何器件或导线）。

### 模块契约
- 活跃会话 ID：`--session <SESSION_ID>`（用户已有会话，严禁 close/abort）
- 目标图页标识：`projectId=<UUID>, schematicName=<SCH_NAME>, pageName=<PAGE_NAME>`
- 目标板型等级：`L2`（默认环境温度 55 °C，或按父代理指定）
- 画布坐标框：`[x1, y1, x2, y2]`（单位 10mil，左下原点 Y 向上，所有器件、短线与标签不得越界）
- 标题栏/明细表避让禁区：`[W - 730, 0, W, 220]`（默认 A4 为 `[440, 0, 1170, 220]`，严禁任何图元侵入禁区）
- 分配位号段：`<如 U100~199, R100~199, C100~199>`
- 核心器件定型：`<如 TPS54302 / C123456>`
- 电源轨输入/输出：`<如 VIN_24V -> +5V_SYS (2A)>`
- 对外统一网络名（严禁私自改名）：`<如 +5V_SYS, GND, PG_5V>`
- 脚本输出目录：`review_output/cli_scripts/<MOD_NAME>/`

### 极速执行要求（严格遵守）
1. **批量直取基础库（零模糊搜库）**：常用 0603/0402 阻容、LED、二极管、按键、AMS1117 直接查 `.agents/skills/easyeda-modular-design/references/basic_parts_cache.md` 的立创 C 编号；写 1 个只读脚本 `step0_lookup.js` 调用 `eda.lib_Device.getByLcscIds([...])` + 核心 IC 的 `batchSearchDevices(...)`，通过 `node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs invoke --session <SID> --code-file ... --save-evidence ...` 一次性拿到所有器件的 `libraryUuid` / `uuid` / `name`。
2. **零心算**：关键参数（分压/LDO 温升/Buck 电感/RC 滤波/I2C 上拉/晶振匹配）调用 `.agents/skills/easyeda-hw-review/scripts/calc_hw.py` 一次性验算。
3. **规划坐标并预写批 1 脚本**：遵循 `.agents/skills/easyeda-modular-design/references/schematic_layout_rules.md` 规划 10mil 栅格坐标：
   - 严格避开标题栏/明细表禁区，分组虚线框内顶部预留 `≥ 40`、底部预留 `≥ 35` 单位；
   - **以物理直连为先排布器件**：外围阻容、电感、自举电容、反馈分压、限流电阻、LED、MOSFET 等必须紧邻主 IC 对应引脚摆放以便用导线直接连通，**严禁**把紧耦合外围拆成孤岛靠网络标签“隔空飞线”；
   - 仅在需要跨模块引出的 IC/接插件/TP 左右引脚侧预留 ≥ `80~100` 单位水平留白以容纳自适应短线标签；
   - 在 `review_output/cli_scripts/<MOD_NAME>/step1_place.js` 中生成批 1 器件放置+引脚几何读取脚本（每批 ≤25 颗，严禁提前执行）。
4. **只交精炼回执**：完成后仅返回下方《精炼回执》（严格 ≤10 行），不要贴原始 JSON 或长代码；等待父代理在 Phase 3 通过 `send_message` 唤醒执行落盘。
```

---

## 二、Phase 3（Hydrogen 串行 CLI 批处理落盘）唤醒消息模板

Neon 父代理通过 `send_message`（复用 Phase 2 的 Hydrogen `conversationId`）依次唤醒单个模块：

```markdown
现在轮到模块 `<MOD_NAME>` 执行 CLI 批处理落盘（Phase 3，严格 2 步完成：先器件+读引脚，再连线+标签）。

### 步 1：批量放置器件并采集真实引脚坐标
1. 执行 `review_output/cli_scripts/<MOD_NAME>/step1_place.js`：
   `node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs invoke --session <SID> --code-file review_output/cli_scripts/<MOD_NAME>/step1_place.js --timeout 120000 --save-evidence review_output/cli_scripts/<MOD_NAME>/placed.json`
2. 若器件超过 25 颗，按 20~25 颗拆为 `step1a_place.js`、`step1b_place.js` 依次执行。
3. 检查返回的 `ok: true` 及 `placed.json` 中每颗器件的 `SCH_SourcePin.getGeometry()` 真实引脚坐标。

### 步 2：按真实引脚坐标生成并执行连线/标签/电源符号脚本
4. 读取 `placed.json`，**严格使用真实引脚坐标（严禁手算）** 生成 `review_output/cli_scripts/<MOD_NAME>/step2_wire.js`：
   - 电源/地符号：`eda.sch_SourcePrimitiveComponent.addNetFlag(...)`（`GND` 与主电源轨一律用 `NetFlag`，严禁用普通文本 `NetLabel` 冒充 `GND`）
   - 导线：`eda.sch_SourcePrimitiveWire.add(...)`（正交折线、端点精确对齐引脚、T 型节点显式拆段；**同模块外围阻容/电感/分压/LED/MOS 必须物理直连**；同网相邻多引脚先用垂直母线并接再统一引出）
   - 跨模块标签：`eda.sch_SourcePrimitiveAttribute.addNetLabel(...)`（**纯局部直连内部节点严禁贴标**；连续总线全线仅贴 1 标；**严禁使用 `rotation: 90` 竖排标签**；所有跨模块/接插件/TP 引出标签**必须**复用下方 `addPinLabelStub(...)` 辅助函数按字符长度动态加长短线并按引脚朝向放置横向锚点，杜绝压盖引脚号/器件框/TP 本体）
   - 悬空引脚：`eda.sch_SourcePin.setNoConnect(...)`
   - 末尾等待双屏障：`eda.sch_SourceDocument.waitForPersistReady({ projectId, timeoutMs: 60000 })` 与 `eda.sch_Document.waitForAllDocsConsistent()`。
5. 执行 `step2_wire.js` 并留存证据 `wired.json`，确认 `ok: true` 且无报错，返回最终 ≤10 行精炼回执。
```

---

## 三、Source API 批处理脚本标准骨架

### 1. `step1_place.js`（批量放置 + 立即读取真实引脚几何）

```javascript
const p = await eda.dmt_Project.getCurrentProjectInfo();
const ctx = {
  projectId: p.uuid,
  schematicName: p.data[0].schematic.name,
  pageName: p.data[0].schematic.page[0].name,
};

// 每项由 Phase 2 的 getByLcscIds / batchSearchDevices 实测得到
const parts = [
  // { ref: 'R101', libraryUuid: '...', name: '0603WAF1002T5E', x: 180, y: 620, rotation: 0, mirror: false },
];

const placed = [];
for (const item of parts) {
  const r = await eda.sch_SourcePrimitiveComponent.add({
    ...ctx,
    libraryUuid: item.libraryUuid,
    name: item.name,
    x: item.x,
    y: item.y,
    designator: item.ref,
    rotation: item.rotation ?? 0,
    mirror: item.mirror ?? false,
  });
  if (!r.ok) throw new Error(`${item.ref} add failed: ${JSON.stringify(r.error)}`);
  const id = r.value.primitiveId;
  const geo = await eda.sch_SourcePin.getGeometry({ ...ctx, primitiveId: id });
  if (!geo.ok) throw new Error(`${item.ref} getGeometry failed: ${JSON.stringify(geo.error)}`);
  placed.push({ ref: item.ref, primitiveId: id, pins: geo.value });
}

await eda.sch_SourceDocument.waitForPersistReady({ projectId: ctx.projectId, timeoutMs: 60000 });
return { ctx, count: placed.length, placed };
```

### 2. `step2_wire.js`（网络符号 + 正交导线 + 网络标签 + 双屏障）

```javascript
const p = await eda.dmt_Project.getCurrentProjectInfo();
const ctx = {
  projectId: p.uuid,
  schematicName: p.data[0].schematic.name,
  pageName: p.data[0].schematic.page[0].name,
};

// 1. 电源/地符号（坐标全部源自 placed.json 引脚坐标及其正交延伸点）
const flags = [
  // { type: 'Power', net: '+5V_SYS', x: 180, y: 680, rotation: 0, mirror: false },
  // { type: 'Ground', net: 'GND', x: 180, y: 520, rotation: 0, mirror: false },
];
for (const fl of flags) {
  const r = await eda.sch_SourcePrimitiveComponent.addNetFlag({ ...ctx, ...fl });
  if (!r.ok) throw new Error(`flag ${fl.net}: ${JSON.stringify(r.error)}`);
}

// 2. 正交导线（T 型节点必须显式拆段，严禁跨引脚直穿）
const wires = [
  // { tag: 'R101.1->+5V_SYS', line: [180, 650, 180, 680] },
];

// 3. 跨模块网络标签（局部直连不贴；连续导线全线仅 1 标）
const labels = [
  // 推荐通过下方 addPinLabelStub(pin.x, pin.y, pin.side, 'PWR_SERVO_EN') 生成；
  // 若直接手写，左引脚严禁放短线中点！
];

// 强制使用本辅助函数生成“自适应横向短线 + 防遮挡标签锚点”（严禁使用 rotation: 90 竖排标签压器件！）
// 适用于 IC 左右引脚、接插件、测试点 TP 及水平电阻；上/下引脚先竖向拉出 20 单位再折弯为水平短线
function addPinLabelStub(pinX, pinY, dir, net, bendDir = 'right') {
  const textW = Math.ceil((net.length * 6) / 10) * 10; // 保守按 6 单位/字符对齐 10 栅格
  if (dir === 'left') {
    const L = Math.max(40, textW + 10);
    wires.push({ tag: `stub:${net}`, line: [pinX, pinY, pinX - L, pinY], net });
    labels.push({ net, x: pinX - textW, y: pinY, rotation: 0, mirror: false });
  } else if (dir === 'right') {
    const L = Math.max(40, textW + 20);
    wires.push({ tag: `stub:${net}`, line: [pinX, pinY, pinX + L, pinY], net });
    labels.push({ net, x: pinX + 10, y: pinY, rotation: 0, mirror: false });
  } else if (dir === 'up' || dir === 'down') {
    const cornerY = dir === 'up' ? pinY + 20 : pinY - 20;
    wires.push({ tag: `stub_v:${net}`, line: [pinX, pinY, pinX, cornerY], net });
    addPinLabelStub(pinX, cornerY, bendDir, net);
  }
}
// 示例：addPinLabelStub(290, 590, 'left', 'PWR_SERVO_EN');

for (const w of wires) {
  const r = await eda.sch_SourcePrimitiveWire.add({ ...ctx, line: w.line, net: w.net });
  if (!r.ok) throw new Error(`wire ${w.tag}: ${JSON.stringify(r.error)}`);
}

for (const lb of labels) {
  const r = await eda.sch_SourcePrimitiveAttribute.addNetLabel({ ...ctx, ...lb });
  if (!r.ok) throw new Error(`label ${lb.net}: ${JSON.stringify(r.error)}`);
}

// 4. 双屏障同步
let persist = await eda.sch_SourceDocument.waitForPersistReady({ projectId: ctx.projectId, timeoutMs: 60000 });
if (!persist.ok && persist.error?.code === 'PERSIST_TIMEOUT') {
  persist = await eda.sch_SourceDocument.waitForPersistReady({ projectId: ctx.projectId, timeoutMs: 120000 });
}
if (!persist.ok) throw new Error(`persist failed: ${JSON.stringify(persist.error)}`);
await eda.sch_Document.save();
await eda.sch_Document.waitForAllDocsConsistent();

return { flags: flags.length, wires: wires.length, labels: labels.length, persistOk: true };
```

---

## 四、子代理精炼回执格式（严格 ≤ 10 行）

```text
[MOD_RECEIPT] <MOD_NAME> | Model: Hydrogen | Stage: <PLAN / WRITTEN> | Status: <OK / BLOCKED>
- Box: [x1, y1, x2, y2] (10mil unit, Y-up, 10-grid aligned)
- Components: U101(Cxxxx, TPS54302), R101(100k), R102(18k), C101~C104, L101(10uH/4A)
- External Nets: IN=[VIN_24V, GND] | OUT=[+5V_SYS, PG_5V]
- Calc Verified: divider=5.04V(+0.8%), buck_Ipeak=2.38A<0.8*Isat(3.2A) [PASS]
- CLI Evidence: review_output/cli_scripts/<MOD_NAME>/placed.json & wired.json (persist & consistent OK)
- Notes/Warnings: <NONE 或 1 行 P1/BOM 提醒>
```
