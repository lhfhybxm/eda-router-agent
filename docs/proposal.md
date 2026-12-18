# 嘉立创EDA AI驱动硬件开发工具生态热身赛——已提交立项信息存档

> 已于2026-12-18在[官网活动页](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)提交「报名立项」，当前状态：**审核中**。

---

## 1. 已提交基础字段

- **项目名称（27字符，满足<=30字符要求）**：`EDA-RouterAgent：端云协同硬件Agent`
- **参赛赛道**：AI Agent赛道
- **开源仓库地址**：`https://github.com/lhfhybxm/eda-router-agent`
- **所属标签**：`#嘉立创EDA AI生态热身赛`
- **计划接入的全球模型厂商**：Google（Antigravity）、OpenAI（Codex）、阿里通义（Qwen）、DeepSeek、Meta（Llama）（本机亦检测有Anthropic Claude CLI，后续按实测可用性纳入多模型评测表）

---

## 2. 已提交项目目标简述（四段式）

### 1. 场景与痛点
面向中小型控制板与嵌入式外设板的原理图设计、电气审查与增量改版环节，解决当前AI辅助硬件开发中的三项具体工程痛点：（1）环境探测、API文档检索、BOM/网表导出等确定性步骤也全部调用高价云端大模型，Token开销高、响应慢且遇到网络波动或限流即中断；（2）通用AI直接画板易出现芯片缺局部去耦电容、电容耐压降额不足、光耦/LED缺少限流电阻或跨隔离域误共地等隐蔽硬件缺陷，仅靠常规语法ERC难以闭环拦截与修复；（3）不同云端/本地大模型与端云调度策略在真实EDA任务上的通过率、时延与成本缺乏同一基准下的可复现横向评测。

### 2. 核心功能
项目名称为`EDA-RouterAgent`，构建端云协同多模型硬件开发闭环Agent与可复现评测框架，核心差异点在于将端云推理调度、工程级电气安全裕量硬规则审查与多模型评测闭环结合：（1）三层端云协同路由器（`EdgeCloudRouter`），按子任务复杂度在确定性本地工具、本地Ollama轻模型与云端强模型间动态分配，支持云端超时/断网自动降级至端侧兜底并全程记录时延、Token与成本；（2）事务级电气安全裕量审查器（`ElectricalMarginAuditor`），针对局部去耦、1.5倍电容耐压降额、光耦/LED安全限流区间、隔离域防共地短路及悬空网络5类硬规则输出结构化修复建议，驱动Agent多轮改图复审；（3）多模型可复现评测套件，支持同一版本代码、同一套测试用例下横向对比Google、OpenAI、阿里通义、DeepSeek、Meta等多厂商模型表现并自动导出Markdown/JSON报告。

### 3. EDA接入方案
深度集成嘉立创EDA专业版v4.1.70+内置`lceda-pro`CLI与半离线本地`.eprj3`工程双向同步机制：（1）通过`EasyEDACLIBridge`实现客户端自动探测与版本门禁，封装`doctor`、`mode query`、`open`、`invoke --code-file`、`session close`及渐进式`doc api`/`doc format`与`format validate`，统一校验JSON返回包络并落盘步级运行证据；（2）在半离线会话中通过Source API（`SCH_SourcePrimitiveComponent`、`SCH_SourcePrimitiveWire`、`SCH_SourcePin.getGeometry`）及落盘/画布一致性等待屏障（`waitForPersistReady`、`waitForAllDocsConsistent`）读写`.eprj3`工程并导出BOM、网表与截图；（3）同时支持原生Python CLI与Agent宿主（Antigravity/Codex/本地Ollama）调用。

### 4. 预期交付与验证
最终交付开源可运行的Python包与CLI工具（https://github.com/lhfhybxm/eda-router-agent，含中文README、目标验收表、单元测试与多模型评测报告，持续保留真实Commit记录）及演示视频（`#嘉立创EDA AI生态热身赛`）。拟用4组真实工程用例验证（目标加权完赛率`>=80%`）：`TC-01`为SV7迷你主机智能电源守护板（来电延时2~5秒自启、USB 5V开机态检测防误触、PC817光耦隔离PWRSW、CH32V003看门狗与双模式拨码）端到端`.eprj3`工程落地；`TC-02`为Type-C锂电555呼吸灯基线电路；`TC-03`为24V转3.3V多路工业接口光耦隔离板；`TC-04`为注入5类电气缺陷并模拟云端断网的异常修复与增量改版用例。
