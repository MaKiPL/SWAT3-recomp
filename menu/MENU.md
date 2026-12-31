# SWAT 3 na Apple Silicon

Stan po PRZEKAZANIE.md z 30 grudnia 2026

W katalogu menu uruchom

    ../.venv/bin/python -Bu run.py /path/to/SWAT3 --local

Dysk z grą musi być podłączony. Wymagany jest JIT Unicorn. Uruchomienie zajmuje około minuty. Kliknij OK przy informacji o braku karty dźwiękowej. Wybierz Mission, aby wyświetlić Standard i Custom. Zamknięcie okna wysyła WM_QUIT. Logi diagnostyczne włącza --trace. Nie publikuj plików lokalnej konfiguracji ani logów.

Bibliotekę ekranu można przebudować w tym samym katalogu.

    clang -dynamiclib -fobjc-arc -O2 display.m -framework AppKit -framework Metal -framework QuartzCore -o display.dylib

## Test regresji

Poniższe zmienne są opcjonalne. Bez nich program pobiera zdarzenia AppKit. Test wstawia komunikaty do tej samej kolejki. Nie weryfikuje sprzętowej myszy.

    export SWAT_CAPTURE=1
    export SWAT_TEST_EVENTS='35,512,400,360 41,513,400,360 45,514,400,360 100,512,349,201 125,513,349,201 130,514,349,201'

W work/menu-frames klatka 120 pokazała podświetlone Mission, a 300 otwarte Standard i Custom. Później w tej próbie przy tworzeniu kolejnych powierzchni wystąpił AssertionError. Zmieniono limit 2048 pikseli na sprawdzanie rozmiaru według dostępnej pamięci i limitu wymiarów 65535. Dokładna przyczyna błędu wymaga potwierdzenia.

## Architektura

LLVM ARM64 uruchamia WinMain. Pętla 0x557A20 i procedura okna 0x557F80 używają oryginalnego x86 w Unicorn. Funkcja 0x62A48F inicjalizuje tablicę konwersji CRT. Domyślna ścieżka archiwów zawiera katalog bieżący. DirectDraw RGB565 trafia przez display.m do Metal. movie.py zastępuje fragment DirectShow końcem strumienia bez dekodowania. Brak dźwięku, obsługa wątków i wejścia pozostaje niepełna. Nie potwierdzono rozgrywki. Nie uruchamiaj testu przez stary session.py z krótkim limitem czasu.
