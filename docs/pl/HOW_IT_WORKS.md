# Jak zapadają decyzje

Ta strona jest dla ciekawych. Niczego tu nie trzeba ustawiać.

Integracja decyduje, kiedy włączyć ogrzewanie, aby osiągnąć żądaną temperaturę o żądanej godzinie i zużyć jak najmniej energii. Wszystko, co zależy od domu, pochodzi z konfiguracji podanej w kreatorze. Błędny wpis jest odrzucany z jasnym komunikatem albo zgłaszany w alertach Home Assistant.

> **Ogrzewanie wodne**
>
> Integracja steruje przekaźnikiem kotła i głowicami termostatycznymi, których używa jak zaworów. Gaz, kocioł i głowice dotyczą tylko tego typu.

> **Grzejniki elektryczne**
>
> Integracja steruje jednym przekaźnikiem na grzejnik. Nie ma ani kotła, ani głowic. Dla każdego przekaźnika tworzy termostat: wysoka temperatura zadana go włącza, a niska wyłącza. Przy pośredniej temperaturze zadanej przekaźnik kieruje się termometrem pokoju; bez pomiaru pozostaje wyłączony. Te termostaty reagują tylko wtedy, gdy włączone są **Rzeczywiste sterowanie** i **Całe ogrzewanie**, oraz podczas próby grzejników. W innych przypadkach odrzucają polecenia i pokazują stan przekaźnika.

> **Pompa ciepła powietrze-powietrze**
>
> Integracja oblicza, kiedy i do jakiej temperatury ogrzać każdy pokój, a potem zamienia to na polecenia dla jednostek, które same regulują swoją moc. Jednostki podłączone do tej samej jednostki zewnętrznej wszystkie grzeją albo wszystkie chłodzą. Pilot ma pierwszeństwo ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Testowano tylko w symulacji.

## Cztery role

| Rola | Co robi |
|---|---|
| Kalendarz | Odczytuje siatkę i wyjątki, podaje plan na najbliższe 48 godzin dla każdej strefy |
| Zbieranie danych | Co 5 minut zbiera prognozę, dane o słońcu i wilgotność |
| Uczenie się | Dopasowuje model cieplny każdego pokoju |
| Regulator | Za każdym razem decyduje: włączyć, wyłączyć, nagrzewać wstępnie |

Osobne zabezpieczenie ostrzega, ale nie steruje. Obliczenia są wykonywane jedno po drugim, w stałej kolejności, i nigdy nie blokują Home Assistant.

## Typ ogrzewania

Kreator pyta o typ ogrzewania. Od tego wyboru zależą wartości początkowe, a nie zasada działania. Od pierwszych cykli grzania model zastępuje je pomiarami.

- **Ogrzewanie podłogowe**: bardzo duża bezwładność. Temperatura rośnie o 0,3 do 0,5 °C na godzinę, a wylewka grzeje jeszcze po wyłączeniu. Wstępne nagrzewanie trwa wiele godzin.
- **Grzejniki**: szybka reakcja, opóźnienie od kilku minut do godziny, wzrost o 1 do 2 °C na godzinę. Grzejniki elektryczne są traktowane jak grzejniki wodne.

![Podłogówka reaguje po kilku godzinach, grzejnik w mniej niż godzinę](../../custom_components/chauffage_predictif/schemas/pl/emetteurs.svg)

## Temperatury zadane i kalendarz

Zwykły tydzień ustawiasz w siatce na stronie **Program**. Integracja zapisuje go we własnym lokalnym kalendarzu, który tworzy przy pierwszym zapisie. Kalendarz z twoimi wyjątkami tylko odczytuje, nigdy w nim nie zapisuje.

W każdej strefie obowiązują siatka i wyjątki, odczytywane razem. Komfort wygrywa z Eko. Nieobecność i Ochrona przed mrozem mają pierwszeństwo przed oboma; gdy zapisano oba te tryby naraz, obowiązuje niższa temperatura zadana. Nierozpoznane wydarzenia są pomijane. Jeśli odczyt kalendarza się nie uda, poprzedni plan obowiązuje najwyżej przez 24 godziny. Jeśli odpowiada tylko jeden z dwóch kalendarzy, jest nadal odczytywany i pojawia się alert.

