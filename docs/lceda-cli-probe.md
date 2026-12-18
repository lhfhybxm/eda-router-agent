# 嘉立创EDA专业版v4.1.128内置CLI实测探测记录

- **探测时间**：2026-12-18
- **安装路径**：`D:/apps/lceda-pro/lceda-pro.exe`
- **客户端版本**：`JLCEDA Pro 4.1.128.eafc08c8`（`version`文件：`v41.2.1-jlc-sa-win-x64.6`），满足比赛`v4.1.70+`要求

## 1. Windows PowerShell调用注意事项

实测`lceda-pro --help`输出中明确提示：直接在PowerShell使用`& lceda-pro --help`不会捕获Electron子系统的标准输出，必须通过管道（`| Out-String`）、`Start-Process -Wait -RedirectStandardOutput`或Python `subprocess.run(..., capture_output=True)`捕获stdout。

## 2. 已验证的核心子命令与参数

- `lceda-pro doctor`：返回JSON包络`{"ok":true,"value":{"endpoint":"JLCEDAProec6032bd","connected":false,...},"logs":[],"durationMs":2}`。
- `lceda-pro open [--path <value>] [--headless <boolean>]`：打开`.eprj3`等工程并返回`session`编号，支持双向文件同步。
- `lceda-pro session list|close|abort`：列举、关闭或强制终止编辑器会话；CLI打开的窗口可用`session close --session <id> --destroy`清理。
- `lceda-pro mode query|switch`：查询或切换`offline`/`half_offline`模式（`online`不可切换）。
- `lceda-pro invoke --session <value> [--code <value>] [--code-file <value>] [--fn <value>] [--args <value>] [--ext-uuid <value>] [--timeout <value>]`：超长脚本必须通过`--code-file`传入以避免Windows约32KB命令行上限；返回`ok:true`仅代表脚本执行完成，业务断言须在脚本内显式校验并抛出异常。
- `lceda-pro doc api [--class-name <value>] [--method-name <value>] [--search <value>]`：渐进式查询静态API；禁止无参数全量导出。实测`--search SCH_SourcePrimitiveComponent`返回20条匹配，查询`SCH_SourceDocument.waitForPersistReady`确认其为异步落盘屏障接口（自`v4.1.106`起支持）。
- `lceda-pro doc format [--class-name <value>] [--search <value>]`：渐进式查询`.esch2`/`.epcb2`/`.epan2`设计格式规范。
- `lceda-pro format validate --file <path> [--fail-on-problem] [--lenient] [--max-problems <n>]`：在打开或保存前校验`.eprj3`子文件文本语法与交叉引用。
- `lceda-pro --mcp stdio|http [--host <addr>] [--port <port>] [--token <token>]`：内置MCP服务器模式。
