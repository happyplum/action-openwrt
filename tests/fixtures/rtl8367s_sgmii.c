#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef int phy_interface_t;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define FIELD_PREP(mask, val) (((unsigned int)(val) << __builtin_ctz(mask)) & (mask))
#define PHY_INTERFACE_MODE_SGMII 1
#define PHY_INTERFACE_MODE_2500BASEX 2
#define RTL8365MB_MAGIC_VALUE 0x0249
#define RTL8365MB_CHIP_RESET_REG 0x1322
#define RTL8365MB_EXT_PORT_MODE_SGMII 9
#define RTL8365MB_EXT_PORT_MODE_HSGMII 10
#define RTL8365MB_DIGITAL_INTERFACE_SELECT_REG(id) ((id) == 2 ? 0x13c3 : 0x1305)
#define RTL8365MB_DIGITAL_INTERFACE_SELECT_MODE_OFFSET(id) ((id) == 1 ? 4 : 0)
#define RTL8365MB_DIGITAL_INTERFACE_SELECT_MODE_MASK(id) (0xf << RTL8365MB_DIGITAL_INTERFACE_SELECT_MODE_OFFSET(id))

struct regmap { unsigned int regs[65536], sds[2048], addr; };
struct rtl8365mb_extint { int id; };
struct chip_info { int chip_ver; };
struct rtl8365mb { struct chip_info *chip_info; };
struct realtek_priv { struct regmap *map, *map_nolock; struct rtl8365mb *chip_data; int map_lock; };
static struct rtl8365mb_extint extint = { 1 };
static const struct rtl8365mb_extint *rtl8365mb_get_port_extint(struct realtek_priv *p, int port) { return &extint; }
/* FIRMWARE */
static unsigned int fw_offset, starts, releases;
static unsigned int broken_reg, stuck_reg, stuck_value;
static int calls, fail_at, data_writes, command_reads, busy_reads, locked;
static bool fail_after_write;
static int cleanup_failures, cleanup_calls, logs, last_error;
#define dev_err(dev, fmt, err) do { logs++; last_error = (err); } while (0)
static void rtl83xx_lock(struct realtek_priv *p) { assert(!locked); locked = 1; }
static void rtl83xx_unlock(struct realtek_priv *p) { assert(locked); locked = 0; }

static int write_error(bool cleanup)
{
    if (++calls == fail_at) return -EIO;
    if (cleanup && ++cleanup_calls <= cleanup_failures) return -ETIMEDOUT;
    return 0;
}

static int regmap_write(struct regmap *m, unsigned int reg, unsigned int val)
{
    if ((reg >= 0x6600 && reg <= 0x6602) || reg == 0x13c0) assert(locked);
    int ret = write_error(reg == 0x13c0 && !val);
    if (reg >= 0xe000) {
        assert(locked && (m->regs[0x1322] & 0x10) && (m->regs[0x130c] & 0x20));
        assert((m->regs[0x1336] & 6) == 2);
        assert(reg == 0xe000 + fw_offset && fw_offset < sizeof(rtl8365mb_sgmii_init));
        assert(val == rtl8365mb_sgmii_init[fw_offset]);
        if (!fw_offset) starts++;
        if (reg == broken_reg && !ret) ret = -ETIMEDOUT;
        if (!ret || fail_after_write) fw_offset++;
    }
    if (ret && !fail_after_write) return ret;
    m->regs[reg] = val;
    if (reg == 0x6601) m->addr = val;
    if (reg == 0x6602) data_writes++;
    if (reg == 0x6600) {
        if (val == 0xc0) m->sds[m->addr] = m->regs[0x6602];
        if (val == 0x80) m->regs[0x6602] = m->sds[m->addr];
    }
    return ret;
}

static int regmap_read(struct regmap *m, unsigned int reg, unsigned int *val)
{
    if ((reg >= 0x6600 && reg <= 0x6602) || reg == 0x13c1) assert(locked);
    if (++calls == fail_at) return -EIO;
    if (reg == 0x6600) {
        command_reads++;
        if (busy_reads) { busy_reads--; *val = 0x100; return 0; }
    }
    *val = m->regs[reg];
    return 0;
}

static int regmap_update_bits(struct regmap *m, unsigned int reg, unsigned int mask, unsigned int val)
{
    int ret = write_error(reg == 0x130c && (val & 0x20));
    if (reg == stuck_reg && val == stuck_value) return 0;
    if (ret && !fail_after_write) return ret;
    if (reg == 0x1336 && (val & 2)) {
        assert(locked && (m->regs[0x1322] & 0x10));
        fw_offset = 0;
    }
    if (reg == 0x1322 && !(val & 0x10)) {
        assert(locked && !(m->regs[0x1336] & 2));
        assert(fw_offset == sizeof(rtl8365mb_sgmii_init));
        releases++;
    }
    m->regs[reg] = (m->regs[reg] & ~mask) | (val & mask);
    return ret;
}

