# Jak używać Odwilży

## Strony Odwilży

Otwórz **Odwilż** w pasku bocznym. Ikona i strony zmieniają się z porą roku: ogrzewanie albo ochrona przed upałem.

![Strony Odwilży w sezonie ogrzewania i w sezonie ochrony, z opisem, co się na nich robi](../images/pl/panneau.svg)

Pora roku zmienia się sama. Odwilż przechodzi na ochronę po 5 dniach bez ogrzewania, jeśli grozi upał. Wraca do ogrzewania, gdy tylko któryś pokój jest ogrzewany. Możesz też wybrać porę roku na stronie **Ustawienia**. Samo ogrzewanie i rolety działają w obu przypadkach tak samo.

Przy pompie ciepła strona **Pompa ciepła** jest dostępna zawsze.

## Otwieraj okna w dobrym momencie

W okresie ochrony strona **Start** podaje najbliższą porę, w której otwarcie okien ochłodzi dom. Jeśli wybrano telefon, Odwilż wysyła:

- prognozę wieczorną, na początku o 21:00. Jeśli okna trzeba otworzyć wcześniej, przychodzi 30 minut przed porą otwarcia;
- powiadomienie we właściwej chwili, najpierw by otworzyć okna, potem by je zamknąć.

Już do 7 dni przed upałem radzi wietrzyć, jeśli dom zachowa ten chłód. Możesz to wyłączyć na stronie **Ustawienia**.

## Zwykły tydzień

Strona **Program**: wybierz strefę przyciskami u góry. Dotknij półgodzin, w których ma być ciepło, lub przesuń po nich palcem, a potem naciśnij **Zapisz**. Pomarańczowe pole to Komfort, reszta to Eko. **Anuluj** odrzuca zmiany. Za pierwszym razem użyj konta administratora Home Assistant.

Na początku dostajesz proponowany tydzień. Od wtorku do piątku dni powtarzają poniedziałek, a niedziela powtarza sobotę. Przy zmienionym dniu widać „zmieniono” i link „powtórz poniedziałek” (lub „powtórz sobotę”). Ten link przywraca program poniedziałku (lub soboty).

W strefie bez zapisanego tygodnia działa ochrona przed mrozem i pojawia się alert.

## Wyjątki

Pod siatką jest kalendarz na wszystko, co odbiega od zwykłego tygodnia. Integracja go odczytuje i nigdy w nim nie zapisuje.

![Na górze siatka, w środku kalendarz wyjątków, na dole wynik](../../custom_components/chauffage_predictif/schemas/pl/semaine.svg)

Utwórz wydarzenie, którego tytuł to tryb: Komfort, Eko, Nieobecność lub Ochrona przed mrozem.

- **Wakacje**: wydarzenie Nieobecność na cały czas wyjazdu.
- **Święto**: wydarzenie Komfort w wybranych godzinach. Podaj godzinę, o której ma być ciepło, a nie godzinę włączenia ogrzewania.
- Kilka stref: tytuł zaczyna się od kodu strefy, na przykład „Dzień - Nieobecność”.

Nieobecność i Ochrona przed mrozem mają pierwszeństwo przed siatką. Gdy zapisano oba tryby naraz, obowiązuje niższa temperatura zadana. Nierozpoznany tytuł jest pomijany i zgłaszany jeden raz.

Jeśli używasz kalendarza internetowego (iCloud, Google, CalDAV), dodaj lub zmień wydarzenie w aplikacji Kalendarz w telefonie.

## Ustaw temperatury

Strona **Program**, na dole: Komfort, Eko, Nieobecność, Ochrona przed mrozem. Na stronie **Ustawienia** są **Całe ogrzewanie** (wyłącza wszystko), **Rzeczywiste sterowanie** i **Uczenie się**, a dalej ustawienia szczegółowe: **Minimalny czas cyklu**, **Otwarte okno: spadek temperatury**, **Otwarte okno: czas spadku** i **Oczekiwanie na słońce**.

Przy pompie ciepła temperatury klimatyzacji ustawiasz na stronie **Pompa ciepła**.

