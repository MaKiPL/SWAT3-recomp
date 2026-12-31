# Test misji na Apple Silicon

Użyj SWAT3-Misja.command z bieżącego katalogu wyników albo po starcie SWAT3.command zamknij ostrzeżenie o dźwięku, wybierz Mission → Standard, kliknij górny lewy punkt mapy (Devonshire), a następnie Active Duty. Automatyczny wariant używa przycisków gry dla profilu 800 × 600. Wczytywanie może zająć kilka minut. W oknie Metal widać licznik klatek wysyłanych do prezentacji. Pomiar nie obejmuje klienta RDP.

Kod znajduje się w katalogu menu. Do przebudowy bibliotek ARM64 służy sh build-display.sh. Testy można uruchomić przez ../.venv/bin/python -B -m unittest test_dd test_mission. Uruchomienie gry wymaga JIT. Klucz pozostaje w dotychczasowej konfiguracji. Pliki zapisywane przez grę są w pamięci do zamknięcia procesu.

Eksport IDA i kod WinMain z LLVM są nadal używane. Unicorn wykonuje główną pętlę i symulację x86. Direct3D 3 obsługuje podzbiór metod urządzenia, tekstury RGB565 i ARGB4444 oraz przekształcone wierzchołki 0x1C4. raster.c rysuje trójkąty na CPU w ARM64. Metal odpowiada za prezentację. SWAT_SLOW_D3D=1 przy bezpośrednim uruchomieniu run.py włącza poprzedni wariant obsługi wywołań przez Python.

Weryfikacja obejmuje wejście do jednej misji. Dźwięk, filmy, sieć, trwały zapis, pełne sterowanie oraz zgodność wszystkich efektów graficznych pozostają niepełne. Nie potwierdzono ukończenia misji.

Oryginalny plik SWATDATA/ConFiles/Pcontrol.con w Swatdata.res przypisuje ruch strzałkom. A przełącza kucanie, S ustawia pozycję stojącą, a R przeładowuje broń. Klawisze mają oryginalne znaczenie.

Wariant SWAT_ISOLATE=1 służy wyłącznie do testów ze skryptem nawigacji. Przez pierwsze 155 klatek testu 3D ignoruje zewnętrzne zdarzenia myszy i klawiatury skierowane do okna gry. Do uruchamiania interaktywnego używaj skrótów bez tej zmiennej. benchmark.py oblicza szybkość na podstawie znaczników czasu z work/mission.log. Mierzy klatki przekazane do prezentacji. Czasy cpu_raster obejmują jedynie wywołania funkcji triangles, bez przesyłania klatki do Metal.
