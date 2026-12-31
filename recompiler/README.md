# SWAT 3 • eksperymentalna rekompilacja v5

Na Apple Silicon z Xcode i Pythonem 3.12 w katalogu batch-v5 na SSD:

    python3 -m venv .venv
    .venv/bin/python -m pip install -r requirements.txt
    .venv/bin/python batch.py ../../SWAT3/swat.exe
    .venv/bin/python dependencies.py
    .venv/bin/python test_fp.py ../../SWAT3/swat.exe
    .venv/bin/python test_heap.py

test_fp.py uruchamia także test_batch.py. Unicorn wymaga JIT. Testować tylko dołączone scenariusze i właściwy EXE. Nie ma kontroli granic wszystkich dostępów do pamięci. Skrypty bazują na zapisanym indeksie IDA. Baza recompiler.db przechowuje pośredni IR. coverage.tsv podaje status symboli po rozwiązaniu zależności. dynamic.txt wymienia funkcje zależne od dynamicznej dyspozycji. priority.tsv symuluje dostępność całego celu wraz z zależnościami.

## ABI i zakres

Każdy symbol fADRES przyjmuje bufor pamięci gościa i oddzielny bufor 31 słów uint32. Pola 0–7 to EAX ECX EDX EBX ESP EBP ESI EDI. Dalej baza FS, adres zatrzymania, głębokość x87, słowo kontrolne (0x37f), osiem double w polach 12–27, bity warunkowe, rozmiar pamięci w bajtach, początek sterty wyrównany do 16. Początkowo wyzerować pozostałe pola i obszar sterty. W teście 8 MiB pamięci, ostatnie 512 KiB na stertę. Nie używać sterowników starszej wersji. Wynik 0 oznacza zatrzymanie. REP zakłada DF=0. Model FPU używa binary64 i nie zapewnia pełnej zgodności z x87.

## Zamienniki CRT

Trzy symbole w coverage.tsv oznaczone compiled prowadzą do runtime.c zamiast oryginalnego CRT. 0x62A8FC przydziela pamięć, 0x62A813 ją zwalnia (w PE wywołanie HeapFree przez IAT 0x65D16C), a 0x62ACF9 sygnalizuje żądanie zakończenia bez zamykania hosta ani wywołań atexit. Sterta jednowątkowa z podziałem i scalaniem bloków. Nie mieszać z Windows HeapAlloc lub oryginalnym realloc. Brak kompletnego środowiska Win32, obsługi wyjątków i integracji z Metal.

## Wyniki

3575 przetłumaczonych wpisów IDA i trzy zamienniki. Dwa dodatkowe symbole pilotażowe poza statystyką. 33 punkty wejścia po 1024 porównania z Unicorn oraz 66 inicjalizatorów. Osobno test nierozwiązanego celu i testy funkcjonalne sterty. Funkcja 0x460FA0 korzysta z 0x555A50 i 0x555AA0, a te z zamienników CRT. Porównanie całej implementacji alokatora z Windows nie było wykonywane.
