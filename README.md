一个自用的 openwrt 打包仓库

目前设备 r68s

项目参考
[P3TERX/Actions-OpenWrt](https://github.com/P3TERX/Actions-OpenWrt)
[ophub/amlogic-s9xxx-openwrt](https://github.com/ophub/amlogic-s9xxx-openwrt)

## NSY-G68-PLUS 交换机模式

默认使用 DSA，定时构建也使用 DSA；手动构建可通过 `SWMODE` 显式选择 `switch`。
DIY2 按模式将 DTS、`02_network` 和 `.config` 模板写入 OpenWrt 构建目录，
并选择对应驱动包；缺失任一模板时停止构建。DSA 使用 `kmod-dsa-rtl8365mb`，
网口为 `lan1` 至 `lan4` 和 `wan`，旧交换机节点在 DSA DTS 中禁用。
选定模式后，构建目录只保留生效的 `02_network`，避免 `board_detect` 依次执行两份模式模板而覆盖网络配置。

**跨模式升级前请备份。** 旧 switch 模式使用 `eth0`、`eth1` 和 `switch0`，DSA 使用具名网口。
从一种模式切换到另一种时，先导出完整配置并保存到电脑，记录静态地址、拨号、网桥及 VLAN 设置，
准备好原固件和可用的本地恢复方式。确认备份后，升级时取消勾选“保留配置”，这会清除当前设置。
首次启动后直连 LAN，用 DHCP 获取地址，访问 `192.168.7.1`，按新接口名逐项恢复设置。
不要直接导入旧网络配置或整包恢复旧备份。固件不会自动转换自定义网络。

源码固定为 ImmortalWrt `openwrt-25.12` 的
`84b665b5de552e297d0f7d755b88a46fc0cfeb13`，对应 Linux 6.12.112；
源码提交只在该设备工作流的 `REPO_COMMIT` 维护，工具链缓存按提交隔离。
编译缓存按设备和交换机模式分别保存，上游源码或软件源变化时仍可复用兼容的编译结果。
软件源提交由 `NSY-G68-PLUS/feeds.conf.default` 维护，DIY2 不再次更新 feeds。
DIY2 在覆盖板级文件前校验真实内核系列为 6.12，镜像补丁检查或应用失败时停止。

SGMII、XPCS、CombPHY 等已由该源码基线提供的补丁直接复用上游版本；
板级新增补丁保留在 `NSY-G68-PLUS/userpatches/target/linux/rockchip/patches-6.12`。
SmartDNS WebUI 构建补丁为 `TARGET_CC` 添加引用，确保包含 `ccache` 的编译器参数完整传给 `make`。
RTL8367S 的补充驱动使用外部接口 ID 配置寄存器，并修正 SDS 间接读取，
按同驱动已有约定锁住完整事务、有限等待 busy 清除和传播 I/O 错误。
寄存器访问依据见 [原始驱动评审](https://lists.openwall.net/netdev/2022/05/10/384)。
写入 SGMII 内部固件时，驱动会检查控制器复位和编程窗口状态。中途失败后，先确认控制器处于复位状态并关闭窗口，再从头重试一次。
配置自协商失败时会尝试恢复控制器原来的运行状态。
VLAN 表读写在命令前后轮询忙状态，连续相同命令也会逐次下发。
VLAN 初始化前建立表访问锁。端口加入网桥失败时，会尝试恢复原有的转发范围。
新增、修改或删除 VLAN 失败时，驱动尝试恢复成员表、端口默认 VLAN（PVID）和帧接收设置，并保留原始错误。
撤销 PVID 只清零该端口的 5 位索引，保留相邻端口和未定义位。启用 VLAN 过滤时，无 PVID 的端口只收带标签帧。
关闭过滤时同时恢复无标签帧接收、出口透明转发和原始标签保留，端口隔离仍然生效。
网口启停时内核自动增删 VLAN 0，驱动保留独立端口通信所需的 CPU 口成员和无标签位。
PVID 表满时只复用没有端口引用的非零槽位，保留 4K 表里的 VLAN 成员关系。

入桥同步失败时，DSA 清除网桥学习设置，恢复原来的生成树协议（STP）状态。离桥时会继续清理其他端口。
STP 写入、离桥隔离和独立端口的 VLAN 过滤重置遇到瞬时错误会重试一次。入桥回滚无法恢复隔离，或这些操作持续失败时，
驱动记录错误并尝试阻断故障端口，拒绝它重新加入网桥，直至交换机重新初始化。
若日志出现 `blocked until switch reset`，请检查交换机通信并在故障排除后重启设备。
持续的硬件读写故障可能使回滚或阻断也无法生效。

交换机初始化时，CPU 口 6、7 只向外部口 0 至 4 转发，外部口在加入网桥前只向 CPU 口转发。
本地回归覆盖模式文件选择、版本与补丁失败处理、端口隔离和实际补丁函数的寄存器访问；
测试命令同下文。固件网口仍需在真实设备核对链路、LAN DHCP、WAN 和 VLAN，
自动化回归不能代替刷机后的硬件验证。

## Go 构建版本

NN6000、R68S、NSY-G68-PLUS 和 SystemReady 的 DIY2 在最后一次更新 feeds 后，
统一调用根目录 `pin-golang.sh`，将 `feeds/packages/lang/golang` 固定为
ImmortalWrt packages 提交 `0ee3fbc2992c75b2668933467479343c5e4c75e9` 的完整 Go 1.27.2 构建配方，
以满足 Xray 26.10.21 对 Go 1.27 的要求。版本只在该脚本维护，保留官方源码校验。
该处理会清理旧 Go 安装链接、刷新索引并重新安装 Go 构建包；失败时停止 DIY2。
固定后不可再次更新 packages 源。Ophub R68S 仅打包已有 rootfs，不适用此处理。

定向测试：`python3 -B -m unittest discover -s tests -v`（在 Linux/WSL 中执行，需要 Bash）。
Go 包固定会影响这些固件内的全部 Go 软件包，发布前需核对实际 host Go 版本、Xray 和完整固件构建结果。

构建加速、Actions 缓存策略和 OpenWrt 运行时配置的已落实项与待定项见 [docs/构建加速与配置优化.md](docs/构建加速与配置优化.md)。
`config/*.conf` 里的 sysctl 在 `main` 分支构建时直接取自本次 checkout（其他分支仍从远端 `main` 拉）。

WSL
由于 WSL 的 PATH 中包含带有空格的 Windows 路径，有可能会导致编译失败，请在 make 前面加上：

```bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
```

OpenWrt 必选项

```
Target System  -> Arm SystemReady (EFI) compliant
Subtarget      -> 64-bit (armv8) machines
Target Profile -> Generic EFI Boot
Target Images  -> tar.gz

OR

Target System  -> QEMU ARM Virtual Machine
Subtarget      -> QEMU ARMv8 Virtual Machine (cortex-a53)
Target Profile -> Default
Target Images  -> tar.gz


Kernel modules -> Wireless Drivers -> kmod-brcmfmac(SDIO)
                                   -> kmod-brcmutil
                                   -> kmod-cfg80211
                                   -> kmod-mac80211


Languages -> Perl
             -> perl-http-date
             -> perlbase-file
             -> perlbase-getopt
             -> perlbase-time
             -> perlbase-unicode
             -> perlbase-utf8
          -> Python
             -> Python3-ctypes
             -> Python3-logging
             -> Python3-yaml


Network -> File Transfer -> curl、wget-ssl
        -> Version Control Systems -> git
        -> WirelessAPD   -> hostapd-common
                         -> wpa-cli
                         -> wpad-mesh-openssl
        -> iw


Utilities -> Compression -> bsdtar、pigz
          -> Disc -> blkid、fdisk、lsblk、parted
          -> Editors -> nano、vim
          -> Filesystem -> attr、btrfs-progs(Build with zstd support)、chattr、dosfstools、
                           e2fsprogs、f2fs-tools、f2fsck、lsattr、mkf2fs、xfs-fsck、xfs-mkfs
          -> Shells -> bash
          -> Time Zone info -> zoneinfo-america、zoneinfo-asia、zoneinfo-core、zoneinfo-europe (other)
          -> acpid、coremark、coreutils(-> coreutils-base64、coreutils-dd、coreutils-df、coreutils-nohup、
             coreutils-tail、coreutils-timeout、coreutils-touch、coreutils-tr、coreutils-truncate)、
             gawk、getopt、jq、lm-sensors、losetup、pv、tar、uuidgen
```

# 2026年1月14日
发现node组件会大量增加编译时间，进行移除

# 2026年1月18日
nginx一开NN6000和G68S感觉性能都会下降，用起来有点不舒服