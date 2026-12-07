# 多设备协同使用指南

JASON Studio · JMOD 2.7.3

设备概览分别显示每块板的状态；在独立的设备协同页选择成员，配置自动或手动分工。连接设备、启用协同和开始采集是三个独立操作。应用配置只保存分工参数，未启用协同时不会接管或启动设备。

## 命令行

终端和网页控制台共用同一个协调器，不直接重复打开 USB。启动本机 Dashboard 服务后，可使用以下命令：

```sh
python3 marauder_cli.py scanap --array auto --channels 1,6,11,36,149
python3 marauder_cli.py scanall --array auto --duration 30
python3 marauder_cli.py scancombined --array manual \
  --assign 10:bd:a3:f3:a7:18=1,6,11 \
  --assign 10:bd:a3:e3:4f:00=36,149
python3 marauder_cli.py array status
python3 marauder_cli.py stopscan
```

将示例 ID 替换为本机枚举的身份。网页控制台直接输入同样的扫描命令即可。
终端全局选项 `--port 8766`、`--json`、`--no-wait` 放在命令之前；默认等待设备确认，25 秒超时后明确报错，任务意图仍可用 `array status` 核对。
协同已经启用时，省略 `--array` 沿用当前分工；从终端首次启动默认自动模式。
手动首选分工必须完整覆盖信道且不重复；离线成员的信道临时转交，重连后恢复。
`array disable` 停止并退出协同，`array help` 显示完整语法。单块板的串口 CLI 不能直接管理其他 USB 板。

Waveshare 双板及多板模式使用低亮度常亮灯：白色为空闲、绿色为 2.4 GHz、蓝色为 5 GHz、紫色为混合频段、琥珀色为成员缺失、红色为驱动错误。停止采集保留低亮白灯表示 USB 仍连接；`EnableLED` 关闭时不点亮。灯效按状态变化更新，不增加周期串口轮询。XIAO 的单色 LED 保留原有策略，频段和角色以界面为准。


## 连接、切换和独立控制

- 首次发现多块板时，顶部提供“连接所有设备”；也可在任一设备卡片上逐个连接。
- 至少两块已核验且空闲、支持协同的设备就绪后，顶部显示“启用协同”。启用只接管成员，不启动采集。
- 协同启用后，顶部“配置协同”打开协同页面，旁边“停用协同”停止协同采集并保留各板连接。
- 每块设备均可手动断开；该设备显示“已手动断开”，不会报连接故障或自动连回。重新连接需明确操作。协同采集中的其他成员可接管其信道。
- 全部手动断开会取消协同任务，重新接入不会自动恢复采集。意外 USB/会话中断仍显示错误和恢复进度。

控制台使用“协同”与各设备标签页，每块设备的日志、输入草稿和命令补全单独保存。标签和输入框标明命令目标；协同管理中的成员只接受单板只读查询，操作整个协同任务请使用“协同”标签。停用协同后，各设备可以独立运行命令。

终端可指定物理身份控制单板，参数放在命令前：

```sh
python3 marauder_cli.py --device 10:bd:a3:f3:a7:18 deviceinfo
python3 marauder_cli.py --device 10:bd:a3:e3:4f:00 scanap
python3 marauder_cli.py --device 10:bd:a3:e3:4f:00 stopscan
```

Waveshare 独立模式在成功协商 JMOD Host_Connection 后闪一次高亮白灯（180 ms），随后空闲时熄灭。仅插入 USB 或未协商成功不会作为成功反馈。协同模式仍使用低亮度常亮状态灯；停用协同后恢复独立灯效。关闭 EnableLED 会禁用成功提示和状态灯。
