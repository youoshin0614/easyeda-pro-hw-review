# EasyEDA Pro Hardware Reviewer (`easyeda-pro-hw-review`)

一套面向 **嘉立创 EDA 专业版（EasyEDA Pro）** 的确定性硬件自动化审查、模块化原理图 CLI 协同画图与企业级硬件详细设计报告生成 Skill 套件（兼容 **OpenAI Codex** 与 **Antigravity**），主力适配 **2~4 层工控/采集板（L2）**，同时支持 **原型验证板（L1）** 与 **6 层高速数字/混合信号板（L3）**。

## 核心设计红线

1. **严禁接管电脑（No GUI Automation）**：绝不调用任何键鼠控制或桌面截屏工具操作嘉立创 EDA 界面。
2. **零幻觉读图（Zero-Hallucination Parsing）**：严禁通过看 PDF 猜连线。直接解析 `.epro2` 工程压缩包（兼容 EasyEDA Pro 3.x `.epru` 流与 `.esch`/`.epcb`）或 `.enet` + `bom.csv`，自动跨页合并网络生成统一 `circuit_context.json`，并自动比对原理图标称值与立创商城（LCSC）物料绑定一致性。
3. **确定性验算（Zero Mental Math）**：所有电气、热与高速参数均通过 Python 脚本 `calc_hw.py` 与 `sim_hw.py` 定量计算，禁止大模型口算。
4. **分级裁剪、拒绝过度保守**：强制按板型（`L1 / L2 / L3`）与严重度（`🔴 P0 必死 / 🟡 P1 工程隐患 / ⚪ P2 默认折叠`）输出，每条结论必须绑定 `[网络名] + [位号.引脚] + [计算值或 Datasheet 依据]`。

---

## 目录结构

```text
.
├── AGENTS.md                             # Codex / 多 Agent 全局红线与命令入口
├── .agents/skills/                       # 标准 Agent Skills 目录（兼容 Codex / Antigravity / Claude Code）
│   ├── easyeda-hw-review/
│   │   ├── SKILL.md                      # 硬件自动化审查 SOP、红线与 P0/P1/P2 输出模板
│   │   ├── agents/openai.yaml            # Codex UI 技能元数据
│   │   ├── references/
│   │   │   └── special_circuits.md       # 隔离电源/光耦、RS485/CAN、以太网 PHY、DDR3/4 专项细则
│   │   └── scripts/
│   │       ├── run_pipeline.py           # 【开箱即用一键流水线】解析 + 自动预审 + 高清原图 + 2D热力图/PDN/SI仿真
│   │       ├── parse_easyeda.py          # 嘉立创 .epro2 / .enet / bom.csv 解析器（零第三方依赖）
│   │       └── calc_hw.py                # 12 合 1 硬件定量验算脚本（零第三方依赖）
│   ├── easyeda-modular-design/
│   │   ├── SKILL.md                      # 嘉立创 EDA 专业版 V4.1+ 官方 CLI 模块化协同画图总控 SOP
│   │   ├── scripts/
│   │   │   └── lceda_cli.mjs             # Windows PowerShell 零丢输出官方 CLI 封装脚本
│   │   └── references/
│   │       ├── basic_parts_cache.md      # JLCPCB 高频基础库 C 编号速查表
│   │       ├── schematic_layout_rules.md # 原理图分区、避让明细表、物理直连与防遮挡标签硬规则
│   │       ├── subagent_prompts.md       # 子代理任务书、Source API 批处理脚本骨架与精炼回执
│   │       └── offline_batch_mode.md     # 离线批量源码生成与官方 format validate 双重校验
│   └── hw-design-report/
│       ├── SKILL.md                      # 企业级正式黑白排版硬件详细设计报告规范
│       ├── agents/openai.yaml            # Codex UI 技能元数据
│       └── scripts/
│           ├── render_epro2_views.py     # 无损提取 .epro2 内置高清原理图与 PCB 视图（保留原色/黑白可选）
│           ├── sim_hw.py                 # 2D 板级热扩散热力图 + PDN 频段/反谐振峰 + SI 合规模板解析仿真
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

### 2. 一键运行开箱即用流水线（推荐，5 秒全自动出图与预审）

```bash
# 一条命令自动完成：.epro2 解析 + BOM错配/悬空引脚预审 + 原生高清彩色原理图/PCB提取 + 2D热力图/PDN/SI仿真
python .agents/skills/easyeda-hw-review/scripts/run_pipeline.py \
  --epro2 path/to/project.epro2 --out-dir review_output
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
python .agents/skills/easyeda-hw-review/scripts/calc_hw.py ldo --vin 12V --vout 3.3V --iout 250m --rja 60 --ta 55 --vdrop 1.1
python .agents/skills/easyeda-hw-review/scripts/calc_hw.py buck --vin 24V --vout 5V --iout 2 --fsw 500k --ind 10uH --isat 4.2
python .agents/skills/easyeda-hw-review/scripts/calc_hw.py opto --vin 24V --vf 1.2 --rled 4.7k --ctr-min 50 --vcc-out 3.3V --rpull 10k
```

### 4. 生成企业级硬件详细设计报告（PDF）

```bash
# 1. 无损提取 .epro2 内置高清彩色原理图与 PCB 图（加 --monochrome 可输出灰度版）
python .agents/skills/hw-design-report/scripts/render_epro2_views.py \
  --epro2 path/to/project.epro2 --out-dir report_assets

