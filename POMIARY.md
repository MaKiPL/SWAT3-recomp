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
