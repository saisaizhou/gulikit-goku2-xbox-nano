# 悟空 2 V3.8 · Xbox Nano 输入兼容实验 N1

**验证结论**　当模拟的 NS36 已完成蓝牙连接、发现并订阅手柄报告，且 USB 输出已进入初代 Switch Pro 模式时，原版会丢弃实测通道 0x0025 上的输入。N1 在同等条件下输出了预期的 Switch Pro 输入报告。结果止于 USB 实际发送之前，不能证明实机一定可用。

## 依据与改动

[SDL 的 Nano 支持补丁](https://github.com/libsdl-org/SDL/commit/74815f4fd7cbde9b64153c4de76ba2b6b3446909)和 [xpadneo 的 Nano 描述符](https://github.com/atar-axis/xpadneo/blob/853c3b8020b2c9e59115538022a5151803d2dfcc/docs/descriptors/xbox_nano.md)用于核对按键位置。含报告 ID 的 HID 数据共 16 字节，BLE 通知的实际按键负载是 15 字节。两种表示只差开头的报告 ID。N1 沿用接收器原有的按键表和 Switch 编码逻辑。

使用用户提供的 NS36_V3.8.bin 进行只读分析，在副本上替换了两处等长 Thumb-2 指令。文件共 135168 字节，实际变化 70 字节。未改动文件头、长度、启动代码、设备名称、VID/PID、配对策略、输出表或第二颗处理器的镜像。固件没有更改对外显示的版本号，区分文件请用 SHA-256。

| 文件偏移（含两端） | 指令区大小 | 实际变化 | 作用 |
|---|---:|---:|---|
| 0x14860–0x1489D | 62 | 58 | 保留按已发现的特征表查找的要求和旧通道 0x1E、0x30、0x36。在同一输入路径上增加 0x25，仅接受报告 ID 1、类型 Input 1、长度 15 字节。忽略长度不足 15 字节的通知。 |
| 0x1863A–0x18645 | 12 | 12 | 15 字节输入不再读取第 16 字节。较长的原有输入继续从该字节的最低位取得 Share。 |

V3.8 的 BLE 名称匹配逻辑会把 “Xbox Wireless Controller” 归到类型 9，并在内部使用 045E:0B13。公开的 Nano 蓝牙 ID 为 045E:0B4F，但这个兼容分支没有必要全局替换设备 ID。N1 按报告特征匹配，其他满足完全相同条件的设备也会走这条路径。N1 中的第二处改动依赖 V3.8 自带方向键函数保持寄存器 r2 不变，不能把补丁位置套用到其他版本。

## 离线测试

使用 Unicorn 2.1.4 执行 ARM Thumb 代码，原版与修改版使用相同的模拟输入。测试从启动内存初始化、名称分类，到报告引用存储、通知复制、分派、手柄状态解析、按键表与 Switch Pro 编码。验证内部状态、报告 ID 0x30、长度 64、按键与左右摇杆等字段，并检查输入缓冲区的读取范围。实际蓝牙配对、服务发现结果、USB 就绪状态为模拟条件，定时器、内存管理等部分片上 ROM 行为由测试代码代替。

| 样本 | 结果 |
|---|---|
| [xpadneo 蓝牙原始抓包](https://github.com/atar-axis/xpadneo/pull/640#issuecomment-6730326125) 54 帧和 [SteamOS 蓝牙记录](https://github.com/ValveSoftware/SteamOS/issues/3058) 20 帧 | 两组都实测为 0x25。原版 0/74 转发，N1 74/74 产生符合预期的报告。 |
| [xpadneo HID 记录](https://github.com/atar-axis/xpadneo/pull/640#issuecomment-6729807744) 731 帧 | 移除 ID 后按 0x25 回放，N1 731/731 通过。这个日志本身没有记录 ATT 通道。 |
| 两组尾部填充值 | 上述每帧后分别填 0 和 1，N1 按键与摇杆结果一致。另用旧通道构造 15 字节报告，原版在尾部为 1 时误读 Share，N1 已消除。 |
| 合成输入 | 1839 组 Nano 输入通过，覆盖单键、方向、摇杆边界、两扳机全部 1024 级与随机组合。8 个发现表位置、80 个拒收场景通过。 |
| 旧手柄路径 | 900 组 16/19 字节合成输入与原版输出一致，对比时排除持续递增的计数器。 |

这些结果是代码路径测试，不是硬件成功率。用户实际使用的 Nano 如未发送按键通知、使用了其他通道、固件没有完成订阅，或接收器在 USB 枚举阶段失败，N1 都无法解决。实机更新、上电、功耗、休眠重连、震动、其他主机模式以及回刷均未验证。请保留原厂 ZIP。

## 可复现性

本包只使用用户提供的 V3.8 作为基底。新编写的汇编和脚本位于 source。参考了 [Denarmo 的 V3.4 社区工程](https://github.com/Denarmo/Goku-2-Adapter-Super-Saiyan-Mod)公开的固件结构和模拟思路，未将其工具或固件集成到本包。V3.8 的地址和逻辑根据实际文件重新核对。

在普通工作目录的空文件夹中运行，勿将接收器升级盘用作工作目录。需要 Python 3.9+、支持 Thumb-2 的 Clang、pyelftools 0.33 和 Unicorn 2.1.4。构建程序要求输入哈希与本次的基底完全一致，并且不覆盖现有文件。示例假设源码放在上一级的 source 目录，原版 ZIP 和解压原版 BIN 放在上一级。

    python3 ../source/build.py ../NS36_V3.8.zip
    python3 ../source/verify.py ../NS36_V3.8.bin NS36_N1.bin

默认执行合成测试。执行完整回放时给 verify.py 追加 --captures 目录路径。脚本只读，要求下列三个公开原始文件的 SHA-256 与本次一致。日志未打包，避免带入无关设备数据。

- [xpadneo-buttons3.log](https://github.com/user-attachments/files/34559053/xpadneo-buttons3.log)
- [nano-button.zip](https://github.com/user-attachments/files/34559975/nano-button.zip)
- [nano-619.log](https://gist.githubusercontent.com/Brandon-Haney/eb4c241fb58a71d452f11d4500768be6/raw/nano_privacy_on_input_ok.txt)（保存时使用该文件名）

## 本次验证程序输出

    Image validation: OK, 70 bytes differ in 2 code windows. Header and secondary image identical.
    Startup memory at C entry: identical; name mapping Xbox Wireless Controller -> type 9 on both.
    xpadneo HID (ID removed, 0x25 assumed): 731 frames; stock 0 forwarded, mod all matched (two guard patterns).
    xpadneo ATT 0x25: 54 frames; stock 0 forwarded, mod all matched (two guard patterns).
    SteamOS #3058 ATT 0x25: 20 frames; stock 0 forwarded, mod all matched (two guard patterns).
    15-byte read boundary and false Capture: fixed.
    Discovery table: 8/8 positions passed.
    Rejected unexpected length / handle / reference / missing discovery entry: 80
    Synthetic Nano cases (including all trigger levels and all hat bytes): 1839
    Original 16/19-byte paths (3 handles, Share off/on, including paddles): 900 stock-equivalent
    PASS. Emulated input -> Switch Pro report before USB. No device or live BLE traffic.
