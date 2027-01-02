"""Install missing host dependencies for the SDL launcher."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys


def command_available(name):
    return shutil.which(name) is not None


def linux_dependencies():
    tools = (os.getenv("SWAT3_CLANG", "clang"), "pkg-config", "ffmpeg", "ffprobe")
    has_venv = os.getenv("SWAT3_PYTHON") or importlib.util.find_spec("ensurepip")
    fonts = linux_fonts()
    if (all(map(command_available, tools)) and has_venv
            and (os.getenv("SWAT3_FONT") or any(font.is_file() for font in fonts))
            and subprocess.call(["pkg-config", "--exists", "sdl2", "freetype2"]) == 0):
        return
    sudo = [] if os.geteuid() == 0 else ["sudo"]
    print("Installing missing Linux build and runtime dependencies.", flush=True)
    if command_available("apt-get"):
        subprocess.run([*sudo, "apt-get", "update"], check=True)
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        venv = ["python3-venv" if sys.executable == "/usr/bin/python3" else f"python{version}-venv"] if not has_venv else []
        subprocess.run([*sudo, "apt-get", "install", "clang", "build-essential", "pkg-config",
                        "libsdl2-dev", "libfreetype-dev", "fonts-dejavu-core", "ffmpeg", *venv],
                       check=True)
    elif command_available("dnf"):
        subprocess.run([*sudo, "dnf", "install", "clang", "gcc-c++", "pkgconf-pkg-config",
                        "SDL2-devel", "freetype-devel", "dejavu-sans-fonts", "ffmpeg-free"],
                       check=True)
    elif command_available("pacman"):
        subprocess.run([*sudo, "pacman", "-S", "--needed", "clang", "base-devel",
                        "pkgconf", "sdl2-compat", "freetype2", "ttf-dejavu", "ffmpeg"], check=True)
    else:
        raise SystemExit("Install Clang, Python venv, pkg-config, SDL2 and FreeType development libraries, DejaVu Sans and FFmpeg for this Linux distribution.")


def linux_fonts():
    return [Path(path) for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
    )]


def winget_install(package, *extra):
    winget = shutil.which("winget")
    if not winget:
        raise SystemExit(f"Windows App Installer (winget) is required to install {package}.")
    subprocess.run([winget, "install", "--exact", "--id", package, "--source", "winget", *extra],
                   check=True)


def visual_studio(program_files_x86):
    vswhere = program_files_x86 / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        return None
    location = subprocess.check_output(
        [str(vswhere), "-latest", "-products", "*", "-requires",
         "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath",
         "-utf8"], encoding="utf-8").strip()
    return Path(location) if location else None


def windows_dependencies(state):
    program_files = Path(os.environ["ProgramFiles"])
    program_files_x86 = Path(os.environ.get("ProgramFiles(x86)", program_files))
    studio = visual_studio(program_files_x86)
    if studio is None:
        winget_install("Microsoft.VisualStudio.2022.BuildTools", "--override",
                       "--passive --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools "
                       "--includeRecommended --add Microsoft.VisualStudio.Component.VC.Llvm.Clang")
        studio = visual_studio(program_files_x86)
    if studio is None:
        raise SystemExit("Visual Studio C++ Build Tools installation did not complete.")
    cmd = os.environ.get("COMSPEC", "cmd.exe")
    output = subprocess.check_output(
        [cmd, "/d", "/u", "/c", "call vcvars64.bat >nul && set"],
        cwd=studio / "VC" / "Auxiliary" / "Build", encoding="utf-16-le")
    build_variables = {"PATH", "INCLUDE", "LIB", "LIBPATH", "VCTOOLSVERSION",
                       "VCTOOLSINSTALLDIR", "VCINSTALLDIR", "VSINSTALLDIR",
                       "WINDOWSSDKDIR", "WINDOWSSDKVERSION", "UCRTVERSION",
                       "UNIVERSALCRTSDKDIR", "VSCMD_ARG_HOST_ARCH", "VSCMD_ARG_TGT_ARCH"}
    for line in output.splitlines():
        name, _, value = line.partition("=")
        if name.upper() in build_variables:
            os.environ[name.upper()] = value

    if "SWAT3_CLANG" not in os.environ:
        packaged = program_files / "LLVM" / "bin" / "clang.exe"
        bundled = studio / "VC" / "Tools" / "Llvm" / "x64" / "bin" / "clang.exe"
        clang = shutil.which("clang") or next((str(p) for p in (bundled, packaged) if p.is_file()), None)
        if clang is None:
            winget_install("LLVM.LLVM")
            clang = str(packaged)
        os.environ["SWAT3_CLANG"] = clang

    vcpkg = Path(os.environ["VCPKG_ROOT"]).expanduser().resolve() if os.getenv("VCPKG_ROOT") else state / "vcpkg"
    installed = vcpkg / "installed" / "x64-windows"
    if not all((installed / "lib" / name).is_file() for name in ("SDL2.lib", "freetype.lib")):
        if not (vcpkg / "bootstrap-vcpkg.bat").is_file():
            if os.getenv("VCPKG_ROOT"):
                raise SystemExit(f"VCPKG_ROOT is not a vcpkg checkout: {vcpkg}")
            git = shutil.which("git") or str(program_files / "Git" / "cmd" / "git.exe")
            if not Path(git).is_file():
                winget_install("Git.Git")
            subprocess.run([git, "clone", "--depth", "1",
                            "https://github.com/microsoft/vcpkg.git", str(vcpkg)], check=True)
        if not (vcpkg / "vcpkg.exe").is_file():
            subprocess.run([cmd, "/d", "/c", "bootstrap-vcpkg.bat", "-disableMetrics"],
                           cwd=vcpkg, check=True)
        subprocess.run([str(vcpkg / "vcpkg.exe"), "install", "--classic",
                        "sdl2:x64-windows", "freetype:x64-windows"], cwd=vcpkg, check=True)
    os.environ["VCPKG_ROOT"] = str(vcpkg)

    links = [Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Links",
             program_files / "WinGet" / "Links"]
    os.environ["PATH"] += os.pathsep + os.pathsep.join(map(str, links))
    if not (command_available("ffmpeg") and command_available("ffprobe")):
        winget_install("Gyan.FFmpeg")