Gdy w danej chwili nie ma żadnej temperatury zadanej, na przykład siatka nigdy nie została zapisana, działa ochrona przed mrozem i pojawia się alert.

![Siatka, kalendarz wyjątków i wynik](../../custom_components/chauffage_predictif/schemas/pl/semaine.svg)

## Wstępne nagrzewanie

Aby osiągnąć temperaturę Komfort o wyznaczonej godzinie, integracja oblicza:

    czas = różnica / (szybkość nagrzewania + spodziewane słońce) + opóźnienie reakcji

Szuka najkrótszego czasu, który wystarczy, aby zdążyć. Ogrzewanie nie włącza się ani za późno, ani niepotrzebnie wcześnie. Raz włączone grzanie trwa co najmniej tyle, ile wyuczone opóźnienie: jego pierwsza godzina nie daje jeszcze widocznego efektu.

Wstępne nagrzewanie dąży do temperatury zadanej minus tolerancja, domyślnie 0,5 °C. Większa tolerancja oszczędza energię, ale na początku Komfortu jest trochę chłodniej. Ustawisz ją w ustawieniach zaawansowanych w **Konfiguruj**.

Grzanie wyłącza się przed końcem Komfortu, z wyprzedzeniem równym wyuczonemu opóźnieniu: zgromadzone ciepło utrzymuje temperaturę zadaną do końca. Nic nie jest grzane na następny okres.

![Ogrzewanie włącza się przed godziną Komfort i wyłącza przed końcem](../../custom_components/chauffage_predictif/schemas/pl/prechauffe.svg)

## Słońce

Dla każdego pokoju integracja szacuje spodziewane słońce na 24 godziny. Bierze pod uwagę prognozę, zachmurzenie, okna i położenie rolet. Spodziewane słońce skraca nagrzewanie, więc opóźnia włączenie. Jeśli samo słońce doprowadzi pokój do temperatury zadanej w ciągu pół godziny, nic się nie włącza. Oczekiwanie jest ograniczone: jeśli pokój nie nagrzewa się zgodnie z przewidywaniami, ogrzewanie się włącza.

## Małe pokoje i pokoje połączone

W pokoju otwartym na inny dopuszczalna jest większa różnica, dopóki w tym drugim jest właściwa temperatura. Przekaźnik włącza się tylko wtedy, gdy co najmniej jeden pokój wymaga ogrzewania.

> **Ogrzewanie wodne**
>
> Z opcją „Mały pokój: nigdy nie włączaj kotła tylko dla niego” na przykład kuchnia jest ogrzewana razem z innym pokojem albo tuż przed jego obliczoną godziną włączenia.

## Uczenie się

Uczenie się dopasowuje parametry każdego pokoju, nigdy kod. Mierzy straty ciepła, ciepło wytwarzane w domu, zysk słoneczny przez szyby, szybkość nagrzewania i opóźnienie reakcji.

- Zapomina powoli: po około miesiącu pomiar liczy się już tylko w połowie.
- Pomija zafałszowane pomiary: otwarte okno, resztkowe ciepło, mała różnica między wnętrzem a zewnętrzem, szybko rosnąca wilgotność, skok po wymianie baterii.
- Uwzględnia bezwładność cieplną od pierwszego pomiaru, w połączeniu z wartościami początkowymi.
- Niczego nie zgaduje: nieznane położenie rolety jest pomijane.

Na czas awarii lub ręcznej próby przełącznik **Zakłócone pomiary** wstrzymuje uczenie się. Alert przypomina we właściwej chwili, aby je wznowić.

![Uczenie się wstrzymuje się w razie awarii lub ręcznej próby](../../custom_components/chauffage_predictif/schemas/pl/pause_apprentissage.svg)

