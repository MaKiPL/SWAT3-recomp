# Pomiary wydajności

`sh play.sh "/ścieżka/do/SWAT3" --benchmark` odtwarza sekwencję wejścia w pierwszej misji. Pomiar obejmuje 145 odstępów między klatkami.

## Rozruch i misja N po rekompilacji rozpakowywania

Pomiar od startu procesu gry, po przygotowaniu bibliotek. Benchmark pomija filmy. Czas do misji obejmuje automatyczną nawigację po menu i ładowanie poziomu.

| Wariant | Pierwsza klatka interfejsu | Pierwsza klatka misji | Średnia FPS w misji N |
| --- | ---: | ---: | ---: |
| Kontrola, wcześniejsze procedury i ZIP-y strumieniowane z SSD | 40,91 s | 76,90 s | 22,41 |
| Cztery nowe procedury ARM64 i ZIP-y w RAM-ie, przebieg 1 | 14,36 s | 42,67 s | 21,92 |
| Cztery nowe procedury ARM64 i ZIP-y w RAM-ie, przebieg 2 | 13,57 s | 41,77 s | 16,09 |
| Cztery nowe procedury ARM64 i ZIP-y strumieniowane z SSD | 12,18 s | 40,66 s | 19,93 |

Na tym zestawie gra otworzyła 18 archiwów, razem około 560 MiB skompresowanych danych. Przy rozgrzanej pamięci podręcznej systemu wcześniejszy odczyt całości do RAM-u kosztował około 1–2 s. Cztery procedury ARM64 obsługują rozpakowywanie oraz budowanie indeksów zasobów. Wyniki klatek różniły się między powtórzeniami, przy czasie rasteryzacji około 5,3–5,4 ms na klatkę. Szerszy zestaw nowych procedur osiągnął 4,00 FPS i wywołał 1,37 mln przejść z biblioteki ARM64 do hosta w oknie pomiarowym. Wydanie używa czterech procedur rozruchowych.

Pięć prób inicjalizacji Metal dało medianę około 53 ms zarówno ze świeżo wczytanym archiwum pipeline’u, jak i z wyłączonym archiwum. Utworzenie archiwum przy pierwszym uruchomieniu zajęło 92 ms łącznie z inicjalizacją. Cache można włączyć przez `SWAT_METAL_CACHE=1`.

## Koszt wyższej rozdzielczości 3D

Odtworzyłem cztery rzeczywiste paczki Metal z misji N, zawierające od 4536 do 5704 trójkątów. Współrzędne tej samej geometrii przeskalowałem do każdej powierzchni. Tabela podaje zakres median kosztu paczki z kaflami 8×8. Pomiar obejmuje podział na kafle, transfery i wykonanie na GPU. Pełna klatka gry obejmuje także pracę CPU, interfejs i prezentację.

| Powierzchnia 3D | Koszt paczki |
| --- | ---: |
| 640×480 | 2,0–3,9 ms |
| 960×720 (4:3) | 4,2–6,2 ms |
| 1280×720 | 5,2–7,9 ms |
| 1440×1080 (4:3) | 7,6–8,7 ms |
| 1920×1080 | 9,8–11,0 ms |
| 1920×1440 (4:3) | 12,9–13,9 ms |

Pełny przebieg misji N z natywnym panoramowaniem dźwięku dał 22,75 FPS, średnio 44,0 ms na klatkę, w tym 5,3 ms rasteryzacji. W próbach panning jednej porcji PCM kosztował średnio 5,4 µs w C i 68–110 µs w Pythonie. Test bitowy objął wszystkie wartości próbek 16-bitowych w obu kanałach. Wpływ na FPS pozostaje mniejszy od obserwowanej zmienności między przebiegami.

Po udostępnieniu trybów w grze benchmark misji N przez zwykły launcher zakończył się wynikiem 18,54 FPS w 1280×720. W dwóch wcześniejszych próbach w 1280×720 odnotowałem 12,68 i 15,18 FPS. Próbny tryb 1920×1080 dał 12,07 FPS. Gra renderowała scenę na powierzchniach o wymiarach wybranego trybu.

