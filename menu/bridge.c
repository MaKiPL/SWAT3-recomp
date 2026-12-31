#include <stdint.h>
typedef uint32_t U;
typedef U (*fn)(U);
static fn callback;
void bind_start(fn f){callback=f;}
U dispatch(U target,void *m,U *r){return callback(target);}