# 2. 运行 2D 热力图 + PDN（含合规区/反谐振峰标注）+ SI（含规范模板）解析仿真（加 --monochrome 可输出纯黑白版）
python .agents/skills/hw-design-report/scripts/sim_hw.py \
  --context circuit_context.json --out-dir report_assets

# 3. 导出正式黑白排版 A4 PDF（自动生成第 1 页可点击目录页 + PDF 侧边栏多级书签）
python .agents/skills/hw-design-report/scripts/export_pdf.py \
  -i project_report.md -o project_report.pdf
```

---

## 一键安装 Skill 的 Prompt（直接复制发给 AI Agent）

如果你正在使用 **OpenAI Codex（CLI / App）**、**Antigravity** 或其他支持 `.agents/skills/` 的 AI Agent，直接把下面对应的提示词复制发送给你的 Agent，它会自动完成拉取、安装与环境校验：

### 安装到当前工作区（推荐）
```text
请帮我安装来自 GitHub 仓库 https://github.com/youoshin0614/easyeda-pro-hw-review 的 EasyEDA Pro 硬件审查与详细设计报告 Skill 套件到当前工作区：
1. 克隆或下载该仓库，将 `AGENTS.md` 与 `.agents/skills/`（包含 `easyeda-hw-review`、`easyeda-modular-design` 和 `hw-design-report` 三个技能）复制到当前工作区根目录；
2. 如需生成 PDN/SI/热仿真图与 PDF 报告，请使用当前环境的 Python 安装 `requirements.txt` 中的可选依赖（numpy、matplotlib、Pillow、pymupdf）；
3. 运行 `python .agents/skills/easyeda-hw-review/scripts/calc_hw.py --help` 验证安装成功，并告诉我可以直接开始审查 `.epro2` 工程。
```

### 安装为全局 Skill（Codex / Antigravity 跨项目通用）
```text
请从 https://github.com/youoshin0614/easyeda-pro-hw-review 下载最新代码，将 `.agents/skills/easyeda-hw-review`、`.agents/skills/easyeda-modular-design` 与 `.agents/skills/hw-design-report` 安装到本机全局技能目录 `~/.agents/skills/`（若使用 Codex 且配置了 `$CODEX_HOME`，可同步放到 `$CODEX_HOME/skills/`），安装完成后运行 `calc_hw.py --help` 验证可用。
```

---

## 完整使用教程

### 第 1 步：从嘉立创 EDA 专业版导出工程文件

> 本套件**严禁 GUI 接管电脑**且**严禁看 PDF 猜连线**，请用以下任一方式导出结构化工程文件并放入工作区（或直接拖拽给 Agent）：

- **方式 A（强烈推荐，一步到位）**：在嘉立创 EDA 专业版菜单栏点击 **`文件 -> 另存为工程文件 (.epro2)`**。
  - `.epro2` 内自带全部原理图页、PCB 连通网表（`PAD_NET`）、立创商城物料编号（LCSC）、线宽统计以及官方高清原图，支持零幻觉审查、BOM 错配检查与原图提取。
- **方式 B（仅网表 + BOM）**：依次点击 **`导出 -> 网表 (.enet)`** 与 **`导出 -> BOM (.csv)`**（自动兼容 UTF-8 / GBK 与中英文表头）。

### 第 2 步：在对话框中触发硬件审查（`$easyeda-hw-review`）

把 `.epro2` 路径发给 Codex / Antigravity，直接按场景发以下 Prompt 即可：

- **场景 1：2~4 层工控/采集板全面审查（默认 L2）**
  ```text
  请使用 $easyeda-hw-review 审查这个工程：./my_board.epro2
  按 L2（2~4层工控板，环温 55°C）标准执行：
  1. 先用 parse_easyeda.py 解析网表并检查原理图标称值与立创物料（LCSC）是否错配；
  2. 所有电源反馈、LDO/MOSFET 结温、电感纹波、I2C 上拉与走线载流全部走 calc_hw.py 验算；
  3. 按 P0 必死 / P1 工程隐患 / P2 折叠输出审查报告与整改清单。
  ```
- **场景 2：6 层高速数字板审查（L3）**
  ```text
  请使用 $easyeda-hw-review 按 L3（6层高速板）标准审查 ./highspeed_board.epro2，重点核查核心轨 PDN 目标阻抗、DDR4 端接与时序 Skew、以太网 PHY 时钟与差分阻抗。
  ```
- **场景 3：单项电路快速定量验算**
  ```text
  帮我用 calc_hw.py 算一下：24V 输入通过 4.7kΩ 驱动 PC817 光耦（CTR_min=50%），输出侧 3.3V 配 10kΩ 上拉，在工业老化降额下饱和裕量够不够？
  ```

### 第 3 步：一键生成正式黑白版硬件详细设计报告（PDF）

审查完成后，直接发以下 Prompt 即可输出可直接交付评审/归档的 A4 PDF：

```text
请使用 $hw-design-report 基于刚刚生成的 circuit_context.json，为这个项目生成正式黑白排版风格的硬件详细设计报告并导出 PDF：
1. 调用 render_epro2_views.py 提取 .epro2 内置高清彩色原理图与 PCB 图嵌入报告；
2. 调用 sim_hw.py 生成 PDN 频域阻抗、信号完整性（SI）与热网络解析仿真曲线并填入定量表格；
3. 调用 export_pdf.py 导出带“第 1 页可点击目录页 + PDF 侧边栏多级书签”的 A4 PDF 版本。
```

### 第 4 步：常见问题（FAQ）

1. **为什么不能只发 PDF 原理图？**
   - 看 PDF 截图容易把跨页网络、相近引脚号看错产生幻觉；解析 `.epro2` 或 `.enet` 能 100% 还原精确连通关系与 LCSC 物料绑定。
2. **报告里的 PDN / SI / 热仿真图是实测数据吗？**
   - 不是。`sim_hw.py` 输出的是基于真实网表电容/器件参数的**解析与等效电路仿真（Analytical Simulation）**，用于投板前定位反谐振峰、上升沿超标与热瓶颈；所有样机实测项在报告中统一标记为 `[TBD]`。
3. **如何将原理图/PCB 切换为纯黑白打印图？**
   - 运行 `render_epro2_views.py` 时加上 `--monochrome` 参数即可；不加参数默认保留嘉立创原生彩色高清图。

## License

MIT License
