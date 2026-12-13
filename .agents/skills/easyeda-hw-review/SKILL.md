---
name: easyeda-hw-review
description: >-
  Deterministic hardware schematic and PCB review SOP for EasyEDA Pro (嘉立创 EDA 专业版).
  Use when the user asks to review, audit, or check an EasyEDA Pro hardware design
  (.epro2 archive, or .enet netlist + bom.csv), especially for 2-4 layer industrial
  control/acquisition boards (L2) and 6-layer high-speed boards (L3). Enforces zero
  GUI automation, zero PDF-guessing, Python-verified calculations, and L1/L2/L3 +
  P0/P1/P2 severity grading.
---

# 嘉立创 EDA 专业版硬件自动化审查 SOP (`easyeda-hw-review`)

本技能用于对 **嘉立创 EDA 专业版（EasyEDA Pro）** 导出的工程文件执行**零幻觉、定量化、分级裁剪**的硬件设计审查，主力覆盖 **L2（2~4 层工控/采集板）**，同时支持 **L1（原型验证板）** 与 **L3（6 层高速数字/混合信号板）**。

---

## 一、全局红线（不可违背）

1. **严禁接管电脑（No GUI Control）**
   - 绝对禁止调用任何键鼠控制、屏幕点击或桌面自动化工具去操作嘉立创 EDA 界面。
   - 若缺少输入文件，仅以文字指引用户导出：`文件 -> 另存为工程文件 (.epro2)`，或 `导出 -> 网表 (.enet)` + `导出 -> BOM (.csv)`。
2. **零幻觉读图（No PDF/Image Guessing）**
   - 严禁通过查看 PDF 或原理图截图去猜测引脚连接、网络归属或跨页走线。
   - **必须**先运行解析脚本 [parse_easyeda.py](./scripts/parse_easyeda.py) 将 `.epro2` 或 `.enet` + `bom.csv` 转化为结构化 `circuit_context.json`（自动按 `Net Name` 合并跨页网络），所有审查结论必须基于该 JSON 中的实际连通关系。
   - 若用户仅提供 PDF 原理图，直接告知无法保证零幻觉审查，要求提供 `.epro2` 或 `.enet + bom.csv`。
3. **确定性验算（Zero Mental Math）**
   - 严禁大模型口算任何电路参数。
   - 凡涉及 **分压比/DCDC 反馈、LDO 功耗与温升、MOSFET 损耗与温升、RC 截止频率与建立时间、IPC-2152 走线载流/压降、PDN 目标阻抗与电容 SRF、I2C 上拉阻值窗口、Buck 电感纹波与饱和裕量、光耦 CTR 饱和裕量、RS485 失效保护偏置、晶振负载电容匹配、DDR 时序 Skew/VTT 功耗**，**必须**调用 [calc_hw.py](./scripts/calc_hw.py) 执行计算，并将脚本输出的关键数值写入审查结论。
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

## 四、审查标准作业程序（SOP）

### Step 1：解析工程文件，构建 `circuit_context.json`

根据用户提供的文件类型，调用 [parse_easyeda.py](./scripts/parse_easyeda.py)：

```powershell
# 方式 A：直接解析 .epro2 工程压缩包（推荐）
python .agents/skills/easyeda-hw-review/scripts/parse_easyeda.py --epro2 <path/to/project.epro2> -o circuit_context.json --summary

# 方式 B：解析 .enet 网表 + bom.csv
python .agents/skills/easyeda-hw-review/scripts/parse_easyeda.py --enet <path/to/board.enet> --bom <path/to/bom.csv> -o circuit_context.json --summary

# 方式 C：.epro2 结合外部更完整的 bom.csv
python .agents/skills/easyeda-hw-review/scripts/parse_easyeda.py --epro2 <path/to/project.epro2> --bom <path/to/bom.csv> -o circuit_context.json --summary
```

解析完成后，读取 `circuit_context.json`，优先核查：
1. `summary` 与 `anomalies.single_pin_nets`（排查误标网络名导致的跨页断连或悬空引脚）。
2. `anomalies.bom_vs_netlist`（排查网表与 BOM 器件遗漏/多出）。
3. `power_rails`（盘点所有电源轨电压、挂载 IC 数量与去耦电容覆盖率）。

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

## 五、强制输出模板

审查报告必须严格按以下结构输出：

```markdown
# 硬件设计审查报告：<项目名称>

- **审查等级**：`L2（2~4层工控/采集板）` *(或 L1 / L3)*
- **数据源**：`circuit_context.json`（来源：`<文件名>`，器件数 `N`，网络数 `M`，跨页合并网络 `K`）
- **审查结论**：`[放行 / 有条件放行 / 阻断投板]` — 🔴 P0: `X` 项 | 🟡 P1: `Y` 项 | ⚪ P2: `Z` 项（已折叠）

## 1. 定量验算汇总表（`calc_hw.py` 实测输出）
| 验算项 | 关联网络 / 器件 | 输入条件 | 计算结果 | 判定 |
| :--- | :--- | :--- | :--- | :--- |
| ... | ... | ... | ... | PASS / P1 / P0 |

## 2. 🔴 P0 必死缺陷（阻断投板，必须修改）
> 每条必须严格遵循：`[网络名]` | `[位号.引脚]` | `[计算值或 Datasheet 依据]`
1. **[缺陷简述]**
   - **定位**：`[NET_NAME]` / `[U1.12, R3.2]`
   - **定量/规格依据**：`calc_hw.py` 输出结果或具体器件 Datasheet 参数
   - **后果与整改**：一句话说明失效机理 + 给出具体修改参数（如阻值/型号/连线）。

## 3. 🟡 P1 工程隐患（强烈建议整改）
1. **[隐患简述]**
   - **定位**：`[NET_NAME]` / `[位号.引脚]`
   - **定量/规格依据**：...
   - **后果与整改**：...

## 4. ⚪ P2 教科书级优化建议（默认折叠）
<details>
<summary>点击展开 P2 建议（共 Z 项，不影响功能与工业量产）</summary>

1. **[建议简述]** — `[网络名]` / `[位号.引脚]` / `[依据与建议]`

</details>

## 5. 整改核对清单（Action Checklist）
- [ ] (P0) ...
- [ ] (P1) ...
```