## Partie rekompilacji w misji N w 720p

| Wariant | Średnia FPS |
| --- | ---: |
| Aktualny zestaw, poprzedni pomiar referencyjny | 18,54 |
| Ranking 800, zależności dostępne w bibliotece ARM64 | 17,33 |
| Ranking 800, dodatkowe wejścia tylko do grup o zamkniętym grafie wywołań | 18,61 |

Dwa buildy z rankingu 800 objęły po 940 funkcji. Wariant z zamkniętym grafem otrzymał 72 dodatkowe wejścia z Unicorna. Różnica FPS mieści się w zmienności przebiegów. We wcześniejszym teście z rankingiem 200 masowe włączenie wejść obniżyło wynik do 3,34 FPS, przy 1,45 mln przejść z biblioteki natywnej do hosta.

Pętla główna uruchomiona w LLVM doprowadziła grę do końca okna pomiarowego. Następna wersja przeniosła też funkcję aktualizacji sceny i ukończyła misję przy 5,85 FPS w trybie śledzenia brakujących adresów. W tych próbach większość nowych przejść wynikała z wywołań pośrednich, w tym dwóch krótkich przekierowań metod. Dalsze buildy testują statyczne tablice skoków, odzyskane destruktory i bezpośrednią dyspozycję między bibliotekami LLVM bez angażowania Pythona.

## Wcześniejsze pomiary

Domyślny benchmark pomija filmy i uruchamia misję N w kościele św. Dymitra. Pierwszy pełny przebieg dał 21,77 FPS średnio i 15,81 FPS w najwolniejszym ruchomym oknie pięciu klatek. Średnio na klatkę przypadły 1323 wywołania rysowania. Poniższa tabela dotyczy wcześniejszego scenariusza.

| Wariant | Średnia | Minimum w ruchomym oknie 5 klatek | P95 klatki | Najwolniejsza klatka |
| --- | ---: | ---: | ---: | ---: |
| Wariant roboczy, przebieg 1 | 37,67 FPS | 30,69 FPS | 32,56 ms | 55,36 ms |
| Wariant roboczy, przebieg 2 | 38,44 FPS | 31,92 FPS | 31,05 ms | 54,50 ms |
| Wydanie z SSD, pierwszy start | 37,49 FPS | 28,50 FPS | 32,20 ms | 55,72 ms |
| Wydanie z SSD, ponowny start | 37,83 FPS | 30,80 FPS | 32,54 ms | 52,90 ms |

Wersja referencyjna osiągała około 6,4 FPS. Można ją uruchomić przez `sh play.sh "/ścieżka/do/SWAT3" baseline`. Wyniki dotyczą pierwszej misji na testowym Macu. Część kodu nadal wykonuje Unicorn.

Najwolniejsze okna wydania obejmowały klatki 105–109. Wyniki w zakresie minimum 30 FPS zależą od przebiegu. Pierwszy test na kopii roboczej wydania dał 27,22 FPS średnio i minimum 19,02 FPS. Kontrolny test wcześniejszego wariantu na SSD w tej samej sesji dał 33,95 FPS średnio i minimum 22,45 FPS.


### Mission N z biblioteką LLVM zbudowaną ze śladu

W oknie od klatki 5 do 150 zwykły benchmark osiągnął 19,13 FPS (7,580 s),
a `--benchmark-llvm` 18,57 FPS (7,808 s). Różnica wyniosła −0,56 FPS (−2,9%).
Mediana czasu klatki wyniosła odpowiednio 52,9 i 52,1 ms, a 95. percentyl
78,3 i 90,9 ms. W przebiegu LLVM odnotowano 3 413 384 wejścia natywne,
422 806 pominięć na granicy x87 i zero nieznanych celów wywołań.

Powtórka uruchomiona przez `play.sh --benchmark-llvm` zakończyła się wynikiem
16,03 FPS. Odnotowano 3 806 563 wejścia natywne, 593 188 pominięć na granicy
x87 i 2 047 wznowień w Unicornie po braku celu w tablicy. Oba przebiegi
LLVM ukończyły misję testową z wynikiem niższym od 19,13 FPS.
