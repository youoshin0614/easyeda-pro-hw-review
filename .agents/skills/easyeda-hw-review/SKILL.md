---
name: easyeda-hw-review
description: >-
  Deterministic hardware schematic and PCB review SOP for EasyEDA Pro (嘉立创 EDA 专业版).
  Use when the user asks to review, audit, or check an EasyEDA Pro hardware design
  (.epro2 archive, .enet netlist + bom.csv, or live EasyEDA Pro MCP bridge), especially
  for 2-4 layer industrial control/acquisition boards (L2) and 6-layer high-speed boards (L3).
  Enforces zero GUI automation, zero PDF-guessing, Python-verified calculations, and
  L1/L2/L3 + P0/P1/P2 severity grading.
---

# 嘉立创 EDA 专业版硬件自动化审查 SOP (`easyeda-hw-review`)

本技能用于对 **嘉立创 EDA 专业版（EasyEDA Pro）** 导出的工程文件执行**零幻觉、定量化、分级裁剪**的硬件设计审查，主力覆盖 **L2（2~4 层工控/采集板）**，同时支持 **L1（原型验证板）** 与 **L3（6 层高速数字/混合信号板）**。

---

## 一、全局红线（不可违背）

1. **严禁接管电脑（No GUI Control）**
   - 绝对禁止调用任何键鼠控制、屏幕点击或桌面自动化工具去操作嘉立创 EDA 界面。
   - 若已启用 `easyeda-pro` MCP 服务（官方扩展本地 WebSocket Bridge），允许通过 MCP 只读/导出/视角定位接口与当前打开的工程联动；**审查流程默认只读**，未经用户明确要求与二次确认，严禁通过 MCP 修改图纸、器件或 DRC 规则。
   - 若 MCP 未连接且缺少输入文件，仅以文字指引用户导出：`文件 -> 另存为工程文件 (.epro2)`，或 `导出 -> 网表 (.enet)` + `导出 -> BOM (.csv)`。
2. **零幻觉读图（No PDF/Image Guessing）**
   - 严禁通过查看 PDF 或原理图截图去猜测引脚连接、网络归属或跨页走线。
   - **必须**先运行解析脚本 [parse_easyeda.py](./scripts/parse_easyeda.py) 将 `.epro2` 或 `.enet` + `bom.csv` 转化为结构化 `circuit_context.json`（自动按 `Net Name` 合并跨页网络），所有审查结论必须基于该 JSON 中的实际连通关系。
   - 若用户仅提供 PDF 原理图，直接告知无法保证零幻觉审查，要求提供 `.epro2` 或 `.enet + bom.csv`。
3. **确定性验算与原理图参数优先（Zero Mental Math & Schematic Value Precedence）**
   - 严禁大模型口算任何电路参数。
   - 凡涉及 **分压比/DCDC 反馈、LDO 功耗与温升、MOSFET 损耗与温升、RC 截止频率与建立时间、IPC-2152 走线载流/压降、PDN 目标阻抗与电容 SRF、I2C 上拉阻值窗口、Buck 电感纹波与饱和裕量、光耦 CTR 饱和裕量、RS485 失效保护偏置、晶振负载电容匹配、DDR 时序 Skew/VTT 功耗**，**必须**调用 [calc_hw.py](./scripts/calc_hw.py) 执行计算，并将脚本输出的关键数值写入审查结论。
   - **原理图参数与立创商城物料不一致时的处理原则**：若某器件在原理图上标注的参数（`schematic_value`）与绑定的立创商城物料（`LCSC` / `description` / `MPN`）不一致（见 `audit_summary.json` 中的 `value_vs_bom_mismatches`），**一律仅报 `[WARN]`（归入 P1/生产核对提醒，不得升级为 P0 阻断项），且所有电路分析与 `calc_hw.py` / `sim_hw.py` 定量计算必须严格以原理图标称参数（`schematic_value`）为准**。
4. **治好过度保守（证据锚定 + 分级裁剪）**
   - **三要素强制锚定**：每一条审查问题都必须具备 `[网络名] + [位号.引脚] + [计算值或 Datasheet 依据]`，缺少任一要素禁止输出。
   - **禁止跨级说教**：不得用 L3 车规/高速板的严苛标准去敲打 L1/L2 板卡；教科书级优化建议统一降级为 `⚪ P2` 并默认折叠。