### Model z dwoma zbiornikami

Każdy pokój ma też dokładny model, który oddziela powietrze, reagujące szybko, od podłogi lub grzejnika, które reagują powoli. Symuluje setki kombinacji mocy, stałej czasowej i opóźnienia. Każdą ocenia po tym, jak dobrze przewiduje następną temperaturę.

Przejmuje sterowanie od prostego modelu tylko wtedy, gdy:

- minęło 7 dni nauki (można ustawić od 1 do 60);
- przy trzech ostatnich godzinach osiągnięcia temperatury mediana błędu wynosi najwyżej 45 minut (20 dla grzejników) i jest mniejsza niż w prostym modelu.

Oddaje sterowanie, gdy zaczyna działać gorzej, a w obu przypadkach dostajesz powiadomienie. Decyduje tylko o godzinie włączenia, która różni się od prostego modelu najwyżej o 2 godziny (o 1 godzinę dla grzejników). Wyłączanie i zabezpieczenia pozostają w prostym modelu.

> **Ogrzewanie wodne**
>
> Jeśli głowice mają ustawienie korekty temperatury, integracja może się tej korekty nauczyć. Po każdym okresie Komfort porównuje temperaturę odczytaną przez głowicę z temperaturą termometru. Warunki są surowe: pokój ogrzewany przez 2 z 3 ostatnich dni, świeże pomiary, temperatura pokoju bliska zadanej, zamknięte okna. Już od 3 pomiarów wyuczona korekta zastępuje stałą. W trybie obserwacji i w symulacji nic nie jest wysyłane: wartość widać na stronie **Pokoje**.

## Wartości początkowe

Ustawienia liczbowe dostają przy tworzeniu zalecaną wartość. Przykłady: minimalny czas cyklu 15 minut, oczekiwanie na słońce 45 minut, budżet prób 6 godzin. Możesz wybrać niższą wartość, ale strona **Start** i alert, który niczego nie blokuje, o tym poinformują.

## Zabezpieczenia

- **Grzanie bez efektu**: jeśli strefa grzeje długo, a temperatura nie rośnie, integracja liczy to jako niepowodzenie. Po trzech niepowodzeniach ogrzewanie zostaje zablokowane i dostajesz powiadomienie. Wystarczający wzrost temperatury zeruje licznik.
- **Milczący termometr**: jeśli od 120 minut nie ma pomiaru, termometr jest uznawany za niedziałający. Uszkodzony termometr zewnętrzny zastępuje prognoza pogody.
- **Inny system ogrzewania**: jeśli naprawdę steruje, obserwacja i symulacja są nadal możliwe, ale nie da się włączyć rzeczywistego sterowania. Jeśli pojawi się ponownie, gdy działa rzeczywiste sterowanie, zostaje ono wyłączone i wyjaśnia to alert.
- **Zatrzymanie integracji**: gdy zostanie wyłączona, usunięta lub nie może się uruchomić podczas rzeczywistego sterowania, wyłącza przekaźniki i o tym informuje. Zwykłe przeładowanie niczego nie wyłącza. W symulacji niczego nie wyłącza: przekaźniki należą do twojego innego ogrzewania.
- **Polecenia radiowe**: wysyłane w odstępach, aby nie obciążać sieci Zigbee. Wyjątkiem jest wyłączenie przekaźnika, zawsze natychmiastowe.
- **Uruchomienie**: rzeczywiste sterowanie da się włączyć dopiero po ukończeniu całej listy. Próbę i 3 dni symulacji integracja sprawdza sama. Resztę trzeba zaznaczyć.

![Po kilku cyklach grzania bez efektu ogrzewanie się blokuje, dopóki nie naciśniesz „Odblokuj”](../../custom_components/chauffage_predictif/schemas/pl/chauffe_sans_effet.svg)

