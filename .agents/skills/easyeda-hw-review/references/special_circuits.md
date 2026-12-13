# 专项电路审查细则（`special_circuits.md`）

本参考文档作为 `easyeda-hw-review` 的专项审查补充规则库，覆盖工业控制与高速数字板中最易出错的 5 类专项电路。审查时仍须严格遵守全局红线：**所有结论必须绑定 `[网络名] + [位号.引脚] + [计算值或 Datasheet 依据]`**，并按 L1/L2/L3 与 P0/P1/P2 分级裁剪。

---

## 1. 隔离电源与光耦 / 数字隔离器（L2 / L3 重点）

### 1.1 隔离边界与安规
- **🔴 P0：原副边地短接或跨越隔离带走线**
  - 检查 `circuit_context.json` 中隔离器件（光耦、数字隔离器、隔离 DC-DC）原边电源/地（如 `GND`, `VCC_5V`）与副边电源/地（如 `GND_ISO`, `VCC_ISO`）是否意外合并到同一网络。
- **🟡 P1：隔离带爬电距离与开槽不足**
  - 24V 工业信号隔离（1kV~2.5kVrms）建议原副边铜皮间距 $\ge 2.5\text{ mm}$；AC/高压隔离按 IEC 62368-1 评估。
  - 隔离电源原副边之间若加跨接 Y 电容（通常 `1nF ~ 2.2nF / 2kV~3kV`），须确认耐压与安规等级（Y1/Y2）。
- **🟡 P1：数字隔离器（如 ADuM / CA-IS / Si86xx）双侧去耦与默认输出态**
  - 原边 `VDD1` 与副边 `VDD2` 必须**各自**紧靠引脚配置 `100nF` 去耦电容；检查掉电默认态（Default High/Low）是否会导致电机/继电器误动作。

### 1.2 光耦饱和驱动与 CTR 降额（强制调用 `calc_hw.py opto`）
- 工业级光耦（如 PC817 / TLP291 / EL357N）必须按**最低分档 $\text{CTR}_{\min}$**（如 50%）并叠加温度/老化降额系数（默认 `0.5 ~ 0.7`）计算饱和裕量：
  ```powershell
  python .agents/skills/easyeda-hw-review/scripts/calc_hw.py opto --vin 24 --vf 1.2 --rled 4.7k --ctr-min 50 --vcc-out 3.3 --rpull 10k
  ```
- **🔴 P0**：过驱动系数 $K_{\text{sat}} < 1.0$（无法可靠饱和拉低，高温下必丢信号），或 $I_F > I_{F,\max}$（烧毁发光二极管），或限流电阻功率超封装额定（如 0402 超过 62.5mW，0603 超过 100mW）。
- **🟡 P1**：$1.0 \le K_{\text{sat}} < 2.0$（老化或高温下饱和裕量不足），或 24V 直流输入光耦缺少反并联保护二极管（防反接击穿 LED，常规光耦 $V_R \approx 5\text{ V}$）。

---

## 2. RS485 与 CAN 工业总线（L2 重点）

### 2.1 RS485 专项检查（强制调用 `calc_hw.py rs485`）
- **🔴 P0：A/B 极性接反或 DE/RE 方向控制锁死**
  - 核查收发器 `DE`（高有效）与 `/RE`（低有效）是否误接固定电平导致无法收发，或自动收发电路（三极管/门电路）逻辑反向。
- **🟡 P1：缺少 120Ω 终端电阻预留或失效保护偏置（Fail-Safe）**
  - 非内置真失效保护的收发器（如老式 MAX485/SP485），总线空闲时需确认上下拉电阻能否提供 $V_{AB,\text{idle}} > 200\text{ mV}$：
    ```powershell
    python .agents/skills/easyeda-hw-review/scripts/calc_hw.py rs485 --vcc 3.3 --rbias 1k --rterm 120 --nodes 32 --ul 0.125
    ```
- **🟡 P1（L2 必查）：对外接口三级防护缺失**
  - 工业现场 RS485 接口建议配置：总线专用 TVS（如 `SM712`，非对称 `-7V/+12V` 钳位）+ 限流电阻/PTC（`10Ω` 或自恢复保险丝）+ 共模电感（可选）。若使用普通 5V 单向 TVS 钳位 A/B 线，负共模电压（-7V）下会直接导通拉死总线（**🔴 P0**）！

### 2.2 CAN 专项检查
- **🔴 P0：供电电压与逻辑电平不匹配**
  - 典型 5V CAN 收发器（如 TJA1050 / MCP2551）的 `RXD` 输出为 5V，若直连非 5V 容忍的 3.3V MCU 引脚会击穿 IO；应选用 `TJA1051T/3`（带 `VIO` 独立逻辑供电）或 `SN65HVD230`（3.3V 供电）。
- **🟡 P1：终端电阻与分裂终端（Split Termination）**
  - 节点应预留 `120Ω`（或 `60Ω + 60Ω` 中点接 `4.7nF~100nF` 电容到地）终端电阻及 CAN 专用双向 TVS（如 `PESD1CAN` / `NUP2105L`，结电容 $<30\text{ pF}$）。
- **🟡 P1**：检查 `S`（Silent/Standby）引脚是否接地或由 MCU 可控（悬空可能导致收发器进入静默模式无法发送）。

---