## Funkcje opcjonalne

Strona **Ustawienia**, przycisk **Funkcje**: każda funkcja ma kartę, która mówi, do czego służy i co jest potrzebne. Naciśnij **Włącz**, **Zapisz wybory** lub **Wyłącz**. Integracja przeładowuje się w kilka sekund, bez ponownego uruchamiania Home Assistant. Po wyłączeniu funkcji to, czego się nauczyła, pozostaje zapisane. Te funkcje może zmieniać tylko administrator.

- **Klimatyzacja** (pompa ciepła): zobacz [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md).
- **Rolety**: zobacz [SHUTTERS.md](SHUTTERS.md).
- **Obecność** oraz **Ograniczanie mocy** grzejników elektrycznych: zobacz [PRESENCE.md](PRESENCE.md), razem z tymczasowym Komfortem.
- **Wilgotność**: wykrywa prysznic i obecność w nocy w pokojach z czujnikiem wilgotności.
- **Monitorowanie baterii i sygnału**: ostrzega, zanim urządzenie przestanie działać. Po wymianie baterii naciśnij przycisk urządzenia na stronie **Baterie i sygnał**.
- **Próby podczas nieobecności**: krótkie próby ogrzewania, gdy dom jest pusty, w granicach budżetu godzin.
- **Termometr zewnętrzny** i **Powiadomienia**.

> **Ogrzewanie wodne**
>
> **Monitorowanie gazu**: zużycie i koszt na dzień, tydzień i miesiąc, bez abonamentu. Odczyty GRDF pojawiają się 2 do 3 dni później.

## Alerty i co robić

Karta **Powiadomienia** na stronie **Ustawienia** służy do ustawiania wiadomości na telefonie. Każda jest wyłączona, zwykła lub pilna. Pilne powiadomienie wyświetla się nawet w trybie skupienia (iPhone). Każdy rodzaj ma stan „Włączone” (o każdej porze) lub „Ograniczone” (wyłączone w wyświetlonych godzinach). Pilne mogą wtedy przychodzić jako zwykłe. Awaria zgłoszona w tych godzinach trafia na telefon później.

Alerty pojawiają się w **Ustawienia, Naprawy**.

| Alert | Co zrobić |
|---|---|
| Nie wybrano kalendarza albo kalendarz już nie istnieje | Wybierz kalendarz w alercie. |
| Twój kalendarz już nie odpowiada | Nic: alert zniknie, gdy kalendarz odpowie. Ogrzewanie działa tylko według siatki. |
| Pokój nie należy do żadnej strefy | Przypisz go do strefy. |
| Ustawienie jest niższe niż zalecane | Podnieś je na stronie **Ustawienia** albo zignoruj: nie blokuje to działania. |
| Uczenie się jest wstrzymane od zbyt dawna | Naciśnij **Wznów**, gdy alert to zaproponuje. |
| Dużo poleceń radiowych | Sprawdź baterie i sygnał na stronie **Baterie i sygnał**. |
| Obliczenia się zatrzymały | Przeładuj integrację na jej stronie. |
| Wymagane ponowne uruchomienie | Uruchom ponownie Home Assistant. |

> **Ogrzewanie wodne**
>
> | Alert | Co zrobić |
> |---|---|
> | Ogrzewanie zablokowane ze względów bezpieczeństwa | Sprawdź kocioł, zawory i termometry, potem **Odblokuj**. |
> | Ogrzewanie wstrzymane z ostrożności | Poczekaj: wznowi się samo. Po trzech niepowodzeniach z rzędu zablokuje się. |
> | Głowica nie przeszła próby | Powtórz próbę albo potwierdź na ekranie **Uruchomienie**. |
> | Przekaźnik nie przyjmuje awaryjnego wyłączania | **Wyłącz** tę funkcję albo zaktualizuj przekaźnik. |
> | Automatyzacja steruje kotłem lub głowicami | Wyłącz ją: działa wbrew integracji. |

