# Profil wydajności SWAT 3 na macOS ARM64

Punkt odniesienia to działająca wersja z dokumentu przekazania. Kod, biblioteki i pliki gry pozostały bez zmian. Warianty eksperymentalne i skrypty są w katalogu portu na SSD. Używają dotychczasowego środowiska Pythona i lokalnej konfiguracji wersji referencyjnej.

`sh benchmark-mission.sh baseline` mierzy port referencyjny. `sh benchmark-mission.sh registers` używa zbiorczego odczytu i zapisu ośmiu 32-bitowych rejestrów x86. `sh benchmark-mission.sh inline` obsługuje wywołania hosta wewnątrz tego samego przebiegu emulatora. `python3 benchmark-summary.py LOG` czyta prywatny log i wypisuje zbiorcze statystyki. Benchmark używa wejścia z przekazania, mierzy klatki 5–150, pomija zapisy zrzutów i zamyka własną sesję przez kolejkę gry.

| Wariant | Średnia FPS | Minimum z okien 5 klatek | Czas klatki | Rysowania na klatkę |
|---|---:|---:|---:|---:|
| Kontrolny z profilerem | 6,01 | 3,72 | 166,51 ms | 1268 |
| Zbiorcza synchronizacja rejestrów | 8,11 | 5,44 | 123,25 ms | 1160 |
| Zbiorcza synchronizacja, z próbkowaniem stosu | 7,98 | 5,71 | 125,26 ms | 1182 |
| Zbiorcza synchronizacja i krótka obsługa DEV_40 | 6,40 | 3,39 | 156,20 ms | 1275 |
| Zbiorcza synchronizacja i wirtualny TLB | 5,79 | 3,89 | 172,84 ms | 972 |
| Zbiorcza synchronizacja i dwa adaptery CRT | 8,04 | 5,70 | 124,44 ms | 1190 |
| Zbiorcza synchronizacja i pojedyncza funkcja LLVM przez mostek C | 7,75 | 5,38 | 128,98 ms | 1216 |
| Pętla LLVM, `-O2` i poprawione powroty | 5,94 | 4,53 | 168,29 ms | 1238 |
| Wywołania hosta z hooka Unicorn | 8,63 | 6,06 | 115,85 ms | 1135 |
| Wywołania hosta z hooka Unicorn i rasteryzacja Metal | 10,27 | 6,64 | 97,39 ms | 872 |
| Metal i siedem funkcji ARM64 bez wywołań potomnych | 11,86 | 6,80 | 84,30 ms | 459 |
| Wywołania hosta z hooka Unicorn i próbny SIMD NEON | 5,34 | 3,46 | 187,20 ms | 1308 |

Wszystkie przebiegi w tabeli zakończyły się normalnym powrotem z WinMain. Różnice liczby rysowań ograniczają porównywalność pełnych przebiegów. W klatkach 5–30 kontrola i wariant rejestrów wykonały odpowiednio 602 i 603 rysowania na klatkę przy 5,96 i 7,25 FPS.

W wariancie kontrolnym `emu_start` zajmował 120,90 ms na klatkę, w tym 24,40 ms rasteryzacji. Prezentacja Metal zajmowała 0,42 ms. Próbki stosu pokazały koszt kontroli wyjścia JIT, zapisu pamięci, wyszukiwania bloków i instrukcji x87. Zmiana DEV_40 obniżyła liczbę wywołań emulatora z 1590 do 1323 na klatkę. Czas odcinków emulacji wzrósł, a koszt przesunął się pod inne adresy wejściowe.

Rejestry zsynchronizowano bezpośrednio przez C API Unicorn ze współdzielonym buforem. Lokalny test odczytu i zapisu ośmiu rejestrów dał 20,27 µs przed zmianą i 1,41 µs po zmianie. Wariant zależy od interfejsu wiązania Unicorn 2.1.4.

Diagnostyka bloków ujawniła częste wywołania funkcji __strcmpi i _strncpy. Adaptery ARM64 przeszły 1024 porównania różnicowe na danych syntetycznych. W misji wynik całego wariantu pozostał w zakresie pomiarów zbiorczej synchronizacji. Kod i skrypt kompilacji są w katalogu perf-register-batch.

Pętla LLVM wymagała sprawdzania poziomu stosu przy zagnieżdżonych powrotach. Osobną regułę obejmuje procedura CRT rezerwująca miejsce pod stosem. Wariant `llvm-stack-o2` używa osobnej biblioteki ARM64 i jawnego fallbacku dla punktu wejścia potwierdzonego w IDA. Przeszedł etap misji i zamknął się poprawnie. Wariant kontrolny nadal kieruje pętlę do Unicorn.