## 3. 以太网 PHY（10/100M RMII & 1000M RGMII）（L2 / L3 重点）

### 3.1 时钟与晶振（强制调用 `calc_hw.py xtal`）
- **🔴 P0：时钟精度与频率错误**
  - 10/100M RMII 参考时钟必须为 **50 MHz ±50 ppm**（或 PHY 接 **25 MHz ±50 ppm** 晶振倍频输出 50MHz 给 MAC）；严禁使用 MCU 内部 RC 振荡器作为以太网时钟源。
  - 核查晶振负载电容匹配：
    ```powershell
    python .agents/skills/easyeda-hw-review/scripts/calc_hw.py xtal --c1 22p --c2 22p --cstray 4p --cl-target 15p
    ```
- **🟡 P1：RMII `REF_CLK` 串联匹配与等长**
  - 50MHz `REF_CLK`、TXD[1:0]、TX_EN、RXD[1:0]、CRS_DV 建议源端串联 `22Ω ~ 33Ω` 匹配电阻，减少过冲与 EMI 辐射。

### 3.2 PHY 模拟偏置与配置引脚（Strapping Pins）
- **🔴 P0：`RBIAS` / `REXT` 精密偏置电阻缺失、阻值错误或精度非 1%**
  - 如 LAN8720A 要求 `12.1kΩ 1%`、DP83848 要求 `4.87kΩ 1%`、RTL8201F/YT8512 要求 `2.49kΩ 1%`、W5500 要求 `12.4kΩ 1%`（按具体芯片 Datasheet 核对）。
- **🟡 P1：PHY 地址与模式 Strapping 引脚冲突**
  - 核查 `PHYAD0/1/2`、`MODE[2:0]`、`nINTSEL` 等复用引脚在复位释放瞬间的上下拉状态是否与软件驱动一致，且 LED 驱动极性未把 Strapping 拉反。
- **🟡 P1：PHY 内部 1.2V LDO（`VDDCR` / `REGOUT`）去耦缺失**
  - 如 LAN8720A 的 `VDDCR` 需接 `1uF + 470pF`（或 Datasheet 指定低 ESR 电容），漏接会导致 PHY 无法起振或频繁掉线。

### 3.3 MDI 差分对、网络变压器与 RJ45
- **🔴 P0：MDI 中心抽头（CT）偏置错误**
  - 电流驱动型 PHY（如 LAN8720A、DP83848、W5500）要求变压器 PHY 侧 `TX_CT` / `RX_CT` 接 `3.3V`（并经 `100nF` 退耦到地），且 `TXP/TXN`、`RXP/RXN` 需按芯片要求接 `49.9Ω 1%` 上拉到 `3.3V`（或电压驱动型 PHY 如 RTL8211F 仅需 `100nF` 电容接地、**严禁**接电源，接错必烧 PHY！）。
- **🟡 P1：Bob-Smith 端接与高压隔离电容**
  - 网口侧（Line Side）未用线对及中心抽头通常经 `75Ω` 电阻汇合后通过 **`1nF / 2kV`** 高压电容接机壳地（`PGND/Chassis`），并确认变压器下方各层铜皮已挖空（隔离区无数字地平面侵入）。
- **🟡 P1（2 层板特别注意）**：MDI 差分对（`TX±`, `RX±`）要求 `100Ω` 差分阻抗，2 层板难以精准控阻时，应尽量缩短 PHY 到变压器的走线（$<25\text{ mm}$）并保持紧耦合与完整底层参考地。

---

## 4. DDR3 / DDR4 高速存储（仅 L3 6 层及以上强制检查）

### 4.1 关键基准与校准电阻
- **🔴 P0：`ZQ` 校准电阻错误**
  - DDR3/DDR4 颗粒及控制器侧 `ZQ` 引脚必须各自通过 **`240Ω ±1%`** 电阻接地（严禁多颗共用一颗 `240Ω` 电阻）。
- **🔴 P0：`VREFCA`（及 DDR3 `VREFDQ`）基准电压异常**
  - 须由 `VDDQ` 经 `1kΩ ±1%` 等值分压得到 `0.5 × VDDQ`（DDR4 为 `0.60V`），并就近配置 `100nF` 去耦电容；禁止用 5% 电阻或大阻值（$>10\text{ k}\Omega$）分压。

### 4.2 拓扑、VTT 端接与时序等长（强制调用 `calc_hw.py ddr`）
- **🟡 P1：Fly-by 地址/命令/控制线 VTT 端接**
  - 多颗 DDR4 采用 Fly-by 拓扑时，末端须经 `39Ω`（或 `40Ω`）端接到 `VTT`（`0.6V`），且 `VTT` 电源必须具备 **Sink & Source 双向电流能力**（如 TPS51200），严禁用普通单向 LDO 替代（**🔴 P0**）！
  - 运行脚本校核时序 Skew 占比与 VTT 功耗：
    ```powershell
    python .agents/skills/easyeda-hw-review/scripts/calc_hw.py ddr --rate 2400 --vddq 1.2 --rtt 39 --lines 24 --skew-mm 2.5
    ```
- **🟡 P1：参考平面与去耦覆频**
  - 所有 DQ/DQS/DM 字节组必须以完整 `GND` 为参考平面，严禁跨电源分割；`VDDQ`（1.2V）须通过 `calc_hw.py pdn` 校核目标阻抗 $Z_{\text{target}}$。
