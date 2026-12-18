# 配套活动「全民传播有礼」发帖拿京东E卡指南（2027-01-15截止）

> 官方活动页：`https://oshwhub.com/activities/ai-hardware-tool-ecosystem/share`
> 奖励规则：发布合规实操作品并上传链接，**2027-01-22**审核通过保底得**¥100京东E卡**；点赞达标可叠加**¥50~¥2000京东E卡**（以2027-01-15点赞数为准）。视频须**>=60秒**，正文/标签必须包含**`#嘉立创EDA AI生态热身赛`**。

---

## 一、60~90秒录屏分镜脚本（推荐发B站/小红书/抖音）

1. **0~10秒（开场痛点）**：口播或字幕说明「NAS/小主机停电后不会自动开机？今天直接用自己写的端云协同Agent驱动嘉立创EDA专业版CLI，自动生成一块SV7智能电源守护板」。
1. **10~30秒（真实命令行运行过程）**：录屏展示在仓库目录执行：
   ```powershell
   $env:PYTHONPATH = "src"
   python -m eda_router_agent.cli generate-sv7
   python -m eda_router_agent.cli layout-sv7-pcb
   ```
   终端输出18颗真实立创库器件放置、52条正交导线连线、PCB`16/16`网络100%自动布通、官方DRC`0`违规与`ElectricalMarginAuditor`100分通过日志。
2. **30~55秒（嘉立创EDA专业版实时画面）**：切到嘉立创EDA专业版`4.1.128`界面展示刚生成的`SV7智能电源守护板`原理图([sv7_powerguard_sch.png](../artifacts/sv7_powerguard/sv7_powerguard_sch.png))与PCB 2D渲染图([sv7_powerguard_pcb_2d.png](../artifacts/sv7_powerguard/sv7_powerguard_pcb_2d.png))，放大讲解三大亮点：
   - Type-C供电 + `AMS1117-3.3` + `CH32V003F4P6`延时2~5秒触发；
   - `R3/R4`分压检测主机USB 5V状态，**已开机时不误触发**；
   - `PC817C`光耦把`HOST_PWRSW/HOST_GND`与板载电源彻底隔离，并带`SW1`看门狗模式切换与`J3`调试口。
3. **55~75秒（制造导出与多模型对比）**：展示自动导出的BOM([sv7_powerguard_bom.csv](../artifacts/sv7_powerguard/sv7_powerguard_bom.csv))、Gerber制造包([sv7_powerguard_gerber.zip](../artifacts/sv7_powerguard/sv7_powerguard_gerber.zip))及4家独立大模型厂商100%通过的实测对比报告([multi_vendor_report.md](../artifacts/benchmarks/multi_vendor_report.md))，结尾附上GitHub仓库地址。

---

## 二、各平台可直接复制的标题与文案

### 小红书 / 抖音图文与视频文案

**标题候选**：
- 用AI命令行自动画了块小主机来电自启PCB！带光耦隔离不伤主板
- 嘉立创EDA居然能用AI终端直接画原理图？实测做块SV7电源守护板

**正文**：
```text
最近参加嘉立创EDA AI生态热身赛，把嘉立创EDA专业版4.1.128内置的lceda-pro CLI接入了自己写的端云协同Agent，实测从零自动生成了一块「SV7迷你主机智能电源守护板」：
1.来电延时2~5秒再触发开机，防市电闪断；
2.采样主机USB 5V判断开关机状态，已开机绝不误触关机；
3.PC817C光耦隔离主板PWRSW引脚，不共地更安全；
4.自带CH32V003看门狗与模式切换按键，全套18颗立创基础库器件+自动跑通DRC和电气安全裕量审查，直接一键导入PCB并导出BOM！

开源代码已放到GitHub（lhfhybxm/eda-router-agent），感兴趣的小伙伴欢迎点赞收藏一起交流~
#嘉立创EDA AI生态热身赛 #嘉立创EDA #硬件开发 #PCB设计 #迷你主机
```

---

## 三、提交流程核对清单（务必在2027-01-15前完成）

1. 在2026-12-11至2027-01-15期间公开发布上述视频（>=60秒）或图文，**不要设私密或仅自己可见**；
2. 确认正文或话题标签中包含**`#嘉立创EDA AI生态热身赛`**；
3. 打开`https://oshwhub.com/activities/ai-hardware-tool-ecosystem/share`，点击**「上传发布链接 →」**填入发布链接与账号信息（多平台发布时填点赞最高的1条链接即可）；
4. 若顺便分享活动文案+链接到>=100人的电子技术微信/QQ群（非嘉立创官方群）或无屏蔽朋友圈集满10赞，还可点击「提交分享凭证 →」额外领**¥50彩色丝印PCB券**。
