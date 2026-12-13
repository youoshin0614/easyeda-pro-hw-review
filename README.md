# Hardware AI — EasyEDA Pro 硬件自动化审查与详细设计报告 Skill 套件

一套面向 **嘉立创 EDA 专业版（EasyEDA Pro）** 的确定性硬件自动化审查与企业级硬件详细设计报告生成 Skill 套件，主力适配 **2~4 层工控/采集板（L2）**，同时支持 **原型验证板（L1）** 与 **6 层高速数字/混合信号板（L3）**。

## 核心设计红线

1. **严禁接管电脑（No GUI Automation）**：绝不调用任何键鼠控制或桌面截屏工具操作嘉立创 EDA 界面。
2. **零幻觉读图（Zero-Hallucination Parsing）**：严禁通过看 PDF 猜连线。直接解析 `.epro2` 工程压缩包（兼容 EasyEDA Pro 3.x `.epru` 流与 `.esch`/`.epcb`）或 `.enet` + `bom.csv`，自动跨页合并网络生成统一 `circuit_context.json`，并自动比对原理图标称值与立创商城（LCSC）物料绑定一致性。
3. **确定性验算（Zero Mental Math）**：所有电气、热与高速参数均通过 Python 脚本 `calc_hw.py` 与 `sim_hw.py` 定量计算，禁止大模型口算。
4. **分级裁剪、拒绝过度保守**：强制按板型（`L1 / L2 / L3`）与严重度（`🔴 P0 必死 / 🟡 P1 工程隐患 / ⚪ P2 默认折叠`）输出，每条结论必须绑定 `[网络名] + [位号.引脚] + [计算值或 Datasheet 依据]`。

---

## 目录结构

```text
.
├── .agent/skills/
│   ├── easyeda-hw-review/
│   │   ├── SKILL.md                      # 硬件自动化审查 SOP、红线与 P0/P1/P2 输出模板
│   │   ├── references/
│   │   │   └── special_circuits.md       # 隔离电源/光耦、RS485/CAN、以太网 PHY、DDR3/4 专项细则
│   │   └── scripts/
│   │       ├── parse_easyeda.py          # 嘉立创 .epro2 / .enet / bom.csv 解析器（零第三方依赖）
│   │       └── calc_hw.py                # 12 合 1 硬件定量验算脚本（零第三方依赖）
│   └── hw-design-report/
│       ├── SKILL.md                      # 企业级正式黑白排版硬件详细设计报告规范
│       └── scripts/
│           ├── render_epro2_views.py     # 无损提取 .epro2 内置高清原理图与 PCB 视图（保留原色/黑白可选）
│           ├── sim_hw.py                 # PDN 频域阻抗 / SI / 热网络解析仿真与 300-DPI 绘图
│           └── export_pdf.py             # A4 打印版 PDF 导出（含第 1 页可点击目录页 + 侧边栏多级书签）
├── requirements.txt                      # 可选绘图/PDF 依赖说明
├── .gitignore
├── LICENSE
└── README.md
```

---

## 快速开始

### 1. 环境准备

- **基础解析与验算（零外部依赖）**：仅需 Python `3.8+`。
- **仿真绘图、高清图提取与 PDF 导出（可选）**：
  ```bash
  pip install -r requirements.txt
  ```
  PDF 导出使用本机已安装的 Microsoft Edge 或 Google Chrome 无头打印，无需额外安装 LaTeX 或 wkhtmltopdf。

### 2. 解析嘉立创工程

```bash
# 直接解析 .epro2 工程压缩包（推荐）
python .agent/skills/easyeda-hw-review/scripts/parse_easyeda.py \
  --epro2 path/to/project.epro2 -o circuit_context.json --summary

# 或解析导出的 .enet 网表 + bom.csv
python .agent/skills/easyeda-hw-review/scripts/parse_easyeda.py \
  --enet path/to/board.enet --bom path/to/bom.csv -o circuit_context.json --summary
```

### 3. 硬件电路定量验算（`calc_hw.py`）

内置 12 个工程验算子命令，均支持工程单位（如 `10k`、`100nF`、`24V`、`25mOhm`、`500kHz`）：

| 子命令 | 功能说明 |
| :--- | :--- |
| `divider` | 电阻分压与 DCDC/LDO 反馈最坏公差、戴维南阻抗及过压校验 |
| `ldo` | LDO 功耗、压差裕量与结温 $T_J$ 评估（L2 默认 $T_A = 55^\circ\text{C}$） |
| `mosfet` | MOSFET 热态导通/开关损耗、$V_{GS}$ 驱动检查与结温估算 |
| `buck` | Buck 电感纹波、CCM/DCM 判定与饱和电流裕量校验 |
| `rc` | RC 截止频率、时间常数与 12-bit/16-bit ADC 建立时间 |
| `trace` | IPC-2152 / IPC-2221 走线载流、最小线宽、电阻与 IR 压降 |
| `pdn` | 核心电源轨 PDN 目标阻抗 $Z_{\text{target}}$ 与单电容自谐振频率（SRF） |
| `i2c` | I2C 上拉阻值合法窗口 $[R_{\min}, R_{\max}]$ 核验 |
| `opto` | 光耦 CTR 低温/老化降额、饱和过驱动系数与限流电阻功耗 |
| `rs485` | RS485 总线失效保护空闲电压（200mV 门限）与 32 UL 节点校验 |
| `xtal` | 晶振负载电容匹配 $C_{L,\text{actual}}$ 与推荐电容值 |
| `ddr` | DDR3/DDR4 时序 Skew（% UI）与 Fly-by VTT 端接功耗 |

示例：
```bash
python .agent/skills/easyeda-hw-review/scripts/calc_hw.py ldo --vin 12V --vout 3.3V --iout 250m --rja 60 --ta 55 --vdrop 1.1
python .agent/skills/easyeda-hw-review/scripts/calc_hw.py buck --vin 24V --vout 5V --iout 2 --fsw 500k --ind 10uH --isat 4.2
python .agent/skills/easyeda-hw-review/scripts/calc_hw.py opto --vin 24V --vf 1.2 --rled 4.7k --ctr-min 50 --vcc-out 3.3V --rpull 10k
```

### 4. 生成企业级硬件详细设计报告（PDF）

```bash
# 1. 无损提取 .epro2 内置高清彩色原理图与 PCB 图（加 --monochrome 可输出灰度版）
python .agent/skills/hw-design-report/scripts/render_epro2_views.py \
  --epro2 path/to/project.epro2 --out-dir report_assets

# 2. 运行 PDN / SI / 热网络解析仿真并生成 300-DPI 黑白工程曲线
python .agent/skills/hw-design-report/scripts/sim_hw.py \
  --context circuit_context.json --out-dir report_assets

# 3. 导出正式黑白排版 A4 PDF（自动生成第 1 页可点击目录页 + PDF 侧边栏多级书签）
python .agent/skills/hw-design-report/scripts/export_pdf.py \
  -i project_report.md -o project_report.pdf
```

---

## 在 Antigravity / AI Agent 中使用

将本仓库作为工作区打开，或将其中的 `.agent/skills/` 目录复制到你的硬件工程根目录，AI Agent 将自动发现并加载 `easyeda-hw-review` 与 `hw-design-report` 两套技能。

## License

MIT License
