#include <stdint.h>
#include <string.h>
#include "../menu/unicorn_api.h"

enum { COMPARE_ENTRY = 0x6389e0, COPY_ENTRY = 0x62b850,
       LOCALE_SLOT = 0x741eb0, RETURN_STUB = 0x90140,
       WRITE_CHAR = 0x631fdb, WRITE_REPEAT = 0x632010, WRITE_STRING = 0x632041 };
static uint8_t *memory;
static uint32_t memory_size;
static int fast_format;
void enable_native_format(int active) { fast_format=active!=0; }

static uint32_t read32(uint32_t address) {
    uint32_t value;
    memcpy(&value, memory + address, sizeof value);
    return value;
}

static int span(uint32_t address, uint32_t count) {
    return address <= memory_size && count <= memory_size - address;
}

static unsigned ascii_lower(unsigned ch) {
    return ch >= 'A' && ch <= 'Z' ? ch + ('a' - 'A') : ch;
}

static int compare(uint32_t left, uint32_t right, uint32_t *result) {
    if (!span(LOCALE_SLOT, 4) || read32(LOCALE_SLOT)) return 0;
    if (!span(left,1) || !span(right,1)) return 0;
    uint32_t count=memory_size-left;
    if (count>memory_size-right) count=memory_size-right;
    if (count>4096) count=4096;
    for (unsigned i=0;i<count;++i) {
        unsigned a = ascii_lower(memory[left++]);
        unsigned b = ascii_lower(memory[right++]);
        if (a != b || !a) {
            *result = (a > b) - (a < b);
            return 1;
        }
    }
    return 0;
}

static int copy(uint32_t dest, uint32_t src, uint32_t count) {
    if (!count) return 1;
    if (!span(dest, count) || !span(src, count)) return 0;
    // The guest stack and arena contain data, outside the translated image.
    if (!(dest >= 0x800000 || (dest >= 0x200000 && dest + count <= 0x400000))) return 0;
    if (dest < src + count && src < dest + count) return 0;
    const uint8_t *nul = memchr(memory + src, 0, count);
    size_t bytes = nul ? (size_t)(nul - (memory + src)) : count;
    memcpy(memory + dest, memory + src, bytes);
    memset(memory + dest + bytes, 0, count - bytes);
    return 1;
}

static int overlaps(uint32_t a,uint32_t an,uint32_t b,uint32_t bn) {
    return (uint64_t)a+an>b && (uint64_t)b+bn>a;
}

static int write_buffered(uint32_t address,uint32_t sp,uint32_t *value) {
    int single=address==WRITE_CHAR;
    uint32_t arguments=single ? 16 : 20;
    if (sp<32 || !span(sp,arguments)) return 0;
    uint32_t input=read32(sp+4);
    int32_t count=single ? 1 : (int32_t)read32(sp+8);
    if (count<=0) { *value=(uint32_t)count; return 1; }
    uint32_t file=read32(sp+(single ? 8 : 12));
    uint32_t written=read32(sp+(single ? 12 : 16));
    if (!span(file,8) || !span(written,4)) return 0;
    uint32_t destination=read32(file), total=read32(written);
    int32_t free_space=(int32_t)read32(file+4);
    if (free_space<count || total>(uint32_t)(INT32_MAX-count) ||
        !span(destination,(uint32_t)count) ||
        overlaps(destination,count,file,8) || overlaps(destination,count,written,4) ||
        overlaps(file,8,written,4) ||
        overlaps(destination,count,sp-32,32+arguments) ||
        overlaps(file,8,sp-32,32+arguments) ||
        overlaps(written,4,sp-32,32+arguments)) return 0;
    if (address==WRITE_STRING) {
        if (!span(input,count) || overlaps(input,count,destination,count) ||
            overlaps(input,count,file,8) || overlaps(input,count,written,4) ||
            overlaps(input,count,sp-32,32)) return 0;
        memcpy(memory+destination,memory+input,count);
    } else {
        memset(memory+destination,input&255,count);
    }
    destination+=count;
    total+=count;
    free_space-=count;
    memcpy(memory+file,&destination,4);
    memcpy(memory+file+4,&free_space,4);
    memcpy(memory+written,&total,4);
    *value=single ? written : 0;
    return 1;
}

int try_native_crt(uint32_t address,uint8_t *base,uint32_t size,uint32_t sp,uint32_t *value) {
    memory=base;
    memory_size=size;
    if (!span(sp,16)) return 0;
    if (fast_format && (address==WRITE_CHAR || address==WRITE_REPEAT || address==WRITE_STRING))
        return write_buffered(address,sp,value);
    uint32_t left=read32(sp+4),right=read32(sp+8);
    if (address==COMPARE_ENTRY) return compare(left,right,value);
    if (address!=COPY_ENTRY || !copy(left,right,read32(sp+12))) return 0;
    *value=left;
    return 1;
}

static void call(uc_engine *cpu,uint64_t address,uint32_t size,void *data) {
    uint32_t sp,result;
    if (uc_reg_read(cpu,UC_X86_REG_ESP,&sp) ||
        !try_native_crt((uint32_t)address,memory,memory_size,sp,&result)) return;
    uint32_t next=read32(sp);
    sp+=4;
    uc_reg_write(cpu,UC_X86_REG_EAX,&result);
    uc_reg_write(cpu,UC_X86_REG_ESP,&sp);
    uc_reg_write(cpu,UC_X86_REG_EIP,&next);
}
int attach_crt(uc_engine *cpu, uint8_t *buffer, uint32_t buffer_size) {
    if (buffer_size <= RETURN_STUB) return UC_ERR_ARG;
    memory = buffer;
    memory_size = buffer_size;
    uc_hook cmp_hook, copy_hook;
    uc_err status = uc_hook_add(cpu, &cmp_hook, UC_HOOK_CODE, call, NULL,
                         COMPARE_ENTRY, COMPARE_ENTRY);
    if (status) return status;
    status = uc_hook_add(cpu, &copy_hook, UC_HOOK_CODE, call, NULL,
                         COPY_ENTRY, COPY_ENTRY);
    if (status) { uc_hook_del(cpu,cmp_hook); return status; }
    if (fast_format) {
        uint32_t entries[]={WRITE_CHAR,WRITE_REPEAT,WRITE_STRING};
        for (unsigned i=0;i<sizeof(entries)/sizeof(*entries);i++) {
            uc_hook hook;
            status=uc_hook_add(cpu,&hook,UC_HOOK_CODE,call,NULL,entries[i],entries[i]);
            if (status) return status;
        }
    }
    return UC_ERR_OK;
}