---

## 二、板型分级矩阵（L1 / L2 / L3）

审查开始前，先确认目标板型等级；若用户未明确指定，**默认按 `L2` 执行** 并在报告头部显式声明。

| 维度 | L1：原型 / 创客验证板（1~2 层） | L2：工控 / 采集板（2~4 层，主力默认） | L3：6 层高速数字 / 混合信号板 |
| :--- | :--- | :--- | :--- |
| **典型场景** | 桌面评估板、传感器 Demo、实验室工装 | PLC/RTU、电机控制、工业采集、RS485/CAN/24V 供电 | Linux/MPU/FPGA、DDR3/4、千兆网、MIPI/PCIe/USB3 |
| **环境温度 $T_A$ 假设** | 25 °C | **55 °C（机箱内工业级）** | 55 °C ~ 70 °C（按热仿真/功耗评估） |
| **电源与热降额** | 不烧片、不欠压即可 | $T_J \le T_{J,\max} - 20^\circ\text{C}$；电感 $I_{\text{peak}} < 0.8 I_{\text{sat}}$；24V 输入须有防反接与浪涌防护 | 除 L2 要求外，核心电源轨须通过 `calc_hw.py pdn` 校验 $Z_{\text{target}}$ 与多容值 SRF 覆频 |
| **接口与防护** | 基本通信通畅（TX/RX 不反、I2C 有上拉） | 对外端子必须有 ESD/TVS 与限流/隔离评估；模拟前端校核 ADC 源阻抗与 RC 建立时间 | 差分对 AC 耦合/端接匹配、高速 ESD 结电容（$<0.5\text{ pF}$）、跨分割检查 |
| **PCB / 叠层审查** | 电源线宽满足基础载流 | 推荐 4 层 `Sig-GND-PWR-Sig`；IPC-2152 载流（$\Delta T \le 10^\circ\text{C}$）；AGND/DGND 合理分区 | 推荐 6 层 `Sig-GND-Sig-PWR-GND-Sig`；严格参考平面连续性、等长/阻抗与 PDN 平面电容 |

---

## 三、严重度分级标准（P0 / P1 / P2）

- **🔴 P0（必死 / 阻断投板）**：上电即冒烟、功能完全不可用、器件超绝对最大额定值、硬件死锁或无法启动。**必须修改后才能制板。**
  - 典型例子：电源与地短路/反接、TX-TX/RX-RX 接反、LDO 压差不足或 $T_J \ge T_{J,\max}$、ADC/IO 输入超耐压（如 5V 直连非 5V 容忍 3.3V 引脚）、DCDC 反馈电阻算错导致输出过压、电感 $I_{\text{peak}} \ge I_{\text{sat}}$、MCU BOOT/NRST 逻辑锁死、I2C 缺失上拉或无解。
- **🟡 P1（工程隐患 / 强烈建议修改）**：实验室常温下可能跑通，但在工业现场（高低温、EMC、长线、批量公差）存在失效或稳定性风险。
  - 典型例子：L2 工业板对外接口缺 TVS/防反接、LDO/MOSFET 热裕量不足（$<20^\circ\text{C}$）、ADC 采样前端源阻抗 $>10\text{ k}\Omega$ 且无缓冲电容、电源走线按 IPC-2152 温升超标、BOM 与网表位号不一致、跨页关键信号出现单引脚悬浮。
- **⚪ P2（教科书建议 / 默认折叠）**：不改也能稳定量产，仅属于锦上添花的工艺/可测性/EMC 冗余优化（如额外预留 0Ω 电阻、多加测试点、丝印方向建议、次要电源多加一颗滤波电容）。**必须放入 `<details>` 折叠块中输出。**

---

## 四、开箱即用标准作业程序（Out-of-the-Box SOP，3 步直出 PDF）

> **Windows Python 避坑提示**：若 `python` 命中 WindowsApps 假壳报错，优先依次尝试：
> `"$env:LOCALAPPDATA\Python\bin\python.exe"` → `py` → `python3` → `python`（不要在多个命令里反复摸索）。

