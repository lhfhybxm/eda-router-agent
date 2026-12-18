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
   - 目标：实现来电延时2~5秒自动开机、USB 5V主机状态采样防误触、PC817光耦隔离`HOST_PWRSW`触发、CH32V003硬件看门狗与双模式拨码逻辑拓扑校验。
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
```

实机生成产物已归档至[artifacts/sv7_powerguard](artifacts/sv7_powerguard)（含[sv7_powerguard_sch.png](artifacts/sv7_powerguard/sv7_powerguard_sch.png)、[sv7_powerguard_bom.csv](artifacts/sv7_powerguard/sv7_powerguard_bom.csv)、[sv7_powerguard.net](artifacts/sv7_powerguard/sv7_powerguard.net)、[drc_report.json](artifacts/sv7_powerguard/drc_report.json)与[margin_audit_report.json](artifacts/sv7_powerguard/margin_audit_report.json)），配套活动发帖指南见[share-guide-jd-ecard.md](docs/share-guide-jd-ecard.md)。

### 3. 运行单元测试

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

## 六、多模型复现记录表（持续更新）

| 策略/模型配置 | 本地模型 | 云端模型 | 加权完赛率 | 总耗时(ms) | 总Token | 降级次数 | 实测备注 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `hybrid-edge-cloud` | `qwen2.5vl:3b` | 待实测填入 | 100.0%（`dry-run`） | 见`runs/benchmark/report.md` | 0 | 见报告 | 后续补充Ollama与多云端模型实跑日志 |
| `edge-local-only` | `qwen2.5vl:3b` | 无 | 100.0%（`dry-run`） | 见`runs/benchmark/report.md` | 0 | 见报告 | 离线纯端侧兜底基线 |

## 七、后续开发路线图

- **阶段1（已完成）**：升级`lceda-pro 4.1.128`并完成CLI探测、搭建端云协同路由器、`ElectricalMarginAuditor`电气安全审查器及4用例评测基准。
- **阶段2（已完成）**：接入`lceda-pro`半离线编辑会话，利用Source API（`SCH_SourcePrimitiveComponent`、`SCH_SourcePin`等）与等待屏障自动生成`TC-01`SV7智能电源守护板`.eprj3`工程、原理图、BOM、网表并同步导入PCB。
- **阶段3**：跑通Ollama（`qwen2.5vl:3b`/`7b`等）与多家云端大模型在同一版本与同一套测试用例上的实机对比实验，录制演示视频并发布全流程复现日志。
