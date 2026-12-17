#!/bin/sh
# Only included in the manual diagnostic image. No network reconfiguration.
net=/sys/class/net
led=/sys/class/leds/led-power
report=/root/g68-dsa.txt
driver_fault=no

value() {
	cat "$1" 2>/dev/null || echo -
}

snapshot() {
	local name path link driver master carrier conduit eth dsa=0 bridged=0 linked=0
	local wan_device lan_ip=no leases=no messages

	echo "stage=$1 uptime=$(cut -d. -f1 /proc/uptime) kernel=$(uname -r)"
	for name in eth0 eth1 lan1 lan2 lan3 lan4 wan br-lan; do
		path="$net/$name"
		if [ ! -d "$path" ]; then
			echo "$name missing"
			continue
		fi
		link=$(value "$path/iflink")
		driver=$(readlink "$path/device/driver")
		master=$(readlink "$path/master")
		carrier=$(value "$path/carrier")
		conduit=-
		for eth in eth0 eth1; do
			if [ "$link" != - ] && [ "$link" = "$(value "$net/$eth/ifindex")" ]; then
				conduit=$eth
			fi
		done
		echo "$name driver=${driver##*/} iflink=$link parent=$conduit master=${master##*/} carrier=$carrier state=$(value "$path/operstate") rx=$(value "$path/statistics/rx_packets") tx=$(value "$path/statistics/tx_packets")"
		case "$name" in
			lan*|wan)
				# Linux DSA sets DEVTYPE and points iflink at the CPU conduit.
				if grep -qx 'DEVTYPE=dsa' "$path/uevent" &&
				   [ "${driver##*/}" = rtl8365mb-mdio ] && [ "$conduit" != - ]; then
					dsa=$((dsa + 1))
				else
					echo "$name DSA binding not confirmed"
				fi
				;;
		esac
		case "$name" in
			lan*)
				[ "${master##*/}" = br-lan ] && bridged=$((bridged + 1))
				[ "$carrier" = 1 ] && linked=$((linked + 1))
				;;
		esac
	done

	# A disconnected WAN need not have an active DHCP client yet.
	wan_device=$(uci -q get network.wan.device)
	ip -4 -o addr show dev br-lan 2>/dev/null | grep -q ' inet 192\.168\.7\.1/' && lan_ip=yes
	[ -s /tmp/dhcp.leases ] && leases=yes
	# Carrier may remain up even after the switch blocks a port.
	messages=$(dmesg | grep -Ei 'rtl83|realtek-mdio|stmmac|rk_gmac|xpcs|sgmii|rgmii|mdio_bus|DSA:|blocked until switch reset|failed to force mode on port' |
		sed -E 's/([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}/[mac]/g')
	if printf '%s\n' "$messages" | grep -Eiq 'blocked until switch reset|xpcs_soft_reset fail|SGMII firmware download failed|failed to (restart SGMII|configure [SR]GMII|force mode on port)'; then
		driver_fault=yes
	fi
	echo "dsa_ports=$dsa lan_in_bridge=$bridged lan_links=$linked default_lan_ip=$lan_ip wan_device=$wan_device leases_present=$leases"
	if [ "$dsa" != 5 ]; then
		flashes=1
	elif [ "$driver_fault" = yes ]; then
		flashes=5
	elif [ "$bridged" != 4 ] || [ "$lan_ip" != yes ] || [ "$wan_device" != wan ] || [ -L "$net/wan/master" ]; then
		flashes=2
	elif [ "$linked" = 0 ]; then
		flashes=3
	else
		flashes=4
	fi
	echo "flashes=$flashes driver_fault=$driver_fault"
	printf '%s\n' "$messages" | tail -n 60
}

save_report() {
	local pending
	pending=$(mktemp "$report.XXXXXX") || return 1
	if cat "$1" > "$pending" && mv -f "$pending" "$report"; then
		sync
	else
		rm -f "$pending"
	fi
}

signal_status() {
	local original rounds=12 count
	[ -w "$led/brightness" ] || return 0
	# Do not take over a user-selected LED trigger.
	[ ! -e "$led/trigger" ] || grep -q '\[none\]' "$led/trigger" || return 0
	original=$(cat "$led/brightness") || return
	trap 'echo "$original" > "$led/brightness"; exit' INT TERM
	while [ "$rounds" -gt 0 ]; do
		echo 0 > "$led/brightness"
		sleep 4
		count=$flashes
		while [ "$count" -gt 0 ]; do
			echo 1 > "$led/brightness"
			sleep 1
			echo 0 > "$led/brightness"
			sleep 1
			count=$((count - 1))
		done
		rounds=$((rounds - 1))
	done
	echo "$original" > "$led/brightness"
	trap - INT TERM
}

case "$1" in
	--boot)
		umask 077
		# Retain the early evidence even if the later snapshot never runs.
		tmp=$(mktemp /tmp/g68-dsa.XXXXXX) || exit 1
		snapshot early > "$tmp"
		save_report "$tmp"
		sleep 60
		snapshot ready >> "$tmp"
		save_report "$tmp"
		rm -f "$tmp"
		signal_status
		;;
	*) snapshot live ;;
esac
