"""Keep the existing no-op Direct3D device method inside the guest run."""
import d3d

original_setup = d3d.setup


def setup(write, imports):
    original_setup(write, imports)
    if not d3d.fast:
        return
    entry = 0x90100
    write(0x47100 + 4 * 40, entry)
    # mov eax, 0; ret 16. Match the existing stdcall adapter and preserve flags.
    write(entry, 0x000000B8)
    write(entry + 4, 0x0010C200)
    imports[entry] = "DEV_40"