`block-time` mierzy czas między wejściami do bloków gościa. 24 najwyżej sklasyfikowane bloki łącznie odpowiadały za około 15,8 ms na klatkę w próbie diagnostycznej. Próba zawiera narzut instrumentacji. Testy syntetyczne osobnej kopii liftera sprawdziły 32 przypadki x87 i sześć przypadków warunku zera po operacji 8-bitowej. Rozszerzenia liftera nie zostały wdrożone do działającego portu.

W wariancie `inline` wywołania API wciąż przechodzą przez istniejący kod Pythona. Hook ustawia kontynuację bez wyjścia i kolejnego wywołania `emu_start`. Syntetyczne wywołanie API oraz pełny przebieg misji zakończyły się poprawnie. W pierwszych klatkach 5–30 wykonał 602 rysowania na klatkę i osiągnął 7,39 FPS. Profiler nie rozlicza czasu `emu_start` według adresów w tym wariancie, ponieważ pojedynczy przebieg obejmuje wiele klatek. Zmiany nie zostały wdrożone do pierwotnego skrótu gry.

`metal` wykonuje rasteryzację kafelkową na GPU i synchronizuje wynik z buforem DirectDraw. W pełnym przebiegu rasteryzacja z przygotowaniem partii zajęła 7,87 ms na klatkę. Instrumentowany wariant NEON liczył raster 18,32 ms na klatkę, ale miał gorszy wynik całej misji. W teście naprzemiennym z nieruchomą kamerą dwa odcinki Metal zajęły 8,84 i 8,09 ms rasteryzacji, a dwa odcinki CPU 22,17 i 21,96 ms. Pełne przebiegi miały różną liczbę wywołań rysowania.

W audycie jednej partii na 307 200 pikseli różniło się 6005 wyników koloru, najwyżej o jednostkę kanału RGB565. Głębokość nie różniła się o więcej niż 0,000001. Osiem scen syntetycznych potwierdziło działanie shadera i koszt 1,68–3,11 ms wobec 5,31–9,80 ms dla CPU. To test warstwy renderowania. Nie obejmował jeszcze wizualnej diagnozy ścian.

Ponowne profilowanie bloków od pierwszego generowania JIT dało około 93 ms na klatkę przypisanych do obszarów x86 w próbie diagnostycznej. Dwa najdroższe obszary, `0x580ac0` i `0x5794c0`, łącznie odpowiadały za około 24 ms. Rozszerzenia liftera objęły flagi całkowitoliczbowe, mnożenie szerokie oraz operacje x87. Zestaw testowy LLVM obejmuje 60 prób x87 i 32 próby flag oraz mnożenia. Warianty LLVM z mostkiem do rasteryzatora pozostają opcjonalne. Najpierw należy potwierdzić, ile z nich faktycznie wywołano i czy misja zamknęła się poprawnie.

`metal-native-leaves` przeszedł pełny przebieg z siedmioma aktywnymi funkcjami ARM64. W obciążeniu klatek 5–30 o niemal tej samej liczbie rysowań sam Metal osiągnął 8,19 FPS przy 606 rysowaniach na klatkę, a Metal z ARM64 8,31 FPS przy 604. Wyższa średnia z całego przebiegu jest częściowo związana z różnicą liczby rysowań. W naprzemiennym teście w nieruchomej scenie wyniki wyniosły 8,92 i 11,33 FPS dla ARM64 oraz 9,09 i 10,89 FPS dla x86. Nie potwierdzono powtarzalnego zysku z samych siedmiu funkcji.

Szeroki wariant LLVM i Metal bez puli wykonał ponad 110 tys. przejść do funkcji ARM64 i zamknął się poprawnie, ale osiągnął tylko 1,12 FPS. Pula ograniczyła tworzenie CPU do trzech instancji przy ponad 230 tys. wywołań emulatora. Bieg puli przed poprawką zwrotów przeszedł klatki pomiarowe ze średnią około 6,85 FPS i zakończył się błędem po pomiarze. Błąd spowodowany ponownym użyciem aktywnego bloku przy adresie powrotu odtworzono syntetycznie. Wersja z kontrolą poziomu stosu i unieważnieniem bloku po instalacji hooka przeszła test syntetyczny i czeka na pełny benchmark.

Powtarzanie: `sh benchmark-mission.sh metal`, `sh benchmark-mission.sh metal-native-leaves` lub `SWAT_NATIVE_PAIRED=1 sh benchmark-mission.sh metal-native-leaves`. Tryb naprzemienny wypisuje punkty przełączenia, które odczytuje `metal-raster/paired-summary.py`. Kompilację shadera wykonuje Metal podczas uruchomienia.

Cel pozostaje otwarty. Stabilne 30 FPS oznacza około 33,3 ms na klatkę. Analiza tekstur ścian nastąpi po osiągnięciu wydajności.
