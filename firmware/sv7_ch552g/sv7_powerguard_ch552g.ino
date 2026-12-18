/*
 * SV7智能电源守护板 V2 (CH552G 免烧录器版) 固件
 * 适配环境: Arduino IDE + ch55xduino 开发板包 (选择 CH552, 24MHz, Default USB CDC/ISP)
 * 下载方式: 无需外置烧录器！按住板载 SW2 (BOOT) 键不松手，通过普通 Type-C 数据线插入电脑，
 *           使用沁恒官方免费工具 WCHISPTool 选择编译生成的 .hex 一键下载。
 *
 * 硬件引脚精确映射 (对应 SV7 V2 原理图):
 *   - P1.4 (Pin 2, AIN1) : USB_ADC_DIV    —— 主机 USB 5V 经 R3/R4 (10k+10k) 分压采样 (~2.5V 表示主机已开机)
 *   - P1.5 (Pin 3)       : MCU_OPTO_TRIG  —— 高电平经 R1 (470R) 驱动 PC817C 光耦短接主板 PWRSW
 *   - P1.6 (Pin 4)       : MODE_SEL       —— 接 SW1 (上拉输入，按下拉低至 GND 切换纯自启 / 看门狗模式)
 *   - P1.7 (Pin 5)       : LED_STATUS_DRV —— 高电平经 R2 (1k) 点亮状态指示灯 LED1
 *   - P3.1 (Pin 7)       : UART_TX        —— 调试串口输出 (9600bps)
 *   - P3.0 (Pin 8)       : UART_RX
 *   - P3.6/P3.7 (12/13)  : USB D+/D-      —— 直连 Type-C 用于免烧录器 ISP 下载与串口监视
 */

#include <Serial.h>

// CH552G GPIO 引脚定义 (ch55xduino 数字引脚编号: P1.4=14, P1.5=15, P1.6=16, P1.7=17)
#define PIN_USB_SENSE_ADC   14  // P1.4 / AIN1
#define PIN_OPTO_TRIG       15  // P1.5 -> PC817C
#define PIN_MODE_SW         16  // P1.6 -> SW1 (INPUT_PULLUP)
#define PIN_STATUS_LED      17  // P1.7 -> LED1

// 阈值与时序参数 (可根据具体 SV7 小主机 USB 待机供电策略微调)
#define POWER_ON_DELAY_MS       3000UL   // 上电等待 3 秒，防止市电瞬间闪断导致异常触发
#define PWRSW_PULSE_MS          500UL    // 模拟短按机箱开机键 500ms
#define HOST_BOOT_WAIT_MS       15000UL  // 触发开机后等待主机 USB 5V 稳定的保护窗口
#define WATCHDOG_OFF_CONFIRM_MS 10000UL  // 看门狗模式下连续掉电超过 10 秒才再次触发补开机
#define ADC_HOST_ON_THRESHOLD   90       // 8位ADC (0~255 @5V): ~1.76V 以上判定主机 USB 5V 存在

static bool watchdog_enabled = true;       // 默认开启看门狗模式；短按 SW1 切换纯来电自启模式
static bool boot_triggered_once = false;
static unsigned long last_host_on_ms = 0;
static unsigned long last_trigger_ms = 0;

bool isHostPoweredOn(void) {
  // 连续采样 8 次取均值消除毛刺
  uint16_t sum = 0;
  for (uint8_t i = 0; i < 8; i++) {
    sum += analogRead(PIN_USB_SENSE_ADC);
    delay(5);
  }
  uint8_t avg = (uint8_t)(sum >> 3);
  return avg >= ADC_HOST_ON_THRESHOLD;
}

void triggerPowerButtonPulse(void) {
  digitalWrite(PIN_OPTO_TRIG, HIGH);
  digitalWrite(PIN_STATUS_LED, HIGH);
  delay(PWRSW_PULSE_MS);
  digitalWrite(PIN_OPTO_TRIG, LOW);
  last_trigger_ms = millis();
}

void updateStatusLed(bool host_on) {
  unsigned long now = millis();
  if (host_on) {
    // 主机在线：看门狗模式长亮，纯来电自启模式慢闪 (2s周期)
    if (watchdog_enabled) {
      digitalWrite(PIN_STATUS_LED, HIGH);
    } else {
      digitalWrite(PIN_STATUS_LED, ((now / 1000UL) % 2) == 0 ? HIGH : LOW);
    }
  } else {
    // 主机未上电：快闪提示准备唤醒
    digitalWrite(PIN_STATUS_LED, ((now / 200UL) % 2) == 0 ? HIGH : LOW);
  }
}

void pollModeSwitch(void) {
  if (digitalRead(PIN_MODE_SW) == LOW) {
    delay(30);  // 消抖
    if (digitalRead(PIN_MODE_SW) == LOW) {
      unsigned long t0 = millis();
      while (digitalRead(PIN_MODE_SW) == LOW) {
        delay(10);
      }
      if (millis() - t0 >= 1200UL) {
        // 长按 > 1.2 秒：手动测试触发一次开机脉冲
        triggerPowerButtonPulse();
      } else {
        // 短按：切换「看门狗+自启」/「仅来电自启一次」模式
        watchdog_enabled = !watchdog_enabled;
      }
    }
  }
}

void setup(void) {
  pinMode(PIN_OPTO_TRIG, OUTPUT);
  digitalWrite(PIN_OPTO_TRIG, LOW);

  pinMode(PIN_STATUS_LED, OUTPUT);
  digitalWrite(PIN_STATUS_LED, LOW);

  pinMode(PIN_MODE_SW, INPUT_PULLUP);
  pinMode(PIN_USB_SENSE_ADC, INPUT);

  // 1. 来电防闪断延时 (指示灯双闪指示正在延时等待)
  unsigned long start_ms = millis();
  while (millis() - start_ms < POWER_ON_DELAY_MS) {
    digitalWrite(PIN_STATUS_LED, ((millis() / 150UL) % 2) == 0 ? HIGH : LOW);
    delay(20);
  }

  // 2. 延时结束后检测主机当前 USB 5V：已开机绝不误触关机！
  if (!isHostPoweredOn()) {
    triggerPowerButtonPulse();
  } else {
    last_host_on_ms = millis();
  }
  boot_triggered_once = true;
}

void loop(void) {
  pollModeSwitch();
  bool host_on = isHostPoweredOn();
  unsigned long now = millis();

  if (host_on) {
    last_host_on_ms = now;
  } else if (watchdog_enabled && boot_triggered_once) {
    // 看门狗守护：超过开机保护窗口且主机持续断电超过 10 秒，自动补发开机脉冲
    if ((now - last_trigger_ms > HOST_BOOT_WAIT_MS) &&
        (now - last_host_on_ms > WATCHDOG_OFF_CONFIRM_MS)) {
      triggerPowerButtonPulse();
    }
  }

  updateStatusLed(host_on);
  delay(50);
}
