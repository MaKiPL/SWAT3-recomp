# Pomiary wydajności

`sh play.sh "/ścieżka/do/SWAT3" --benchmark` odtwarza sekwencję wejścia w pierwszej misji. Pomiar obejmuje 145 odstępów między klatkami.

Domyślny benchmark pomija filmy i uruchamia misję N w kościele św. Dymitra. Pierwszy pełny przebieg dał 21,77 FPS średnio i 15,81 FPS w najwolniejszym ruchomym oknie pięciu klatek. Średnio na klatkę przypadły 1323 wywołania rysowania. Poniższa tabela dotyczy wcześniejszego scenariusza.

| Wariant | Średnia | Minimum w ruchomym oknie 5 klatek | P95 klatki | Najwolniejsza klatka |
| --- | ---: | ---: | ---: | ---: |
| Wariant roboczy, przebieg 1 | 37,67 FPS | 30,69 FPS | 32,56 ms | 55,36 ms |
| Wariant roboczy, przebieg 2 | 38,44 FPS | 31,92 FPS | 31,05 ms | 54,50 ms |
| Wydanie z SSD, pierwszy start | 37,49 FPS | 28,50 FPS | 32,20 ms | 55,72 ms |
| Wydanie z SSD, ponowny start | 37,83 FPS | 30,80 FPS | 32,54 ms | 52,90 ms |

Wersja referencyjna osiągała około 6,4 FPS. Można ją uruchomić przez `sh play.sh "/ścieżka/do/SWAT3" baseline`. Wyniki dotyczą pierwszej misji na testowym Macu. Część kodu nadal wykonuje Unicorn.

Najwolniejsze okna wydania obejmowały klatki 105–109. Wyniki w zakresie minimum 30 FPS zależą od przebiegu. Pierwszy test na kopii roboczej wydania dał 27,22 FPS średnio i minimum 19,02 FPS. Kontrolny test wcześniejszego wariantu na SSD w tej samej sesji dał 33,95 FPS średnio i minimum 22,45 FPS.
