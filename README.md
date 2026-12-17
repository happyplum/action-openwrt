一个自用的 openwrt 打包仓库

项目参考
[P3TERX/Actions-OpenWrt](https://github.com/P3TERX/Actions-OpenWrt)
[ophub/amlogic-s9xxx-openwrt](https://github.com/ophub/amlogic-s9xxx-openwrt)

## 选择根文件系统

NSY-G68-PLUS 和 R68S 的 ImmortalWrt 常规构建只生成 ext4 和实验性 F2FS 两种镜像。选择 F2FS 时下载
`*-f2fs-sysupgrade.img.gz`。刷机前按机型和文件名选择，启动分区和分区布局不变，
第二分区使用 F2FS，配置容量为 960 MiB。G68-PLUS 的 DSA 诊断包仍只提供 ext4。

切换格式会重写根分区。先把配置、业务数据和可恢复的原固件备份到电脑。
首次试用按整盘镜像刷写，启动后用 `grep " / " /proc/mounts` 确认根文件系统为 `f2fs`。
自动扩容和保留配置升级尚未实机验证。不要对 F2FS 分区运行 ext4 扩容或修复工具。

NN6000 v2 沿用 LibWrt 的 SquashFS 升级包。SystemReady 只生成 rootfs 压缩包，
Ophub R68S 的磁盘格式由外部打包流程决定。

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

### 无 TTL 时用电源灯和 RKDevTool 检查 DSA

手动运行 `Build OpenWrt NSY-G68-PLUS`，选择 `SWMODE=dsa` 并勾选 `DSA_DIAG`。
诊断包只保存在本次 Actions 运行的 `g68-dsa-diag` artifact 中，保留 3 天，不发布到 Release。
默认构建和定时构建不装诊断服务。诊断版不改网口配置，也不会自动切换成旧 switch 模式。

1. 先将原配置和可恢复的固件保存在电脑上。使用包内的 ext4 镜像和配套的
   `g68-dsa-diag-partition.txt`，核对 SHA256。记录的是压缩包内 `.img.gz` 文件的哈希。
   如使用原始磁盘镜像刷机，先解压成 `.img`。下文的分区地址仅适用于该镜像的原始整盘布局。
2. 使用默认网络配置，启动前将电脑直连 LAN，电脑设为自动获取 IP。WAN 可以不接。
   诊断服务在用户空间启动时和约 60 秒后各采集一次，以第二次结果为准。
   等待约一到两分钟，观察电源灯。每组之间有约 5 秒的熄灯间隔，重复 12 组后恢复原亮度。
   电源灯已有其他触发器时不会接管。没有闪烁不能直接判断 DSA 失败。
3. 电脑应能获取 `192.168.7.x` 地址并访问 `192.168.7.1`。逐个换到其余 LAN 口验证，再接 WAN 验证上联。
   如能登录，可执行 `/usr/sbin/g68-dsa-diag` 获取即时状态。

| 每组闪烁 | 第二次采集时的状态 |
|---|---|
| 1 次 | 未确认五口全部为 DSA。检查缺失接口、Realtek 驱动和上联接口 |
| 2 次 | 五口已注册为 DSA，默认 LAN 网桥、地址或 WAN 绑定不符合预期 |
| 3 次 | 五口已注册为 DSA，默认配置匹配，未检测到 LAN 物理链路 |
| 4 次 | 五口已注册为 DSA，默认配置匹配，至少一个 LAN 有物理链路。仍要实测 DHCP 和收发 |
| 5 次 | 五口已注册为 DSA，但本次采集发现端口被阻断或内部链路配置失败的日志。即使网线有载波也会提示 |

**通过 USB 读回报告。** 在同一次正常启动完成采集后直接进入恢复模式，再次正常启动会刷新报告。
在 RKDevTool 的高级功能中确认目标存储是刷入诊断版的设备。Loader 模式可尝试读取存储。
若显示 Maskrom，需先使用该板已验证的匹配 Loader 在内存中启动，再确认可读。
按工具的输入进制填写配套文本的 `start_lba`（起始扇区）和 `sector_count`（扇区数），单位为 512 字节。
选择“导出镜像”，只导出第二分区。不要选择“擦除扇区”或写入操作。
若分区布局变过、Loader 不匹配或不支持读取，请停止并保留灯号。
参见[瑞芯微存储应用说明的高级功能页](https://www.aipaipai.wiki/pdfs/rockchip/common/nvm/rockchip-application-notes-storage-cn.pdf#page=23)。

将导出的第二分区保存为 `rootfs.img`，在其所在目录用 PowerShell 和已安装 e2fsprogs 的 WSL Ubuntu 读取。

```powershell
wsl.exe -d Ubuntu --exec /usr/sbin/debugfs -R 'cat /root/g68-dsa.txt' ./rootfs.img
```

只需分享报告中的网口结果和相关错误，先检查是否包含隐私信息。分区镜像可能包含密码、密钥及个人配置，请留在本机。
`stage=ready` 中的 `dsa_ports=5` 要求五个接口均有 `DEVTYPE=dsa`、绑定 `rtl8365mb-mdio`，且 `iflink` 指向本板的以太网控制器。
`leases_present` 仅表示有租约文件内容。若只有 `early` 或没有报告，可能是系统没启动到采集阶段、根分区无法写入或读回了错误分区。
USB 恢复模式无法代替早期内核串口日志。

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