---
name: hw-design-report
description: >-
  Enterprise IPD/LLD Hardware Detailed Design Document (硬件详细设计报告) generator
  in formal monochrome print-ready style. Use when the user asks to write or generate
  an enterprise hardware design specification, LLD report, or review-ready engineering
  document from EasyEDA Pro projects (circuit_context.json) for L2 (2-4 layer industrial
  control/acquisition) or L3 (6-layer high-speed) boards.
---

# 大企业 IPD / LLD 硬件详细设计报告规范 (`hw-design-report`)

本技能用于基于嘉立创 EDA 专业版工程解析结果（`circuit_context.json`）与定量验算结果（`calc_hw.py`），生成符合大企业 IPD（集成产品开发）流程标准的 **硬件详细设计报告（Low-Level Design, LLD）**，采用**正式黑白排版风格**，适用于评审归档、生产交底与客户交付。

---

## 一、编写红线与数据溯源要求

1. **禁止看图编造**：编写报告前，必须先确认工作区已存在由 `easyeda-hw-review/scripts/parse_easyeda.py` 生成的 `circuit_context.json`。若尚未生成，先调用该脚本解析用户的 `.epro2` 或 `.enet + bom.csv`。报告中所有**位号、网络名、器件型号、封装、LCSC 编号**必须与 `circuit_context.json` 严格一致。
2. **定量数据必须脚本验算（原理图参数优先）**：报告中所有分压/反馈电压、LDO/MOSFET 结温、Buck 电感纹波、RC 截止频率与建立时间、IPC-2152 载流线宽、PDN 目标阻抗，必须调用 `easyeda-hw-review/scripts/calc_hw.py` 计算并填入表格；若器件原理图标称值与绑定的立创商城物料参数不一致，报告中给出 `[WARN]` 提示以便 SMT 前核对，所有定量计算与电路分析一律以**原理图标称值**为准；尚未实测的物理量（如实测温升、实测纹波）统一填写 `TBD（待试产实测）`，严禁编造数据。
3. **按板型裁剪章节**：
   - **L2（2~4 层工控/采集板，默认主力）**：重点详写第 4 章（电源与热设计）、第 6 章（模拟采集与调理前端）、第 7 章（工业接口与 EMC/TVS 防护）及第 9 章（4 层叠层与地分区）；第 8 章可精简为“关键信号布线约束”。
   - **L3（6 层高速数字/混合信号板）**：第 8 章（高速信号完整性与 PDN 目标阻抗设计）与第 9 章（6 层叠层与阻抗控制表）为**强制详写章节**。

---

## 二、正式黑白排版风格规范（Formal Monochrome Style）

为确保文档直接导出 Word/PDF 或黑白打印时呈现大厂工程规范质感，**必须严格遵守以下排版约束**：

1. **零彩色 Emoji**：全文标题、正文、表格与列表**严禁出现任何彩色 Emoji**（如 🚀、🔴、🟡、✅、⚠️ 等）。状态与严重度一律使用等宽文本标签：`[PASS]`、`[WARN]`、`[FAIL]`、`[P0]`、`[P1]`、`[OPEN]`、`[CLOSED]`、`[TBD]`。
2. **严格多级编号**：统一采用阿拉伯数字分级编号（`1.`、`1.1`、`1.1.1`），不混用“一、二、三”与数字编号。
3. **黑白灰度图表**：所有 Mermaid 架构图、电源树、时钟树、时序图必须在代码块首行声明灰度主题：
   ```mermaid
   %%{init: {'theme': 'neutral'}}%%
   flowchart LR
       A["24V_IN (J1)"] --> B["防反接与TVS (D1/Q1)"]
       B --> C["BUCK 5V/2A (U1)"]
       C --> D["LDO 3.3V/0.5A (U2)"]
   ```
4. **表格规范**：
   - 所有数值列必须在表头标明物理单位（如 `额定电流 (A)`、`结温估算 (°C)`、`线宽 (mm)`）。
   - 表格单元格简明对齐，避免在单个单元格内堆砌大段文字。
5. **原理图/PCB 视图渲染、解析仿真图表与 PDF 一键导出**：
   - 如需在报告中嵌入 **原理图缩览与 PCB 顶/底层布局图**，严禁使用 GUI 截屏；优先调用 [render_epro2_views.py](./scripts/render_epro2_views.py) 直接从 `.epro2` 离线渲染 300-DPI 黑白矢量图（若用户已手工导出官方高清原理图/PCB PNG，可直接替换对应路径嵌入）：
     ```powershell
     python .agents/skills/hw-design-report/scripts/render_epro2_views.py --epro2 <project.epro2> --out-dir report_assets
     ```
   - 如需在报告中纳入 **PDN 频域阻抗仿真、信号完整性（SI）仿真与热网络/载流仿真图表**，运行 [sim_hw.py](./scripts/sim_hw.py) 生成 300-DPI 黑白灰度工程图与 `sim_results.json`（文档中须明确标注为“解析/等效电路仿真”，不得伪称 3D FEM 或实测）：
     ```powershell
     python .agents/skills/hw-design-report/scripts/sim_hw.py --context circuit_context.json --out-dir report_assets
     ```
   - 编写完正式黑白版 Markdown 报告后，调用 [export_pdf.py](./scripts/export_pdf.py) 导出 A4 受控打印版 PDF（默认自动生成**第 1 页可点击纸质印刷式目录页** + **PDF 侧边栏多级书签 `/Outlines`** + 页眉页脚页码）：
     ```powershell
     python .agents/skills/hw-design-report/scripts/export_pdf.py -i <report.md> -o <report.pdf>
     ```

