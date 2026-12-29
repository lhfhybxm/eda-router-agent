# EDA-RouterAgent：面向嘉立创EDA专业版的端云协同硬件开发闭环Agent与评测框架

`#嘉立创EDA AI生态热身赛`

## 一、项目简介与核心痛点

`EDA-RouterAgent`是面向**嘉立创EDA专业版（`lceda-pro`）内置CLI（v4.1.70+）**开发的**端云协同多模型硬件开发闭环Agent与可复现评测框架**，对应「AI Agent赛道」。

当前AI辅助硬件开发面临三类高频工程痛点：
1. **单模型推理成本与时延失衡**：环境探测、`doc api`文档检索、BOM/网表导出等确定性步骤也走云端大模型，Token开销高、响应慢。
2. **缺少电气安全裕量闭环审查**：AI生成的原理图常出现漏接去耦电容、电容耐压不足、光耦/LED无限流电阻、跨隔离域误共地等隐蔽工程缺陷，仅靠语法ERC难以拦截。
3. **缺少可复现的多模型横向基准**：难以在同一版本、同一套硬件工程用例下对比不同大模型与端云调度策略的完赛率、时延、Token消耗与断网降级表现。

`EDA-RouterAgent`通过「**确定性工具 + 本地Ollama轻模型 + 云端强模型**」三层协同调度、事务级`lceda-pro`桥接与5类电气安全裕量硬规则审查，实现从自然语言需求到`.eprj3`工程、校验修复与多模型评测报表的完整闭环。

## 二、系统架构

```mermaid
flowchart TD
    A["用户需求 / 工程任务"] --> B["EdgeCloudRouter端云协同路由器"]
    B -->|"确定性任务"| C["本地CLI与规则工具"]
    B -->|"轻量推理"| D["本地Ollama模型"]
    B -->|"复杂电路规划/排障"| E["云端OpenAI兼容大模型"]
    E -->|"超时/断网自动降级"| D
    D -->|"本地不可用安全兜底"| C
    C --> F["EasyEDACLIBridge (lceda-pro)"]
    F --> G["Source API读写.eprj3工程与等待屏障"]
    G --> H["ElectricalMarginAuditor电气安全裕量审查"]
    H -->|"存在缺陷"| B
    H -->|"全部通过"| I["导出BOM/网表/评测报告与步级证据"]
```

## 三、目标验收表（总权重100%）

| 序号 | 核心目标 | 权重 | 验收命令 / 检查方式 | 预期输出 |
| --- | --- | --- | --- | --- |
| 1 | `lceda-pro`v4.1.70+客户端探测、版本门禁与渐进式`doc`查询 | 20% | `eda-router-agent detect`与`eda-router-agent doc-search SCH_SourcePrimitiveComponent` | 检出`lceda-pro`且版本`>=4.1.70`，返回标准JSON包络(`ok: true`) |
| 2 | 端云协同三层任务路由与云端超时/断网自动降级恢复 | 25% | `eda-router-agent route-demo --simulate-cloud-failure`与单元测试 | 触发`fallback_triggered=true`，自动降级并记录时延/Token/成本指标 |
| 3 | 5类电气安全裕量审查（去耦/耐压降额/光耦限流/隔离域/悬空网络）与缺陷修复复审 | 30% | `eda-router-agent audit benchmarks/cases/tc01_sv7_powerguard.json`及`tc04` | 正常工程`passed=true`；注入缺陷100%检出，修复后复审通过 |
| 4 | 4用例多策略可复现评测套件与SV7电源守护板端到端用例 | 25% | `eda-router-agent bench --mode dry-run` | 加权完赛率`>=80%`，生成`runs/benchmark/report.md`与`report.json` |

## 四、可运行测试用例清单

1. **TC-01：`SV7`小主机智能电源守护板（权重35%）**
   - 文件：[tc01_sv7_powerguard.json](benchmarks/cases/tc01_sv7_powerguard.json)
   - 目标：实现来电延时2~5秒自动开机、USB 5V主机状态采样防误触、PC817光耦隔离`HOST_PWRSW`触发、硬件看门狗与双模式切换逻辑拓扑校验（实机V2生产版已升级为`CH552G`内置USB ISP免外置烧录器可打板方案，并配套水密3D外壳STL与固件）。
2. **TC-02：Type-C锂电555呼吸灯控制板（权重20%）**
   - 文件：[tc02_555_breathing_led.json](benchmarks/cases/tc02_555_breathing_led.json)
   - 目标：对标官方热身练习电路，验证TP4056+NE555基础器件供电去耦与LED限流审查闭环。
3. **TC-03：多路工业接口光耦隔离与ESD保护板（权重20%）**
   - 文件：[tc03_opto_interface.json](benchmarks/cases/tc03_opto_interface.json)
   - 目标：验证24V工业电源域至3.3V隔离MCU域的边界检查与高压电容1.5倍降额规则。
