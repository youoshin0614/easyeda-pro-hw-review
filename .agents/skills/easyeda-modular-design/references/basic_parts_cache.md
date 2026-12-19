# JLCPCB SMT 高频基础库速查表（`getByLcscIds` 零模糊搜库提速包）

> **提速红线**：凡本表已收录的常用基础阻容与标准外围件，Hydrogen 画图子代理**直接收集所需立创 C 编号，在 1 次只读 `--code-file` 中通过 `eda.lib_Device.getByLcscIds([...])` 批量直取器件元数据（`uuid` / `libraryUuid` / `name`），严禁逐颗模糊调用 `eda.lib_Device.search()` 浪费时间**。仅核心 IC、接插件与特殊功率器件才调用 `eda.lib_Device.batchSearchDevices()` 或 `eda.lib_Device.searchByProperties()`。

*(注：`LIB_Device.search()` 为模糊匹配，可能返回社区伪编号；精确选型务必优先 `getByLcscIds()` / `searchByProperties()`。若某 C 编号因库更新未命中，再对该颗单次 fallback 查库；原理图标称参数以实际电路需求为准。)*

## 批量直取参考脚本片段

```javascript
// 在 Phase 2 只读查料脚本中一次性解析所有基础库 C 编号
const lcscIds = ['C21190', 'C25804', 'C14663', 'C15850', 'C6186'];
const devices = await eda.lib_Device.getByLcscIds(lcscIds);
return devices.map((d) => ({
  lcsc: d.otherProperty?.supplierId,
  name: d.name,
  uuid: d.uuid,
  libraryUuid: d.libraryUuid,
  footprint: d.footprint?.name,
}));
```
> 首次调用前可用 `node .agents/skills/easyeda-modular-design/scripts/lceda_cli.mjs doc api --class-name LIB_Device --method-name getByLcscIds` 核对当前客户端版本的返回字段。

## 一、常用 0603 1% 贴片电阻（基础库）

| 阻值 | 封装 | 精度/功率 | 常用 LCSC | 典型用途 |
| :--- | :--- | :--- | :--- | :--- |
| `0Ω` | 0603 | 1/10W | `C21189` | 跳线 / AGND-DGND 桥接预留 |
| `22Ω` | 0603 | 1% | `C23345` | USB/SPI/高速信号串联阻尼 |
| `120Ω` | 0603 | 1% | `C22787` | RS485 / CAN 终端匹配电阻 |
| `1kΩ` | 0603 | 1% | `C21190` | LED 限流 / 常规串联限流 |
| `2.2kΩ` | 0603 | 1% | `C4190` | I2C 高速上拉 / 光耦限流 |
| `4.7kΩ` | 0603 | 1% | `C23162` | I2C 标准上拉 / RS485 偏置 |
| `10kΩ` | 0603 | 1% | `C25804` | NRST/BOOT 上下拉 / 通用偏置 |
| `100kΩ` | 0603 | 1% | `C25803` | 分压上臂 / 软启动 / 泄放 |

## 二、常用 0603/0805 贴片电容（基础库）

| 容值 | 封装 | 耐压/材质 | 常用 LCSC | 典型用途 |
| :--- | :--- | :--- | :--- | :--- |
| `20pF` / `22pF` | 0603 | 50V C0G | `C1653` | 8MHz/25MHz 晶振匹配电容（须经 `calc_hw.py xtal` 复核） |
| `100nF (0.1uF)` | 0603 | 50V X7R | `C14663` | IC 电源去耦 / 复位滤波（每组 VDD 标配） |
| `1uF` | 0603 | 25V X5R | `C15849` | LDO 输入输出 / VDDA 退耦 |
| `10uF` | 0805 | 25V X5R | `C15850` | 3.3V/5V 电源轨储能滤波 |
| `22uF` | 0805 | 16V X5R | `C45783` | Buck 输出主滤波 |

## 三、常用 0402 高密度阻容（基础库）

| 参数 | 封装 | 常用 LCSC |
| :--- | :--- | :--- |
| `10kΩ 1%` | 0402 | `C25744` |
| `4.7kΩ 1%` | 0402 | `C25900` |
| `1kΩ 1%` | 0402 | `C11702` |
| `100nF 16V X7R` | 0402 | `C1525` |
| `1uF 16V X5R` | 0402 | `C52923` |

## 四、常用指示灯、二极管与基础器件（基础库）

| 类型 | 型号/规格 | 封装 | 常用 LCSC | 典型用途 |
| :--- | :--- | :--- | :--- | :--- |
| 红色 LED | 0603 红光 | 0603 | `C2286` | 电源指示灯 |
| 绿色 LED | 0603 绿光 | 0603 | `C72043` | 运行/状态指示灯 |
| 肖特基二极管 | SS34 (40V/3A) | SMA | `C8678` | 24V/12V 防反接 / 续流 |
| 通用开关二极管 | 1N4148WS | SOD-323 | `C2128` | 钳位 / 逻辑隔离 |
| 3.3V LDO | AMS1117-3.3 | SOT-223 | `C6186` | 5V→3.3V 常规稳压（须用 `calc_hw.py ldo` 校温升） |
| 轻触按键 | 4脚贴片轻触开关 | 3x6mm/4.5x4.5mm | `C318884` | 复位按键 / 用户按键 |