> **Ogrzewanie wodne**
>
> Przekaźnik nigdy się nie włącza, jeśli żadna głowica nie potwierdziła otwarcia. Integracja odczytuje rzeczywisty stan głowicy, wyświetlana temperatura zadana nie wystarcza. Przy wyłączaniu najpierw wyłącza się przekaźnik, a potem zamykają się głowice, aby pompa obiegowa nie pracowała przy zamkniętych zaworach. Podczas rzeczywistego sterowania przekaźnik włączony ręcznie bez żądania ogrzewania wyłącza się po 5 minutach; w symulacji dostajesz tylko powiadomienie. Gdy kończysz rzeczywiste sterowanie, przekaźnik zostaje wyłączony. Jeśli kocioł działa samodzielnie, każda głowica dostaje raz temperaturę Eko. Z awaryjnym wyłączaniem (opcjonalnie) przekaźnik wyłącza się sam, jeśli Home Assistant się zatrzyma.

> **Pompa ciepła powietrze-powietrze**
>
> Gdy w pokoju jest poniżej 8 °C, sterowana jednostka włącza ogrzewanie. Liczba poleceń na dzień jest ograniczona. Jeśli Home Assistant się zatrzyma, każda jednostka zachowuje ostatnie ustawienie.

> **Grzejniki elektryczne**
>
> Po uruchomieniu integracja nie wysyła żadnego polecenia: temperatura zadana dopasowuje się do rzeczywistego stanu przekaźnika. Jeśli integracja zostanie wyłączona podczas rzeczywistego sterowania, włączone przekaźniki zostają wyłączone. Gdy wyłączysz **Rzeczywiste sterowanie** lub **Całe ogrzewanie**, przekaźniki zostają wyłączone, a potem integracja już nimi nie steruje: może ich używać inne ogrzewanie.

## Funkcje opcjonalne

Każdą włączasz na stronie **Funkcje**. Wyłączenie funkcji usuwa tylko jej opcję: pamięć, odczyty i historia pozostają.

- **Obecność**: gdy ktoś jest na miejscu, jego strefa przechodzi na Komfort do 14:00 albo do wieczora ([PRESENCE.md](PRESENCE.md)). **Tymczasowy Komfort** robi to na żądanie.
- **Ograniczanie mocy** (grzejniki elektryczne): gdy dom pobiera za dużo prądu, najmniej zimne pokoje czekają.
- **Klimatyzacja** (pompa ciepła): działa według tej samej siatki; latem Komfort oznacza chłód.
- **Wilgotność**: wykrywa gotowanie, prysznic, wietrzenie i obecność, aby pominąć pomiary i nie grzać na próżno.
- **Rolety**: odczytywane, aby uwzględnić słońce, a sterowane, jeśli tego chcesz ([SHUTTERS.md](SHUTTERS.md)).
- **Baterie i sygnał**: śledzi napięcie, rozpoznaje typ baterii, uczy się, na ile naprawdę wystarcza, i ostrzega, zanim urządzenie przestanie działać. Ocenia też jakość sygnału Zigbee każdego urządzenia. RSSI: dobry od −65 dBm, poprawny od −75, słaby od −85. Bez RSSI, LQI: dobry od 150, poprawny od 100, słaby od 50.
- **Próby podczas nieobecności**: krótkie próby w trybie Komfort lub Eko, gdy w kalendarzu strefa ma Nieobecność, Ochronę przed mrozem albo brak wydarzenia. Nigdy podczas zaplanowanego Komfortu lub Eko. Najwyżej 6 godzin na próbę i 2 próby na strefę dziennie, w granicach budżetu godzin.

> **Ogrzewanie wodne**
>
> **Gaz**: odczytuje czujnik zużycia, aby obliczyć koszt. Doba gazowa zaczyna się o godzinie odczytu dostawcy. Stałe zużycie na ciepłą wodę jest odejmowane, aby pokazać samo ogrzewanie.

![Podczas nieobecności krótkie próby Komfort lub Eko, w granicach budżetu godzin](../../custom_components/chauffage_predictif/schemas/pl/essais_absence.svg)