/* Bound the mock poll; kernel timing remains the real regmap macro's responsibility. */
#define regmap_read_poll_timeout(map, reg, val, cond, sleep_us, timeout_us) ({ \
    int poll_ret = 0, attempts = 0; \
    do { poll_ret = regmap_read(map, reg, &(val)); \
         if (poll_ret || (cond)) break; \
         if (++attempts == 100) { poll_ret = -ETIMEDOUT; break; } \
    } while (1); poll_ret; })

/* PATCH_CODE */

static void prepare_fw(struct regmap *m)
{
    /* Keep unrelated bits non-zero and start with the high bank selected. */
    m->regs[0x1322] = 0x8000;
    m->regs[0x130c] = 0x8031 & ~0x20;
    m->regs[0x1336] = 0x8045;
    calls = logs = starts = releases = fw_offset = 0;
}

int main(int argc, char **argv)
{
    struct regmap map = {0};
    struct chip_info chip = {0xa0};
    struct rtl8365mb mb = {&chip};
    struct realtek_priv priv = {&map, &map, &mb, 0};
    unsigned int val;
    assert(argc == 2);
    if (!strcmp(argv[1], "extint")) {
        assert(rtl8365mb_ext_init_sgmii(&priv, 6, PHY_INTERFACE_MODE_SGMII) == 0);
        assert(map.regs[0x1305] == 0x90);
        assert(map.regs[0x13c3] == 0);
        assert(starts == 1 && releases == 1);
    } else if (!strcmp(argv[1], "fw-retry")) {
        prepare_fw(&map);
        assert(!rtl8365mb_ext_init_sgmii_fw(&priv));
        int operations = calls;
        assert(starts == 1 && releases == 1);
        for (fail_at = 1; fail_at <= operations; fail_at++) {
            for (int applied = 0; applied <= 1; applied++) {
                prepare_fw(&map);
                fail_after_write = applied;
                assert(!rtl8365mb_ext_init_sgmii_fw(&priv));
                assert(!locked && releases && calls > operations);
                assert(starts == 1 || starts == 2);
                assert(map.regs[0x1322] == 0x8000 && map.regs[0x130c] == 0x8031);
                assert(map.regs[0x1336] == 0x8041);
            }
        }
    } else if (!strcmp(argv[1], "fw-failure")) {
        for (int applied = 0; applied <= 1; applied++) {
            prepare_fw(&map);
            fail_after_write = applied;
            /* First attempt fails with EIO, the retry returns ETIMEDOUT. */
            fail_at = 7 + 500;
            broken_reg = 0xe000 + 500;
            assert(rtl8365mb_ext_init_sgmii_fw(&priv) == -EIO);
            assert(starts == 2 && !releases && logs && last_error == -ETIMEDOUT);
            assert(map.regs[0x1322] == 0x8010 && map.regs[0x1336] == 0x8041);
        }
    } else if (!strcmp(argv[1], "fw-control")) {
        /* Acknowledged writes that do not change the register. */
        unsigned int stuck[][2] = {{0x1322, 0x10}, {0x130c, 0x20}, {0x1336, 2},
                                   {0x1336, 0}, {0x1322, 0}};
        for (int i = 0; i < ARRAY_SIZE(stuck); i++) {
            prepare_fw(&map);
            stuck_reg = stuck[i][0];
            stuck_value = stuck[i][1];
            assert(rtl8365mb_ext_init_sgmii_fw(&priv) == -EIO);
            assert(!locked && !releases && logs);
            if (i < 3) assert(!starts);
            if (i != 0) assert(map.regs[0x1322] == 0x8010);
            if (i != 3) assert(!(map.regs[0x1336] & 2));
            if (i == 0 || i == 3) assert(logs >= 2);
        }
    } else if (!strcmp(argv[1], "read")) {
        map.sds[2] = 0x5a5a; val = 0xbeef; busy_reads = 2;
        assert(rtl8365mb_sds_indacs_read(&priv, 2, &val) == 0);
        assert(val == 0x5a5a && map.sds[2] == 0x5a5a);
        assert(!data_writes && command_reads == 4);
    } else if (!strcmp(argv[1], "read-errors")) {
        for (fail_at = 1; fail_at <= 5; fail_at++) {
            calls = 0; val = 0xbeef;
            assert(rtl8365mb_sds_indacs_read(&priv, 2, &val) == -EIO);
            assert(val == 0xbeef && !locked);
        }
    } else if (!strcmp(argv[1], "write-errors")) {
        for (fail_at = 1; fail_at <= 5; fail_at++) {
            calls = 0;
            assert(rtl8365mb_sds_indacs_write(&priv, 2, 0xabcd) == -EIO);
            assert(!locked);
        }
    } else if (!strcmp(argv[1], "timeout")) {
        busy_reads = 100; val = 0xbeef;
        assert(rtl8365mb_sds_indacs_read(&priv, 2, &val) == -ETIMEDOUT);
        assert(val == 0xbeef && !data_writes && !locked);
        busy_reads = 100;
        assert(rtl8365mb_sds_indacs_write(&priv, 2, 0xabcd) == -ETIMEDOUT);
        assert(!data_writes && !locked);
    } else if (!strcmp(argv[1], "nway-error")) {
        fail_at = 1;
        assert(rtl8365mb_ext_sgmii_nway(&priv, false) == -EIO);
        assert(calls == 1 && !data_writes);
    } else if (!strcmp(argv[1], "nway-restore")) {
        /* Inject into the pause, indirect read and indirect write. */
        for (fail_at = 2; fail_at <= 12; fail_at++) {
            for (int applied = 0; applied <= 1; applied++) {
                fail_after_write = applied;
                calls = cleanup_calls = 0;
                map.regs[0x130c] = 0x8031;
                assert(rtl8365mb_ext_sgmii_nway(&priv, false) == -EIO);
                assert(!locked && cleanup_calls == 1 && !logs);
                assert(map.regs[0x130c] == 0x8031);
            }
        }
        calls = cleanup_calls = fail_at = 0;
        busy_reads = 100;
        assert(rtl8365mb_ext_sgmii_nway(&priv, false) == -ETIMEDOUT);
        assert(cleanup_calls == 1 && map.regs[0x130c] == 0x8031);
    } else if (!strcmp(argv[1], "nway-stopped")) {
        map.regs[0x130c] = 0x8011;
        assert(!rtl8365mb_ext_sgmii_nway(&priv, false));
        assert(map.regs[0x130c] == 0x8011 && !cleanup_calls);
        calls = 0;
        fail_at = 2;
        assert(rtl8365mb_ext_sgmii_nway(&priv, false) == -EIO);
        assert(map.regs[0x130c] == 0x8011 && !cleanup_calls);
    } else if (!strcmp(argv[1], "option-error")) {
        for (fail_at = 1; fail_at <= 2; fail_at++) {
            calls = cleanup_calls = 0;
            fail_after_write = true;
            assert(rtl8365mb_get_chip_option(&priv, &val) == -EIO);
            assert(!locked && cleanup_calls == 1 && !map.regs[0x13c0]);
        }
    } else if (!strcmp(argv[1], "cleanup")) {
        for (int option = 0; option <= 1; option++) {
            for (int original_error = 0; original_error <= 1; original_error++) {
                for (cleanup_failures = 1; cleanup_failures <= 2; cleanup_failures++) {
                    calls = cleanup_calls = logs = 0;
                    fail_at = original_error ? (option ? 2 : 3) : 0;
                    map.regs[0x130c] = 0x8031;
                    map.regs[0x13c1] = 0x1234;
                    int ret = option ? rtl8365mb_get_chip_option(&priv, &val)
                                     : rtl8365mb_ext_sgmii_nway(&priv, false);
                    assert(cleanup_calls == 2 && !locked);
                    if (cleanup_failures == 1) {
                        assert(ret == (original_error ? -EIO : 0) && !logs);
                        assert(!map.regs[0x13c0] && map.regs[0x130c] == 0x8031);
                        if (option && !original_error) assert(val == 0x1234);
                    } else {
                        assert(ret == (original_error ? -EIO : -ETIMEDOUT));
                        assert(logs == 1 && last_error == -ETIMEDOUT);
                    }
                }
            }
        }
    } else if (!strcmp(argv[1], "nway")) {
        map.sds[2] = 0xa65a;
        assert(rtl8365mb_ext_sgmii_nway(&priv, false) == 0);
        assert(map.sds[2] == ((0xa65a & ~0x200) | 0x100));
        assert(rtl8365mb_ext_sgmii_nway(&priv, true) == 0);
        assert(map.sds[2] == (0xa65a | 0x300));
    } else { assert(0); }
    assert(!locked);
    return 0;
}
