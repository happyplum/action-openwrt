#!/bin/bash
#========================================================================================================================
# https://github.com/ophub/amlogic-s9xxx-openwrt
# Description: Automatically Build OpenWrt for Amlogic s9xxx tv box
# Function: Diy script (After Update feeds, Modify the default IP, hostname, theme, add/remove software packages, etc.)
# Source code repository: https://github.com/coolsnowwolf/lede / Branch: master
#========================================================================================================================

echo "开始 DIY2 配置……"
echo "========================="
# ------------------------------- Custom Package -------------------------------
./scripts/feeds update -a
# ------------------------------- Custom Package -------------------------------

# ------------------------------- Main source started -------------------------------
#

# Modify default IP
#sed -i 's/192.168.1.1/192.168.7.1/g' package/base-files/files/bin/config_generate

# Modify default theme
sed -i 's/luci-theme-bootstrap/luci-theme-argon/g' feeds/luci/collections/luci/Makefile

# Modify hostname
sed -i 's/OpenWrt/Happyplum-Router/g' package/base-files/files/bin/config_generate

# Set default IP address
default_ip="192.168.1.1"
ip_regex="^((25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$"
# Modify default IP if an argument is provided and it matches the IP format
[[ -n "${1}" && "${1}" != "${default_ip}" && "${1}" =~ ${ip_regex} ]] && {
    echo "Modify default IP address to: ${1}"
    sed -i "/lan) ipad=\${ipaddr:-/s/\${ipaddr:-\"[^\"]*\"}/\${ipaddr:-\"${1}\"}/" package/base-files/*/bin/config_generate
}

# 优化：main 分支直接用本次 checkout 的 sysctl 文件，避免每次构建去 raw.githubusercontent.com 拉自己；
# 其他仓库/分支保持旧逻辑（从远端 main 拉），以免本地文件与远端不一致时悄悄改变行为。
sysctl_dir=package/base-files/files/etc/sysctl.d
if [[ "${GITHUB_REPOSITORY:-}" == "happyplum/action-openwrt" && "${GITHUB_REF:-}" == "refs/heads/main" && -d "${GITHUB_WORKSPACE:-}/config" ]]; then
    mkdir -p "${sysctl_dir}"
    install -m 0644 "${GITHUB_WORKSPACE}/config/"{0-base,0-v4,0-v6,1-netfilter}.conf "${sysctl_dir}/"
    install -m 0644 "${GITHUB_WORKSPACE}/R68S/interface/balance_irq" package/base-files/files/etc/balance_irq
else
    rm -rf ${sysctl_dir}/0-base.conf
    wget -P ${sysctl_dir} https://raw.githubusercontent.com/happyplum/action-openwrt/refs/heads/main/config/0-base.conf
    rm -rf ${sysctl_dir}/0-v4.conf
    wget -P ${sysctl_dir} https://raw.githubusercontent.com/happyplum/action-openwrt/refs/heads/main/config/0-v4.conf
    rm -rf ${sysctl_dir}/0-v6.conf
    wget -P ${sysctl_dir} https://raw.githubusercontent.com/happyplum/action-openwrt/refs/heads/main/config/0-v6.conf
    rm -rf ${sysctl_dir}/1-netfilter.conf
    wget -P ${sysctl_dir} https://raw.githubusercontent.com/happyplum/action-openwrt/refs/heads/main/config/1-netfilter.conf
    rm -rf package/base-files/files/etc/balance_irq
    wget -P package/base-files/files/etc  https://raw.githubusercontent.com/happyplum/action-openwrt/refs/heads/main/R68S/interface/balance_irq
fi
rm -rf package/base-files/files/usr/sbin/balethirq.pl
wget -P package/base-files/files/usr/sbin https://raw.githubusercontent.com/unifreq/openwrt_packit/master/files/balethirq.pl
rm -rf package/base-files/files/usr/sbin/fixcpufreq.pl
wget -P package/base-files/files/usr/sbin https://raw.githubusercontent.com/unifreq/openwrt_packit/master/files/fixcpufreq.pl
sed -i 's/schedutil/performance/g'  package/base-files/files/usr/sbin/fixcpufreq.pl

# 添加自启动
chmod 755 -R package/base-files/files/usr/sbin
sed -i '/exit 0/i\/usr/sbin/balethirq.pl' package/base-files/files/etc/rc.local
sed -i '/exit 0/i\/usr/sbin/fixcpufreq.pl' package/base-files/files/etc/rc.local

# 下载singbox的db数据
rm -rf package/base-files/files/usr/share/singbox/geoip.db
wget -P package/base-files/files/usr/share/singbox https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geoip.db
rm -rf package/base-files/files/usr/share/singbox/geosite.db
wget -P package/base-files/files/usr/share/singbox https://github.com/MetaCubeX/meta-rules-dat/releases/download/latest/geosite.db

# 下载v2ray的dat数据
rm -rf feeds/packages/net/v2ray-geodata
rm -rf package/base-files/files/usr/share/v2ray/geoip.dat
wget -P package/base-files/files/usr/share/v2ray https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat
rm -rf package/base-files/files/usr/share/v2ray/geosite.dat
wget -P package/base-files/files/usr/share/v2ray https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat
rm -rf package/base-files/files/usr/share/xray
mkdir package/base-files/files/usr/share/xray
ln -s /usr/share/v2ray/geoip.dat package/base-files/files/usr/share/xray/geoip.dat
ln -s /usr/share/v2ray/geosite.dat package/base-files/files/usr/share/xray/geosite.dat

# ------------------------------- Main source ends -------------------------------

# ------------------------------- Other started -------------------------------
#
# 1.设置OpenWrt 文件的下载仓库
# mosdns
rm -rf package/mosdns
git clone --depth=1 -b v5 --single-branch https://github.com/sbwml/luci-app-mosdns package/mosdns

# smartdns
# 2026年1月28日 失败了 github上下载的一直会校验错误，很奇怪
# rm -rf package/luci-app-smartdns
# rm -rf feeds/packages/net/smartdns
# git clone --depth=1 --single-branch https://github.com/pymumu/luci-app-smartdns package/luci-app-smartdns
# git clone --depth=1 --single-branch https://github.com/pymumu/openwrt-smartdns feeds/packages/net/smartdns
# sed -i 's/227eef2dfffb56445145e7b8a76f6d6fa678ce3e99aceec58f7d35564f4cfafd/4401734712dd034eb1088ce440d1bc64d053dfcd6f63f66c08cd48ab68593042/g' feeds/packages/net/smartdns/Makefile
# sed -i 's/609fec024396a3a26278ef9fe7bd49aeca478e3163fc53c699a5f402fa0320f0/f8bfb91ae0992dd62392ebb2b7d968d514f7cbc3cc6a5d975dafdd6b27bf0a0c/g' feeds/packages/net/smartdns/Makefile

#
# Apply patch
# git apply ../config/patches/{0001*,0002*}.patch --directory=feeds/luci
#
# ------------------------------- Other ends -------------------------------
# pine64-img needs the combined Rockchip image, not the inherited raw u-boot.bin.
uboot_mk=package/boot/uboot-rockchip/Makefile
r68s_range='/^define U-Boot\/fastrhino-r68s-rk3568$/,/^endef$/'
r68s_block=$(sed -n "${r68s_range}p" "$uboot_mk") || exit 1
if [[ "$r68s_block" != *'$(U-Boot/rk3568/Default)'* || "$r68s_block" != *$'\nendef' || "$r68s_block" == *$'\ndefine '* ]]; then
    echo "Cannot locate R68S U-Boot definition in $uboot_mk" >&2
    exit 1
fi
if [[ "$r68s_block" != *$'\n  UBOOT_IMAGE:=u-boot-rockchip.bin\n'* ]]; then
    sed -i "${r68s_range}{ /^endef$/i\\  UBOOT_IMAGE:=u-boot-rockchip.bin
    }" "$uboot_mk" || exit 1
fi

bash "$(dirname "${BASH_SOURCE[0]}")/../pin-golang.sh" || exit $?
./scripts/feeds install -a

echo "========================="
echo " DIY2 配置完成……"