> **Grzejniki elektryczne**
>
> | Alert | Co zrobić |
> |---|---|
> | Grzejnik nie przeszedł próby | Powtórz próbę albo potwierdź na ekranie **Uruchomienie**. |
> | Integracja już nie działa | Włącz ją ponownie w **Ustawienia, Urządzenia oraz usługi**. |
> | Odwilż wyłącza twoje grzejniki i już nimi nie steruje | **Rzeczywiste sterowanie** zostało właśnie wyłączone: uruchom inne ogrzewanie. |
> | Automatyzacja steruje przekaźnikiem grzejnika | Wyłącz ją: działa wbrew integracji. |

> **Pompa ciepła**
>
> | Alert | Co zrobić |
> |---|---|
> | Jednostka nie przeszła próby | Powtórz próbę albo potwierdź na ekranie **Uruchomienie**. |
> | Jednostka nie wykonuje poleceń albo jest niedostępna | Wypróbuj pilota, potem sprawdź Wi-Fi i połączenie. |
> | Harmonogram lub tryb wakacyjny producenta jest włączony | Wyłącz go w aplikacji producenta. |
> | Automatyzacja steruje jednostką pompy ciepła | Wyłącz ją: działa wbrew integracji. |
> | Dwie jednostki są ustawione w przeciwnych trybach | Ustaw je w tym samym trybie albo wyłącz jedną z nich. |
> | Klimatyzacja pracuje, a pokój się nie chłodzi | Zamknij okna i drzwi, wyłącz Econo i czujnik ruchu („inteligentne oko”). |
> | Przez ręczne ustawienie jednostki w pokoju jest zimno | **Oddaj sterowanie Odwilży**, strona **Pompa ciepła**. |
> | Osiągnięto dzienny limit poleceń | Nic: o północy wszystko wraca do normy. |
> | Odwilż już nie steruje twoimi jednostkami | Włącz integrację ponownie: jednostki zachowują ostatnie ustawienie. |

## Częste pytania

### Czy pokój trzyma temperaturę?

Strona **Pokoje**, **Ostatnie 24 godziny**: zwykła różnica i największe przekroczenie podczas Komfortu. Pierwsza godzina każdego Komfortu się nie liczy.

### Dlaczego pokój nie jest ogrzewany?

Strona **Pokoje**: powód podaje wiersz „Dlaczego?”.

### Awaria lub ręczna próba zafałszuje uczenie się

Włącz **Zakłócone pomiary** (strona **Ustawienia**). Wyłącz ten przełącznik dopiero wtedy, gdy ogrzewanie nie działa i nie włączy się w ciągu 2 najbliższych godzin.

### Jak zmierzyć kierunek okna?

Stań z telefonem twarzą do szyby i odczytaj kąt na kompasie.

![Róża wiatrów pomaga wybrać stronę, w którą zwrócona jest szyba](../../custom_components/chauffage_predictif/schemas/pl/orientation.svg)

### Jak dodać pokój lub okno?

Na stronie integracji: dodaj pokój albo wybierz **Skonfiguruj ponownie** przy istniejącym.

### Jak wrócić do symulacji?

Wyłącz **Rzeczywiste sterowanie**. Odwilż zatrzymuje ogrzewanie i nie wysyła już żadnych poleceń: uruchom ponownie dotychczasowe ogrzewanie, inaczej dom nie będzie ogrzewany. Przy pompie ciepła jednostki zachowują ostatnie ustawienie.

### Jak długo trwa nauka?

Integracja zaczyna od wartości średnich i z tygodnia na tydzień poprawia je dla każdego pokoju. Dokładny model działa dopiero po 7 dniach nauki.

### Czy mogę zachować pamięć poprzedniego systemu ogrzewania?

Tak: **Konfiguruj**, **Wyuczona pamięć**. Nic nie jest usuwane, stara pamięć trafia do archiwum.

### Czy potrzebne jest konto Claude?

Nie. Istnieje pomoc opcjonalna: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md).

Aby zrozumieć decyzje: [HOW_IT_WORKS.md](HOW_IT_WORKS.md).
