# Skąd te wybory

Każdy wybór w jednym lub dwóch zdaniach: co robi integracja i dlaczego.

## Sprzęt i sterowanie

Pierwsze cztery punkty dotyczą ogrzewania wodnego.

- **Osobne termometry w pokojach, nigdy pomiar z głowic.** Głowica zamontowana na gorącej rurze mierzy ciepło rury, a nie pokoju.
- **Głowice całkiem otwarte lub całkiem zamknięte (30 °C otwarta, 5 °C zamknięta).** Tylko Odwilż decyduje, kiedy grzać. Wewnętrzna regulacja głowicy działałaby wbrew niej.
- **Przekaźnik zamiast automatyki kotła.** Decyduje jeden system, który zna dom. Dwie regulacje przeczyłyby sobie nawzajem.
- **Przekaźnik nigdy się nie włącza bez potwierdzonego otwarcia głowicy.** Pompa obiegowa, która pracuje przy zamkniętych zaworach, się zużywa. Przy wyłączaniu najpierw wyłącza się przekaźnik.
- **Potwierdzony stan, a nie wyświetlana temperatura zadana.** Zgubione polecenie widać tylko po rzeczywistym stanie urządzenia.
- **Wewnętrzny timer przekaźnika (opcjonalnie).** Jeśli Home Assistant się zawiesi, przekaźnik wyłącza się sam i nie zostawia włączonego ogrzewania.
- **Domyślnie symulacja.** Przez kilka dni czytasz decyzje, zanim pozwolisz integracji sterować.

## Kalendarz i wstępne nagrzewanie

- **Siatka na tydzień, kalendarz na wyjątki.** Tydzień ustawiasz jednym palcem na telefonie. Wyjątki pozostają w kalendarzu, którego już używasz i którego integracja nigdy nie zmienia.
- **Pierwszeństwo.** Komfort wygrywa z Eko. Nieobecność i Ochrona przed mrozem mają pierwszeństwo przed oboma, a z tych dwóch obowiązuje niższa temperatura zadana: to najoszczędniejsze i najmniej zaskakujące rozwiązanie.
- **Wstępne nagrzewanie = różnica / (szybkość + słońce) + opóźnienie.** Każdy składnik da się zmierzyć. Spodziewane słońce opóźnia włączenie, więc ogrzewanie nie grzeje na próżno.
- **Dopuszczalny brak ciepła o ustalonej godzinie.** Jeden stopień mniej albo godzina spóźnienia na początku Komfortu kosztuje mniej niż wstępne nagrzewanie z dużym wyprzedzeniem.
- **Wstępne nagrzewanie nie jest przerywane.** Pierwsza godzina grzania nie daje widocznego efektu: przerwane w tym czasie poszłoby na marne.
- **Wyłączenie przed końcem.** Resztę robi zgromadzone ciepło. Nic nie jest grzane na zapas.

## Uczenie się

- **Zmierzyć albo pominąć.** Zgadywane położenie rolety zafałszowuje obliczenia i nikt tego nie widzi. Lepiej nie zgadywać.
- **Powolne zapominanie i wykluczenia.** Zmieniają się pory roku, zmienia się też dom. Otwarte okno lub gotowanie zafałszowałoby straty ciepła.
- **Bezwładność cieplna używana od pierwszego pomiaru.** Czekanie na dziesięć cykli zmarnowałoby pierwsze dni. Połączenie z wartościami początkowymi od razu daje przydatny wynik.
- **Model się uczy, kod pozostaje bez zmian.** Jak pogoda, słońce i rolety wpływają na bezwładność domu, wynika z pomiarów.
- **Pominięte pomiary.** Wymiana baterii lub zakłócenie radiowe powoduje skok, który nie ma nic wspólnego z ciepłem.
- **Dwa zbiorniki.** Powietrze reaguje szybko, a podłoga lub grzejnik powoli. Model z jednym zbiornikiem myli się po wyłączeniu.
- **Przejęcie sterowania tylko wtedy, gdy model jest dokładniejszy.** Musi to udowodnić na wcześniejszych godzinach osiągnięcia temperatury. Oddaje sterowanie, gdy zaczyna działać gorzej.

## Słońce i pogoda

- **Oczekiwanie na słońce jest ograniczone.** Bez limitu pokój pozostałby zimny, gdyby niebo się zachmurzyło.
- **Położenie rolet jest odczytywane, nie zakładane.** Zamknięta roleta zatrzymuje prawie całe ciepło od słońca.
- **Drugie źródło danych o chmurach.** Same prognozy nasłonecznienia są zbyt optymistyczne.

## Awarie i bezpieczeństwo

- **Praca mimo częściowej awarii.** Pokój, w którym termometr nie odpowiada, przestaje być ogrzewany, a pozostałe działają dalej. Prognoza pogody zastępuje termometr zewnętrzny. Ostatni odczytany kalendarz pozostaje w pamięci.
- **Grzanie bez efektu liczone od najniższej temperatury.** Pokój, który na początku jeszcze trochę stygnie, nie jest uznawany za niepowodzenie.
- **Zabezpieczenie, które ostrzega, ale nie steruje.** Drugi regulator oznaczałby drugi ośrodek decyzji.

## Pompa ciepła

- **Decyduje pilot.** Osoba w pokoju wie, co czuje: różnica jednego stopnia jest akceptowana, a przy większej temperatura zadana wraca po 3 minutach.
- **Jeden tryb na jednostkę zewnętrzną.** Jedna jednostka nie może grzać, gdy druga chłodzi.
- **Integracja nigdy nie zakłada, że wietrzysz.** Nikt nie wietrzy na pewno, także gdy pracuje klimatyzacja.

## Pokoje i oprogramowanie

- **Pokoje połączone.** Włączanie kotła dla małego pokoju kosztuje więcej, niż daje.
- **Doba gazowa od 6:00 do 6:00.** GRDF odczytuje zużycie od 6:00 do 6:00. Liczenie od północy do północy dawałoby fałszywe różnice.
- **Natywna integracja zamiast skryptów.** Można ją zainstalować bez wiedzy technicznej i bez edytowania plików. Silnik to ten sam kod co w pierwotnej wersji: dowodzą tego odtworzone scenariusze.
- **Stałe zależne od typu ogrzewania.** Podłogówka i grzejnik różnią się 5 do 10 razy. Dzięki wartościom początkowym właściwego rzędu wielkości już pierwsze dni są udane.