4. **TC-04：故障注入工程审查修复与云端断网降级测试（权重25%）**
   - 文件：[tc04_fault_injection_eco.json](benchmarks/cases/tc04_fault_injection_eco.json)
   - 目标：同时注入缺去耦、6.3V电容接5V轨耐压不足、光耦直连无限流电阻、跨隔离域共地与悬空网络5类错误，并模拟云端API故障触发端侧降级，验证异常捕获、修复与复审闭环。

## 五、安装与快速开始

### 1. 前置环境

- **Windows 10/11**：安装**嘉立创EDA专业版v4.1.70+**（已实测`v4.1.128`），建议开启半离线模式运行编辑器。
- **Python 3.10+**：仅依赖Python标准库，无需额外第三方包即可运行核心框架与测试。
- **本地模型（可选）**：安装[Ollama](https://ollama.com/)并拉取轻量模型（如`qwen2.5vl:3b`）；云端模型通过环境变量`OPENAI_BASE_URL`与`OPENAI_API_KEY`配置，切勿硬编码密钥。

### 2. 安装与运行

```bash
git clone https://github.com/lhfhybxm/eda-router-agent.git
cd eda-router-agent
pip install -e .
```

如暂不安装可直接使用`PYTHONPATH=src`运行：

```powershell
$env:PYTHONPATH = "src"
python -m eda_router_agent.cli detect
python -m eda_router_agent.cli doctor
python -m eda_router_agent.cli doc-search SCH_SourcePrimitiveComponent
python -m eda_router_agent.cli audit benchmarks/cases/tc01_sv7_powerguard.json
python -m eda_router_agent.cli route-demo --simulate-cloud-failure
python -m eda_router_agent.cli bench --mode dry-run
# 需先打开嘉立创EDA专业版4.1.70+并处于半离线模式
python -m eda_router_agent.cli generate-sv7
python -m eda_router_agent.cli layout-sv7-pcb
# 在同一套4用例上横向实测多厂商模型
python -m eda_router_agent.cli bench-vendors --out-dir artifacts/benchmarks
# 生成配套水密3D外壳STL（单件滑入壳+双壳螺丝版）与多视角预览图
python -m eda_router_agent.cli build-sv7-enclosure --out-dir artifacts/sv7_powerguard/enclosure
```

实机生成产物已归档至[artifacts/sv7_powerguard](artifacts/sv7_powerguard)（含原理图[sv7_powerguard_sch.png](artifacts/sv7_powerguard/sv7_powerguard_sch.png)、PCB 2D渲染图[sv7_powerguard_pcb_2d.png](artifacts/sv7_powerguard/sv7_powerguard_pcb_2d.png)、布线画布[sv7_powerguard_pcb.png](artifacts/sv7_powerguard/sv7_powerguard_pcb.png)、手机脱机焊接位置对应图[sv7_v2_soldering_map_phone.png](artifacts/sv7_powerguard/sv7_v2_soldering_map_phone.png)、Gerber制造包[sv7_powerguard_gerber.zip](artifacts/sv7_powerguard/sv7_powerguard_gerber.zip)、坐标文件[sv7_powerguard_cpl.csv](artifacts/sv7_powerguard/sv7_powerguard_cpl.csv)、[sv7_powerguard_bom.csv](artifacts/sv7_powerguard/sv7_powerguard_bom.csv)、[sv7_powerguard.net](artifacts/sv7_powerguard/sv7_powerguard.net)、PCB 0-DRC报告[pcb_drc_report.json](artifacts/sv7_powerguard/pcb_drc_report.json)与电气裕量报告[margin_audit_report.json](artifacts/sv7_powerguard/margin_audit_report.json)），配套3D外壳与免烧录器固件见[sv7_case_preview.png](artifacts/sv7_powerguard/enclosure/sv7_case_preview.png)、[sv7_case_unibody.stl](artifacts/sv7_powerguard/enclosure/sv7_case_unibody.stl)、预编译可直刷固件[sv7_powerguard_ch552g.ino.hex](firmware/sv7_ch552g/build/sv7_powerguard_ch552g.ino.hex)及[firmware/sv7_ch552g/README.md](firmware/sv7_ch552g/README.md)，活动发帖指南见[share-guide-jd-ecard.md](docs/share-guide-jd-ecard.md)。

### 3. 运行单元测试

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## 六、多模型厂商同版本实测对比表

同一版本代码、同一套4组测试用例(`TC-01`~`TC-04`)实机运行结果（完整明细见[multi_vendor_report.md](artifacts/benchmarks/multi_vendor_report.md)与[multi_vendor_report.json](artifacts/benchmarks/multi_vendor_report.json)）：

| 模型厂商 | 配置名称 | 模型标识 | 加权完赛率 | 通过用例 | 总耗时(ms) | 总Token | 降级触发 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 阿里通义 | `Alibaba-Qwen (qwen2.5:1.5b)` | `qwen2.5:1.5b` | 100.0% | 4/4 | 6938.13 | 993 | 1 |
| DeepSeek | `DeepSeek (deepseek-r1:1.5b)` | `deepseek-r1:1.5b` | 100.0% | 4/4 | 7125.97 | 811 | 1 |
| Meta | `Meta-Llama (llama3.2:3b)` | `llama3.2:3b` | 100.0% | 4/4 | 10855.20 | 953 | 1 |
| Google | `Google-Gemma (gemma2:2b)` | `gemma2:2b` | 100.0% | 4/4 | 12141.94 | 855 | 1 |
| OpenAI | `OpenAI-Codex-CLI` | `codex-cli` | 100.0% | 4/4 | 216079.43 | 676 | 1 |

> 注：以上**5家全球独立模型厂商**的`TC-04`降级触发(`1`次)均为测试注入的模拟云端故障降级演练；其余3个正常用例(`TC-01`~`TC-03`)均由对应厂商模型实机直接完成(`0`次意外降级)。端侧轻量模型(`1.5B~3B`)耗时仅`6.9~12.1s`，显著低于云端CLI代理进程(`216.1s`)，实证了端云协同分层调度的必要性。仓库亦内建`claude_cli`与`openai_compat`适配器并通过单元测试验证。

## 七、实物打样、手工焊接与免烧录器实测验证

基于本工具生成的V2生产版Gerber与BOM已完成「**嘉立创免费打板→手工焊接→USB-C免烧录器直刷固件→通电运行点亮**」全链路实物闭环验证（图中板边客编丝印与线缆标签已做脱敏处理）：

- **打板与焊接**：2层`1.6mm`绿油板`55.0×36.0mm`实板到货，对照[手机脱机焊接位置对应图](artifacts/sv7_powerguard/sv7_v2_soldering_map_phone.png)手工焊齐全部18颗器件（含`CH552G` SOP-16、`TYPE-C-31-M-12` 16P、`PC817C` SOP-4及`0603`阻容与直插替代测试红灯`LED1`）。
- **免烧录器直刷实测**：使用普通C-to-C数据线直连电脑，免外置烧录器直接枚举出`USB\VID_4348&PID_55E0`（`CH552`内置USB Bootloader）；通过`WCHISPStudio V4.00`刷入预编译固件[sv7_powerguard_ch552g.ino.hex](firmware/sv7_ch552g/build/sv7_powerguard_ch552g.ino.hex)（`3,697B` Flash/`100B` RAM），擦除、编程与校验全流程耗时`1.455s`，`共计: 1 / 成功: 1 / 失败: 0`。
- **上电运行验证**：复位启动后`LED1`正常执行上电`3s`防闪断快闪延时与运行状态指示闪烁，零发热、零短路、一次点亮。

| SV7 V2实物焊接成品通电微距（方向对齐2D PCB图） | `WCHISPStudio V4.00`免烧录器直刷成功同框 |
| --- | --- |
| ![SV7 V2实物焊接成品通电图](artifacts/sv7_powerguard/sv7_v2_hardware_soldered.jpg) | ![SV7 V2 USB-C免烧录器刷机成功实测图](artifacts/sv7_powerguard/sv7_v2_hardware_isp_flash.jpg) |

## 八、开发路线图与交付闭环

- **阶段1（已完成）**：升级`lceda-pro 4.1.128`并完成CLI探测、搭建端云协同路由器、`ElectricalMarginAuditor`电气安全审查器及4用例评测基准。
- **阶段2（已完成）**：接入`lceda-pro`半离线编辑会话，利用Source API完成`TC-01`SV7智能电源守护板原理图、BOM、网表自动生成并通过官方DRC与电气安全裕量审查。
- **阶段3（已完成）**：完成`SV7`PCB板框(`2000×1400 mil`)、分区布局、自动布线(`16/16` 100%布通、`0`条DRC违规)、2D渲染与Gerber/CPL导出；完成阿里通义、DeepSeek、Meta、Google四家独立模型厂商在同一版本同一套4用例上的实机对比评测并发布完整报告。
- **阶段4（已完成）**：升级`SV7`为免外置烧录器可打板V2生产版（换用`CH552G`内置USB ISP+`SW2`引导键、修正Type-C朝左靠边、更换未停产`KT-0603R`、修正轻触开关跨接`1/3`脚、加4颗M2定位孔与初级侧顶底层GND实心覆铜并维持`19/19` 100%布通与`0`条PCB DRC），配套水密单件/双半3D外壳`.stl`与`CH552G`免烧录器固件；并补跑**OpenAI Codex CLI**第5家全球独立厂商同版本4用例实测（`100.0%`通过，合并输出5厂商对比报告）。
- **阶段5（已完成）**：完成嘉立创免费打板到货、手工焊接、`CH552G`固件编译（`arduino-cli`+`CH55xDuino`）、USB-C免烧录器直刷（`WCHISPStudio V4.00`，`1.455s`零错误）与实机通电点亮闪烁验证，并归档脱敏实拍证据与预编译`.hex`固件至公开仓库。
