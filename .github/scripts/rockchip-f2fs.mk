# Loaded before OpenWrt freezes TARGET_FILESYSTEMS and applies its image filter.
fs-types-y += f2fs

define Image/mkfs/f2fs
	grep -qx 'CONFIG_F2FS_FS=y' "$(LINUX_DIR)/.config"
	truncate -s 0 "$@"
	truncate -s $(ROOTFS_PARTSIZE) "$@"
	/usr/sbin/mkfs.f2fs -f -R 0:0 -l rootfs "$@"
	/usr/sbin/sload.f2fs $(if $(SOURCE_DATE_EPOCH),-T $(SOURCE_DATE_EPOCH)) -f "$(call mkfs_target_dir,$(1))" "$@"
	/usr/sbin/fsck.f2fs -f "$@"
endef