---

## 三、IPD / LLD 硬件详细设计报告标准模板

按以下章节结构完整输出（保存为 `<项目名>_硬件详细设计报告_V1.0.md` / `.pdf`）：

```markdown
# <项目名称> 硬件详细设计说明书

## 文档受控信息

| 项目 | 内容 | 项目 | 内容 |
| :--- | :--- | :--- | :--- |
| 文档编号 | `HW-<PROJECT>-001` | 文档版本 | `V1.0` |
| 板型等级 | `L2（2~4层工控/采集板）` / `L3（6层高速板）` | 密级 | `内部公开 / 机密` |
| 关联工程 | `<project.epro2 / board.enet>` | 关联 BOM | `<bom.csv>` |
| 编写人 | `<Name>` | 审核/批准 | `<Reviewer / Approver>` |
| 编写日期 | `<YYYY-MM-DD>` | 状态 | `评审中 / 已归档` |

### 修订记录

| 版本 | 修订日期 | 修订人 | 修订说明 |
| :--- | :--- | :--- | :--- |
| V1.0 | `<YYYY-MM-DD>` | `<Name>` | 初始版本，基于 `circuit_context.json` 与定量验算生成 |

---

## 1. 概述与设计目标

### 1.1 项目背景与功能定位
简述单板在整机系统中的角色、核心业务功能与适用场景。

### 1.2 核心电气与环境指标

| 指标类别 | 参数名称 | 设计规格 | 备注 |
| :--- | :--- | :--- | :--- |
| 供电输入 | 额定输入电压范围 | 如 `24V DC (18V ~ 30V)` | 防反接 + 浪涌保护 |
| 环境条件 | 工作环境温度 $T_A$ | 如 `-20 °C ~ +55 °C` (L2) | 机箱内自然散热 |
| 尺寸与层数 | PCB 尺寸 / 层数 / 铜厚 | 如 `100 mm x 80 mm / 4层 / 1 oz` | 嘉立创标准工艺 |
| 可靠性 | 热降额准则 | $T_J \le T_{J,\max} - 20^\circ\text{C}$ | 满载最坏工况 |

---

## 2. 系统总体架构

### 2.1 硬件系统框图
使用 `%%{init: {'theme': 'neutral'}}%%` 的 Mermaid `flowchart` 绘制主控、电源、采集前端、存储、通信接口及隔离边界。

### 2.2 核心器件选型清单
*(严格从 `circuit_context.json` 提取位号、型号与封装)*

| 功能模块 | 位号 | 器件型号 (MPN) | 立创编号 (LCSC) | 封装 | 关键规格与选型依据 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 主控 MCU/SoC | `U1` | ... | `Cxxxxx` | ... | ... |
| 主电源 DCDC | `U2` | ... | `Cxxxxx` | ... | ... |

---

## 3. 电源系统详细设计

### 3.1 电源树（Power Tree）
使用 Mermaid `neutral` 主题绘制各电源轨的输入来源、转换拓扑、输出电压与额定电流。

### 3.2 电源功耗预算表

| 电源轨网络名 | 电压 (V) | 转换器件 (位号) | 典型电流 (mA) | 峰值电流 (mA) | 额定输出能力 (mA) | 裕量评估 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `VCC_5V0` | 5.0 | `U2` | ... | ... | ... | `[PASS]` |

### 3.3 关键电源电路定量验算（`calc_hw.py` 溯源）
- **反馈分压精度**：列出 `Rtop/Rbot` 位号、阻值、精度与 `calc_hw.py divider` 输出的 `Vout_min / Vout_nom / Vout_max`。
- **电感纹波与饱和裕量**：列出 `calc_hw.py buck` 输出的 $\Delta I_L$、纹波比、$I_{\text{peak}}$ 与 $I_{\text{sat}}$ 对比。
- **LDO / MOSFET 热设计评估**：列出 `calc_hw.py ldo` / `mosfet` 在目标 $T_A$ 下的功耗 $P_{\text{diss}}$、温升 $\Delta T$ 与估算结温 $T_J$。

### 3.4 上电与掉电时序要求
说明各电源轨的上电先后顺序、复位释放延迟及掉电防倒灌措施。

---

## 4. 时钟、复位与启动配置

### 4.1 时钟树与晶振匹配
列出主晶振、RTC 晶振及外部时钟源的位号、频率、负载电容计算与布线包地要求。

### 4.2 复位电路与启动模式（Boot）配置表

| 控制信号网络名 | 关联引脚 | 上下拉器件与阻值 | 默认上电电平 | 功能说明 |
| :--- | :--- | :--- | :--- | :--- |
| `NRST` | `U1.7` | `R1 (10k), C1 (100n)` | 延迟拉高 | RC 时间常数 $\tau = 1\text{ ms}$ |
| `BOOT0` | `U1.44` | `R2 (10k 到 GND)` | 低电平 `0` | 主 Flash 启动 |

---

## 5. 核心功能模块与模拟采集前端（L2 重点）

### 5.1 模拟信号调理与分压网络
- 列出采集通道对应网络名、分压电阻与钳位保护器件。
- 附上 `calc_hw.py divider` 输出的最坏输入电压、戴维南源阻抗 $R_{\text{th}}$ 与 MCU ADC 引脚耐压对比。

### 5.2 抗混叠 RC 滤波与建立时间
- 附上 `calc_hw.py rc` 输出的截止频率 $f_c$、12-bit/16-bit 建立时间与采样率匹配结论。

### 5.3 基准电压源与模拟地处理
说明 `VREF+` 滤波去耦、运放供电轨余量及 `AGND` 与 `DGND` 单点桥接位置（如磁珠/0Ω电阻位号）。

---

## 6. 通信与对外接口设计

### 6.1 接口总览与引脚定义

| 接口名称 | 连接器位号 | 协议类型 | 关键网络名 | 防护等级 / 器件 |
| :--- | :--- | :--- | :--- | :--- |
| RS485 工业总线 | `J2` | RS485 | `RS485_A`, `RS485_B` | TVS `D2` + 120Ω `R10` |

### 6.2 总线参数核验
- **I2C 总线**：附上 `calc_hw.py i2c` 输出的上拉电阻允许窗口 $[R_{\min}, R_{\max}]$ 与实际取值判定。
- **工业端口防护（L2 重点）**：说明防反接、TVS 选型（击穿电压 $V_{BR}$ 与钳位电压 $V_C$）、ESD 阵列结电容与电气隔离耐压。

---

## 7. 高速信号完整性与 PDN 设计（L3 必填 / L2 简略）

### 7.1 高速接口阻抗与等长约束表

| 信号组 | 拓扑类型 | 目标阻抗 ($\Omega$) | 组内等长公差 (mm) | 参考平面要求 |
| :--- | :--- | :--- | :--- | :--- |
| `USB_DP/DM` | 差分 | `90 ± 10%` | `±0.5` | 完整 `GND` 相邻层 |

### 7.2 PDN 目标阻抗与去耦配置（`calc_hw.py pdn`）
列出核心电源轨的目标阻抗 $Z_{\text{target}}$（$\text{m}\Omega$）、大容值储能电容需求及多容值 MLCC 的 SRF 覆频分配。

---

## 8. PCB 布局布线与叠层工艺规范

### 8.1 推荐叠层结构（嘉立创工艺适配）
给出 4 层（`L1:Sig - L2:GND - L3:PWR - L4:Sig`）或 6 层（`L1:Sig - L2:GND - L3:Sig - L4:PWR - L5:GND - L6:Sig`）叠层表及介质/铜厚建议。

### 8.2 关键电源走线载流规范（IPC-2152）

| 电源网络 | 最大电流 (A) | 所在层 / 铜厚 | `calc_hw.py trace` 最小线宽 (mm) | 设计线宽 (mm) | 估算压降 (mV) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `24V_IN` | ... | `Top / 1 oz` | ... | ... | ... |

### 8.3 分区布局与 DFM 工艺要求
简述强弱电/模拟数字分区、发热器件散热过孔、SMT 拼板工艺边及测试点预留规范。

---

## 9. 硬件审查闭环与风险跟踪

引用 `easyeda-hw-review` 审查结果，跟踪遗留项闭环状态：

| 编号 | 级别 | 定位（网络 / 位号.引脚） | 问题描述 | 整改措施 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `[P0]` | ... | ... | ... | `[CLOSED]` / `[OPEN]` |

---

## 10. 单板 Bring-up 测试与验证计划

| 测试阶段 | 测试项 | 判定标准 | 实测记录 |
| :--- | :--- | :--- | :--- |
| 上电前静态检查 | 各电源轨对地阻抗 | 无短路，与正常板阻值一致 | `[TBD]` |
| 空载上电 | 各路电源输出电压与纹波 | 误差 $\le \pm 2\%$，纹波符合规格 | `[TBD]` |
| 满载热测试 | LDO/DCDC/MOSFET 表面温度 | 推算 $T_J \le T_{J,\max} - 20^\circ\text{C}$ | `[TBD]` |
| 接口与采集 | 通信误码率 / ADC 线性度 | 连续通信无丢包，采样精度达标 | `[TBD]` |
```