### Step 0：MCP 实时联动前置（可选，优先检测）

若当前环境已挂载 `easyeda-pro` MCP 工具且用户未直接提供离线工程文件：
1. 先调用 `easyeda_live_status` 检查扩展桥接状态（`connected: true` 且存在活动文档）。
2. **自动拉取工程数据**（免手动导出）：
   - 优先调用 `easyeda_export_netlist` 与 `easyeda_export_bom` 导出到 `review_output/source/`，直接接入 Step 1 的 `run_pipeline.py --enet ... --bom ...`；若需完整工程归档，也可调用 `easyeda_export_project_archive`（注意检查导出格式是否兼容 `parse_easyeda.py`）。
3. **并入嘉立创原生规则检查**：
   - 按当前文档类型按需调用 `easyeda_run_schematic_erc`、`easyeda_find_unconnected_pins`、`easyeda_verify_connections`、`easyeda_compare_schematic_pcb`、`easyeda_run_drc`、`easyeda_get_pcb_airwires`，将原生报错与未连接/飞线结果合并到后续 `P0/P1` 清单中。
4. 若 `easyeda_live_status` 返回未连接或环境无 MCP，直接回退至 Step 1 使用离线 `.epro2` / `.enet + bom.csv`。

### Step 1：一条命令完成解析 + 预审 + 高清原图 + 2D 热力图/PDN/SI 仿真

**严禁**手写临时脚本去一行行翻几千行的 `circuit_context.json`！直接运行一键总控脚本 [run_pipeline.py](./scripts/run_pipeline.py)：

```powershell
python .agents/skills/easyeda-hw-review/scripts/run_pipeline.py --epro2 "<path/to/project.epro2>" --out-dir review_output
# 若仅有 .enet + bom.csv：
python .agents/skills/easyeda-hw-review/scripts/run_pipeline.py --enet "<board.enet>" --bom "<bom.csv>" --out-dir review_output
```

该命令 5 秒内自动产出：
1. `review_output/audit_summary.json`（**直接读取此精炼文件即可**）：已自动汇总关键 IC 引脚连通表、**嘉立创短接标识（Short-Symbol / Net Tie）桥接清单（`net_ties`）与合并后的等效网络别名（`shorted_aliases`）**、**全板原理图标称值 vs 立创物料（LCSC）错配清单**、过滤掉通用未用 GPIO 后的**真悬空引脚**、各电源轨去耦电容与 PCB 最小线宽、以及自动识别出的专项电路域（`ethernet_phy` / `rs485_can` / `isolation_opto` / `ddr`）。
2. `review_output/assets/sch_*.png` & `pcb_*.png`：嘉立创原生高清彩色原理图与 PCB 图（零 GUI 截屏）。
3. `review_output/assets/thermal_sim.png`、`pdn_sim.png`、`si_sim.png` 与 `sim_results.json`：2D 板级热扩散热力图、PDN 合规区/反谐振峰图、SI 规范模板图。

若 `detected_special_domains` 非空，再按需读取 [special_circuits.md](./references/special_circuits.md)。

### Step 2：分域检查与强制脚本验算

针对不同电路模块，调用 [calc_hw.py](./scripts/calc_hw.py) 完成所有定量验算（将参数替换为 `circuit_context.json` 中提取的真实值）：

