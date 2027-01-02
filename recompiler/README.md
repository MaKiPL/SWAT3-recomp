# SWAT 3 • eksperymentalna rekompilacja v5

Standardowy build uruchamia `sh play.sh "/ścieżka/do/SWAT3"` z katalogu głównego. Polecenia diagnostyczne poniżej wykonuj w katalogu `recompiler` z aktywnym środowiskiem Pythona:

    python batch.py /ścieżka/do/SWAT3/swat.exe
    python dependencies.py
    python test_fp.py /ścieżka/do/SWAT3/swat.exe
    python test_heap.py

test_fp.py uruchamia także test_batch.py. Unicorn wymaga JIT. Testować tylko dołączone scenariusze i właściwy EXE. Nie ma kontroli granic wszystkich dostępów do pamięci. Skrypty bazują na zapisanym indeksie IDA. Baza recompiler.db przechowuje pośredni IR. coverage.tsv podaje status symboli po rozwiązaniu zależności. dynamic.txt wymienia funkcje zależne od dynamicznej dyspozycji. priority.tsv symuluje dostępność całego celu wraz z zależnościami.

## ABI i zakres

Każdy symbol fADRES przyjmuje bufor pamięci gościa i oddzielny bufor 31 słów uint32. Pola 0–7 to EAX ECX EDX EBX ESP EBP ESI EDI. Dalej baza FS, adres zatrzymania, głębokość x87, słowo kontrolne (0x37f), osiem double w polach 12–27, bity warunkowe, rozmiar pamięci w bajtach, początek sterty wyrównany do 16. Początkowo wyzerować pozostałe pola i obszar sterty. W teście 8 MiB pamięci, ostatnie 512 KiB na stertę. Nie używać sterowników starszej wersji. Wynik 0 oznacza zatrzymanie. REP zakłada DF=0. Model FPU używa binary64 i nie zapewnia pełnej zgodności z x87.

## Zamienniki CRT

Trzy symbole w coverage.tsv oznaczone compiled prowadzą do runtime.c zamiast oryginalnego CRT. 0x62A8FC przydziela pamięć, 0x62A813 ją zwalnia (w PE wywołanie HeapFree przez IAT 0x65D16C), a 0x62ACF9 sygnalizuje żądanie zakończenia bez zamykania hosta ani wywołań atexit. Sterta jednowątkowa z podziałem i scalaniem bloków. Nie mieszać z Windows HeapAlloc lub oryginalnym realloc. Brak kompletnego środowiska Win32, obsługi wyjątków i integracji z Metal.

## Wyniki

3575 przetłumaczonych wpisów IDA i trzy zamienniki. Dwa dodatkowe symbole pilotażowe poza statystyką. 33 punkty wejścia po 1024 porównania z Unicorn oraz 66 inicjalizatorów. Osobno test nierozwiązanego celu i testy funkcjonalne sterty. Funkcja 0x460FA0 korzysta z 0x555A50 i 0x555AA0, a te z zamienników CRT. Porównanie całej implementacji alokatora z Windows nie było wykonywane.

## Mission N trace build

From the repository root, collect a single trace and build a candidate library:

```sh
SWAT_MISSION_TRACE=/absolute/path/mission-n.tsv sh play.sh /path/to/SWAT3 --benchmark
.venv/bin/python recompiler/trace_lift.py /path/to/SWAT3/swat.exe /absolute/path/mission-n.tsv /absolute/path/mission-n.dylib --entry 0x557a20
```

Tracing begins at the first displayed gameplay frame, before the measured
frame interval starts, and continues through shutdown. Set
`SWAT_MISSION_TRACE_LOAD=1` to include loading from the scripted mission
launch. Guest execution uses Unicorn during the collection window. The
existing Win32, audio, and rendering shims still service the game. The trace
records unique guest EIPs and source/target pairs. A saved trace is never
overwritten. The benchmark must complete before the trace is published.
Address-size and far-transfer variants the tracer cannot resolve are counted.

The builder starts from observed entries, including frames already active
when tracing begins. Use `--entry` to include an outer entry explicitly when
reusing a capture from before active frames were recorded. The builder follows direct calls recursively,
including calls on paths outside the recording. It also checks bounded MSVC
jump tables and uses observed indirect targets. It writes a JSON report beside
the candidate. An observed switch edge does not establish that all possible
targets were exercised. Dynamic dispatch misses remain possible. The report
distinguishes lifted functions from distinct observed instructions they cover.

The candidate uses one pointer slot per byte of guest text for constant-time
dispatch. Native calls share `CPUState`, including arithmetic EFLAGS, x87 slots, depth, TOP,
status, and control word. The current x87 representation uses binary64.
A dispatch miss runs the guest callee on a separate pooled Unicorn engine
mapped to the same memory. The bridge stops at the return EIP already on the
guest stack, validates stack cleanup and copies the resulting registers and
x87 state back before LLVM resumes. The stack-probe convention allows the
guest stack to grow across that return. A validated non-local return to the
suspended Unicorn caller unwinds the native frames. A fault or incompatible
return reports the guest target in `CPUState`. A switch case that falls back
to Unicorn keeps the native function's original guest return slot. Recognized
CRT, Win32 and raster calls can use the existing native shims directly.
Known imports with Python shims go straight to the host dispatcher.

Use the two launcher modes to compare the regular runtime with the candidate:

```sh
sh play.sh /path/to/SWAT3 --benchmark
sh play.sh /path/to/SWAT3 --benchmark-llvm /absolute/path/mission-n.dylib
```

The LLVM benchmark reads `lifted_entries` from the adjacent JSON report.
It installs single-address Unicorn code hooks at `entry_hooks`, which are
active from startup so the outer loop can enter LLVM before gameplay.
Reports without `entry_hooks` use the older gameplay block-hook path.
Entries served by the release bridge retain their release hooks. Candidate entries require an empty x87 stack,
TOP zero, and control word 0x037f at the Unicorn boundary. The
`profile trace_candidate` row reports entry count, native hits, skips, and
dispatch misses, in that order. `profile LLVM subroutines` reports the number
of pooled Unicorn calls during frames 5–150 and the per-frame average.
The interactive launcher uses the local point-hook build installed by
`sh setup.sh /path/to/SWAT3 --llvm-only /path/to/mission-n.tsv`.
`--release` selects the release runtime for interactive play.


### Default Windows and Linux LLVM build

`play.py` builds the current candidate from `current-llvm.json` and the local GOG executable. The recipe contains the roots and indirect targets required to reproduce the LLVM IR, including entry hooks. Execution samples and coverage counters stay in local trace files.

To refresh the recipe from a confirmed candidate trace, run:

```sh
.venv/bin/python recompiler/trace_lift.py /path/to/swat.exe /path/to/mission-n.tsv \
  /path/to/current.dylib --entry 0x557a20 --write-recipe recompiler/current-llvm.json
```

Pass the recipe in place of the trace with `--recipe` to build it directly. Compare the lifted and closed entries and the entry hooks before replacing the default recipe.
