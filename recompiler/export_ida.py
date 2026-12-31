"""Optional index refresh from the IDA Python console. Read-only database access."""
import idautils,idc,ida_kernwin,json,ida_auto
ida_auto.auto_wait()
out=ida_kernwin.ask_file(True,'functions.json','Zapisz indeks funkcji SWAT 3')
if out:
    with open(out,'w') as f:
        json.dump([[hex(x),idc.get_func_name(x)] for x in idautils.Functions()],f)
