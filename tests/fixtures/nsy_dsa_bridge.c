#include <assert.h>
#include <errno.h>
#include <stdbool.h>

typedef unsigned char u8;
enum { BR_STATE_DISABLED = 0, BR_STATE_FORWARDING = 3 };
enum { JOIN_ERROR, OFFLOAD_ERROR, FILTER_ERROR, AGEING_ERROR, SUCCESS };
struct net_device { int unused; };
struct dsa_bridge { struct net_device *dev; };
struct dsa_port {
    struct net_device *user;
    u8 stp_state;
    bool bridged, learning, filtering;
};
static int stage, leaves, flushed, resets;

static int dsa_port_switchdev_sync_attrs(struct dsa_port *dp, void *extack)
{
    dp->learning = true;
    dp->stp_state = BR_STATE_DISABLED;
    if (stage == FILTER_ERROR)
        return -EIO;
    dp->filtering = true;
    return stage == AGEING_ERROR ? -ETIMEDOUT : 0;
}

#define switchdev_bridge_port_unoffload(...) assert(stage >= FILTER_ERROR)
#define dsa_flush_workqueue() (flushed++)
#define dsa_broadcast(event, info) (leaves++)
#define dsa_port_bridge_destroy(dp, br) ((dp)->bridged = false)

static void dsa_port_clear_brport_flags(struct dsa_port *dp)
{
    assert(!dp->bridged && leaves == 1 && flushed == 1);
    dp->learning = false;
}

static void dsa_port_set_state_now(struct dsa_port *dp, u8 state, bool fast_age)
{
    assert(!dp->bridged && !dp->learning && fast_age);
    dp->stp_state = state;
}

static void dsa_port_reset_vlan_filtering(struct dsa_port *dp, struct dsa_bridge bridge)
{
    assert(!dp->bridged && bridge.dev);
    dp->filtering = false;
    resets++;
}

/* CLEANUP */

static int join(struct dsa_port *dp, struct net_device *br)
{
    struct { struct dsa_bridge bridge; } info = { .bridge.dev = br };
    void *extack = 0;
    /* DECLARATIONS */
    dp->bridged = true;
    err = -EINVAL;
    if (stage == JOIN_ERROR)
        goto out_rollback;
    if (stage == OFFLOAD_ERROR)
        goto out_rollback_unbridge;
    /* ROLLBACK */
}

int main(void)
{
    const int expected[] = {-EINVAL, -EINVAL, -EIO, -ETIMEDOUT, 0};
    struct net_device br = {0};
    for (int up = 0; up <= 1; up++) {
        u8 original = up ? BR_STATE_FORWARDING : BR_STATE_DISABLED;
        for (stage = JOIN_ERROR; stage <= SUCCESS; stage++) {
            struct dsa_port dp = {.stp_state = original};
            leaves = flushed = resets = 0;
            assert(join(&dp, &br) == expected[stage]);
            assert(leaves == (stage != JOIN_ERROR && stage != SUCCESS));
            assert(resets == (stage == FILTER_ERROR || stage == AGEING_ERROR));
            if (stage == SUCCESS) {
                assert(dp.bridged && dp.learning && dp.filtering);
                assert(dp.stp_state == BR_STATE_DISABLED);
            } else {
                assert(!dp.bridged && !dp.learning && !dp.filtering);
                assert(dp.stp_state == original);
            }
        }
    }
}
