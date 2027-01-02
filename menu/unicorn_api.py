"""Bind native modules to the same Unicorn library as the Python wheel."""
import ctypes as C

from unicorn.unicorn_py3.unicorn import uclib


def bind_unicorn(module):
    names = ("uc_reg_read", "uc_reg_write", "uc_reg_read_batch", "uc_reg_write_batch",
             "uc_emu_start", "uc_emu_stop", "uc_hook_add", "uc_hook_del")
    bind = module.bind_unicorn_api
    bind.argtypes = [C.c_void_p] * len(names)
    bind.restype = None
    bind(*(C.cast(getattr(uclib, name), C.c_void_p) for name in names))
