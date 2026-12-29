# Odwilż (Redoux) dla Home Assistant: inteligentne sterowanie ogrzewaniem pokój po pokoju i rolety przeciw upałom

[English](../../README.md) · [Français](../../README.fr.md) · [Deutsch](../de/README.md) · [Nederlands](../nl/README.md) · [Italiano](../it/README.md) · [Español](../es/README.md) · **Polski**

<img src="../../custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Dom: po stronie lata roleta zamknięta przed słońcem, po stronie zimy topniejący śnieg i oświetlone okno">

**Zimą właściwa temperatura o wybranej godzinie, latem dom chroniony przed przegrzaniem.**

Odwilż to wzrost temperatury w środku zimy. U ciebie przychodzi o wybranej godzinie.

Wskazujesz, kiedy ma być ciepło. Odwilż uczy się, jak każdy pokój się nagrzewa i stygnie, śledzi pogodę, a potem włącza ogrzewanie dokładnie w porę. Nie grzeje wcześniej, niż trzeba, z korzyścią dla planety i rachunków.

- **Wyprzedzanie.** Ogrzewanie włącza się wcześniej przy dużym mrozie, a później, gdy pomoże słońce. Wyłącza się przed końcem, gdy zgromadzone już ciepło wystarcza.
- **Uczenie się.** Dla każdego pokoju integracja mierzy szybkość nagrzewania, czas reakcji ogrzewania, straty zależne od temperatury na zewnątrz i nasłonecznienie. Zaczyna od wartości średnich, a z tygodnia na tydzień je poprawia.
- **Kalendarz.** Tydzień każdej strefy (Komfort lub Eko) ustawiasz w siatce godzinowej, a wyjątki, takie jak wakacje, w kalendarzu Home Assistant.
- **Rolety (opcjonalnie).** Integracja odczytuje ich położenie, aby wiedzieć, ile słońca wpada. Może też nimi sterować: otwieranie rano, zamykanie wieczorem. Gdy w pokoju miałoby być za gorąco, zamyka rolety, zanim nadejdzie słońce, i otwiera je, gdy słońce odejdzie.
- **Nadzór.** Każdy cykl grzania musi podnieść temperaturę. Jeśli tak nie jest, Odwilż wyłącza ogrzewanie i cię powiadamia.

Na początku integracja niczym nie steruje: obserwuje i zapisuje, co by zrobiła. Rzeczywiste sterowanie włączysz później, gdy uznasz jej decyzje za trafne.

**Nowości w wersji 0.5.0**

- **Siedem języków**: francuski, angielski, niemiecki, niderlandzki, włoski, hiszpański i polski.
- **Wietrzenie.** Latem wieczorna prognoza podaje, kiedy otworzyć okna i kiedy je zamknąć.
- **Strony według pory roku**: zimą ogrzewanie, latem ochrona przed upałem.

**Wersja beta.** Zanim powierzysz jej ogrzewanie, przejrzyj jej decyzje w symulacji.

![Od sprzętu do rzeczywistego sterowania w siedmiu etapach](../images/pl/parcours.svg)

## Który przewodnik przeczytać

Potrzebujesz Home Assistant 2026.12 lub nowszego, dongla Zigbee i termometru w każdym pokoju. Integrację instalujesz z Marketplace w Home Assistant i ustawiasz na ekranie, bez edytowania plików.

| Twoje ogrzewanie | Przewodnik |
|---|---|
| Ogrzewanie podłogowe lub grzejniki wodne, z kotłem | [GUIDE_WATER.md](GUIDE_WATER.md) |
| Grzejniki elektryczne | [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) |
| Pompa ciepła powietrze-powietrze (klimatyzatory split), testowana tylko w symulacji | [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md) |

Potem: [DAILY_USE.md](DAILY_USE.md) na co dzień, [SHUTTERS.md](SHUTTERS.md) o roletach, [PRESENCE.md](PRESENCE.md) o obecności i ograniczaniu mocy, [WATER_HARDWARE.md](WATER_HARDWARE.md) ze szczegółami o sprzęcie do ogrzewania wodnego, [HOW_IT_WORKS.md](HOW_IT_WORKS.md) i [WHY.md](WHY.md), jeśli chcesz zrozumieć, jak to działa.

## Instalacja

[![Otwórz to repozytorium w Marketplace swojego Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. W **Ustawienia, Marketplace** dodaj repozytorium z linku: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Zainstaluj „Warm Spell (Redoux)”, potem uruchom ponownie, jeśli Home Assistant o to poprosi.
3. Dodaj integrację w **Ustawienia, Urządzenia oraz usługi**.

## Bezpieczeństwo

Integracja steruje twoim ogrzewaniem. Komputer może się zawiesić, styki przekaźnika mogą się skleić, łączność radiowa może zaniknąć: zabezpieczenia instalacji muszą pozostać na miejscu i działać bez Home Assistant.

Zanim włączysz rzeczywiste sterowanie, przeczytaj część „Bezpieczeństwo” w swoim przewodniku i wykonaj próby: [ogrzewanie wodne](GUIDE_WATER.md#bezpieczeństwo), [grzejniki elektryczne](GUIDE_ELECTRIC.md#bezpieczeństwo) lub [pompa ciepła](GUIDE_HEAT_PUMP.md#bezpieczeństwo). Instalujesz i używasz tej integracji na własną odpowiedzialność, bez gwarancji.

## Pomoc Claude (opcjonalna)

Jeśli masz konto Claude, możesz dodać pomoc w rozwiązywaniu problemów i 30-dniowy monitoring, tylko do odczytu: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](../DIAGNOSTIC_1ER_MOIS.md) (po francusku). Ogrzewanie nigdy nie wymaga konta Claude.

## Częste pytania

**Jak mieć ciepło o wybranej godzinie i nie grzać za wcześnie?**
Odwilż mierzy, jak szybko nagrzewa się każdy pokój, odczytuje prognozę pogody i oblicza godzinę włączenia. Ty ustawiasz tylko godzinę, o której ma być ciepło.

**Czym to się różni od programowanego termostatu?**
Programowany termostat włącza ogrzewanie o stałej godzinie. Odwilż włącza je wcześniej przy dużym mrozie, a później, gdy pomoże słońce, i wyłącza przed końcem, jeśli zgromadzone ciepło wystarcza.

**Z jakim ogrzewaniem działa?**
Ogrzewanie podłogowe, grzejniki wodne, grzejniki elektryczne, pompa ciepła powietrze-powietrze.

**Czy można ją wypróbować bez ryzyka?**
Tak. Na początku Odwilż obserwuje i zapisuje, co by zrobiła. Niczym nie steruje bez twojej zgody.

**Czy potrzebne jest konto lub usługa w internecie?**
Nie. Wszystko jest obliczane u ciebie, w Home Assistant.

## Repozytorium

`custom_components/chauffage_predictif/`: integracja. `suivi/` i `outils/`: pomoc Claude i narzędzia. `tests/`, `tests_ha/`: testy. `docs/`: dokumentacja, w tym [metoda pracy](../METHODE.md) (po francusku).

## Licencja

[MIT](../../LICENSE): możesz swobodnie używać, zmieniać i udostępniać.