1. **电源树与功率热设计**
   - DCDC / LDO 反馈分压核验：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py divider --vref 0.8 --rtop 33k --rbot 10k --tol 1
     ```
   - LDO 功耗与结温核验（L2 默认 `--ta 55`）：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py ldo --vin 12 --vout 3.3 --iout 250m --rja 60 --ta 55 --vdrop 1.1
     ```
   - MOSFET 导通/开关损耗与栅极驱动核验：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py mosfet --irms 3 --rds 25m --rja 50 --ta 55 --vgs 3.3 --vgsth 1.8
     ```
   - Buck 电感纹波与饱和电流核验：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py buck --vin 24 --vout 5 --iout 2 --fsw 500k --ind 10u --isat 4.2
     ```
   - 电源走线载流与压降（IPC-2152，若 `.epcb` 提供线宽或用户提供线宽）：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py trace --current 2.5 --width-mm 1.0 --oz 1 --layer external --with-plane --dt 10 --length-mm 60
     ```
2. **模拟采集与分压前端（L2 重点）**
   - 电压采集分压极值与戴维南源阻抗核验（通过 `--vmax` 检查是否超 MCU ADC 耐压）：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py divider --vin 28 --rtop 100k --rbot 10k --tol 1 --vmax 3.3
     ```
   - RC 抗混叠/滤波截止频率与 12-bit/16-bit 建立时间核验：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py rc --r 1k --c 100n --fsig 1k --filter-type lp
     ```
3. **数字接口与启动链**
   - 核查 `circuit_context.json` 中 UART（TX-RX 交叉）、SPI（MOSI/MISO/CLK/CS）、CAN/RS485（收发器方向引脚与 120Ω 终端电阻、ESD/TVS）、SWD/JTAG、BOOT/NRST 电平状态。
   - I2C 上拉电阻窗口核验：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py i2c --vdd 3.3 --cbus 100p --mode fast --rpull 4.7k
     ```
4. **高速接口与 PDN（仅 L3 强制执行）**
   - 计算核心电源轨 PDN 目标阻抗与去耦电容自谐振频率（SRF）：
     ```powershell
     python .agents/skills/easyeda-hw-review/scripts/calc_hw.py pdn --vrail 1.1 --ripple-pct 3 --imax 3 --dt-response 20u --cap 100n --esl 0.5n
     ```
   - 检查差分对 AC 耦合电容位置、端接电阻、参考平面完整性及 6 层叠层规划。
5. **专项电路审查（按需加载）**
   - 若板卡包含 **隔离电源/光耦、RS485/CAN、以太网 PHY（RMII/RGMII/MDI）、DDR3/DDR4**，必须读取并执行专项规则库：[special_circuits.md](./references/special_circuits.md)，并调用对应脚本子命令（`opto` / `rs485` / `xtal` / `ddr`）。

---

## 五、默认交付标准（对话精要 + 正式图文 A4 PDF 同步直出）

**开箱即用红线**：只要用户发起硬件审查（除非用户明确说“只要纯文字不要 PDF”），**必须默认自动完成以下两项交付**，禁止只输出纯文字等用户追问 PDF：

1. **自动生成正式图文版 A4 PDF**：
   - 将完整审查与详细设计报告写入 `review_output/<项目名>_硬件审查与设计报告_V1.0.md`（正式黑白排版，**PDF 正文严禁出现彩色 Emoji 或原始 LaTeX `$...$` 源码**，状态一律用 `[PASS]`/`[WARN]`/`[FAIL]`/`[P0]`/`[P1]`/`[TBD]`，嵌入 `assets/sch_*.png`、`assets/pcb_*.png`、`assets/thermal_sim.png`、`assets/pdn_sim.png`、`assets/si_sim.png`）。
   - 调用 `export_pdf.py` 一键导出带**第 1 页可点击纸质目录页 + PDF 侧边栏多级书签**的最终 PDF：
     ```powershell
     python .agents/skills/hw-design-report/scripts/export_pdf.py -i "review_output/<项目名>_硬件审查与设计报告_V1.0.md" -o "review_output/<项目名>_硬件审查与设计报告_V1.0.pdf"
     ```
2. **对话中直接给出精炼结论与 PDF 链接**：
   - 审查结论（`放行 / 有条件放行 / 阻断投板`）与 P0/P1/P2 计数
   - 定量验算汇总表（`calc_hw.py` 实测值）
   - 🔴 P0（逐条含 `[网络名] + [位号.引脚] + [依据与整改]`）、🟡 P1、⚪ P2（`<details>` 折叠）
   - 整改核对清单（Action Checklist）与生成的 PDF 可点击链接。
3. **MCP 画布定位与高亮联动（仅 MCP 已连接时按需执行）**：
   - 报告交付后，若 `easyeda-pro` MCP 处于连接状态，可根据用户需要调用只读定位工具（`easyeda_navigate_component`、`easyeda_navigate_region`、`easyeda_highlight_net`）在嘉立创 EDA 界面中直接聚焦 `P0`/`P1` 问题器件或高亮问题网络，辅助快速修改。
