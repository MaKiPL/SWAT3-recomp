#ifndef SWAT_UNICORN_API_H
#define SWAT_UNICORN_API_H

#include <unicorn/unicorn.h>

#ifdef SWAT_PORTABLE
static __typeof__(&uc_reg_read) api_uc_reg_read;
static __typeof__(&uc_reg_write) api_uc_reg_write;
static __typeof__(&uc_reg_read_batch) api_uc_reg_read_batch;
static __typeof__(&uc_reg_write_batch) api_uc_reg_write_batch;
static __typeof__(&uc_emu_start) api_uc_emu_start;
static __typeof__(&uc_emu_stop) api_uc_emu_stop;
static __typeof__(&uc_hook_add) api_uc_hook_add;
static __typeof__(&uc_hook_del) api_uc_hook_del;

#ifdef __cplusplus
extern "C"
#endif
void bind_unicorn_api(__typeof__(&uc_reg_read) reg_read,
                      __typeof__(&uc_reg_write) reg_write,
                      __typeof__(&uc_reg_read_batch) reg_read_batch,
                      __typeof__(&uc_reg_write_batch) reg_write_batch,
                      __typeof__(&uc_emu_start) emu_start,
                      __typeof__(&uc_emu_stop) emu_stop,
                      __typeof__(&uc_hook_add) hook_add,
                      __typeof__(&uc_hook_del) hook_del) {
    api_uc_reg_read = reg_read;
    api_uc_reg_write = reg_write;
    api_uc_reg_read_batch = reg_read_batch;
    api_uc_reg_write_batch = reg_write_batch;
    api_uc_emu_start = emu_start;
    api_uc_emu_stop = emu_stop;
    api_uc_hook_add = hook_add;
    api_uc_hook_del = hook_del;
}

#define uc_reg_read api_uc_reg_read
#define uc_reg_write api_uc_reg_write
#define uc_reg_read_batch api_uc_reg_read_batch
#define uc_reg_write_batch api_uc_reg_write_batch
#define uc_emu_start api_uc_emu_start
#define uc_emu_stop api_uc_emu_stop
#define uc_hook_add api_uc_hook_add
#define uc_hook_del api_uc_hook_del
#endif

#endif
