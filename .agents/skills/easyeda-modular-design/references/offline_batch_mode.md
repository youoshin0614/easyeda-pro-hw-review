# 离线批量格式生成与官方 `format validate` / `ajv` 双重校验模式（模式 B）

当需要**纯离线生成 `.esch2` 模板**、构建超大规模重复通道（如 32/64 路采集阵列）或在无编辑器运行时提前产出可验证的原理图源码文件时，启用本模式。

> **半离线 `.eprj3` 并发读写红线（极其重要）**：
> 若目标 `.eprj3` 工程**已在嘉立创 EDA 专业版编辑器中打开**，严禁直接用外部脚本往该工程目录写入或修改 `.esch2` / `.epcb2`（编辑器处于双向同步状态，并发写盘会造成竞态甚至损坏工程）！打开中的工程必须走主流程的 **CLI Source APIs (`invoke --code-file`)**。本模式仅用于**尚未打开的离线新文件生成**，通过双重校验后再由用户导入或用 `lceda-pro open` 打开。

---

## 一、双重校验工具链（官方内置 CLI + 本地 Format Skill）

1. **官方内置校验器（推荐首选，无需启动编辑器）**：
   ```powershell
   node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs format validate "<generated_page.esch2>"
   ```
   - 自动校验完整 `.eprj3` 源码文件（`.esch2` / `.epcb2` / `.epan2`）的结构、JSON 合法性、文档头、必填字段、跨图元引用与分组。
   - **注意返回信封**：外层 `ok: true` 可能与 `value.ok: false` 共存（表示命令运行成功但发现了格式错误），必须同时检查 `value.ok === true` 与 `value.problems` 为空！
   - 核对图元字段定义时，直接以本机客户端为准查询：
     ```powershell
     node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doc format
     node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doc format --class-name TMSchComponent
     ```

2. **本地 `easyeda-format-skill` 校验器（离线 Schema 辅助）**：
   - **根目录**：`tools/easyeda-format-skill/skill_zh-cn/`
   - **原理图文档规范**：`tools/easyeda-format-skill/skill_zh-cn/documents/SCH_PAGE.md` 与 `SCH.md`
   - **整文件校验器**：`tools/easyeda-format-skill/skill_zh-cn/validate-source.js`
   ```powershell
   node tools/easyeda-format-skill/skill_zh-cn/validate-source.js "<generated_page.esch2>" --doc SCH_PAGE --quiet
   # 如需机器可读 JSON 报错用于脚本自动修复：
   node tools/easyeda-format-skill/skill_zh-cn/validate-source.js "<generated_page.esch2>" --doc SCH_PAGE --json
   ```

---

## 二、子代理离线批量生成 + 双重校验 SOP

1. **按需读取字段定义（防上下文膨胀）**：
   - 优先用 `lceda_cli.mjs doc format --class-name <Type>` 查最新客户端字段，辅以 `tools/easyeda-format-skill/skill_zh-cn/documents/SCH_PAGE.md`。
2. **用确定性脚本生成源码文件**：
   - 严禁大模型手写几千行记录流！用脚本按父代理分配的 `[x1, y1, x2, y2]` 坐标框、位号段与全局网络名契约，确定性生成标准记录流文件（每条记录 `<外层JSON>||<载荷JSON>|`）。
3. **强制执行双重校验**：
   - 先跑官方 `lceda_cli.mjs format validate "<generated_page.esch2>"` 确认 `value.ok === true`；
   - 再跑 `validate-source.js` 确认 `0 error`；存在任何 Error 时修改生成脚本重跑，**严禁将未通过校验的文件交给用户导入**。
4. **打开后回归 Phase 4 收口**：
   - 校验通过并导入/打开工程后，回归 **Phase 4**，由 Neon 主代理通过 `lceda_cli.mjs invoke` 运行 `SCH_Document.waitForAllDocsConsistent()`、`SCH_Drc.check(true, false, true)` 并导出网表与 BOM，衔接 `easyeda-hw-review` 完成全板定量审查。
