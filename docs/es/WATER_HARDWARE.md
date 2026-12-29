# Material de la calefacción de agua

No se impone ninguna marca: lo que cuenta son las funciones. Para los radiadores eléctricos, mira [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md).

## Lo que hace falta

Home Assistant 2026.12 o posterior, con una pasarela Zigbee: **ZHA** o **Zigbee2MQTT**. Los dispositivos ya deben estar añadidos, cada uno en su habitación (área).

### Para todos

- **Home Assistant** con un adaptador Zigbee (por ejemplo SONOFF ZBDongle-E).
- **Un termómetro por habitación**, colocado a unos 1,5 m de altura, lejos del sol directo, de las ventanas y de la calefacción.
- **Pilas**: elige, siempre que puedas, dispositivos con pilas AA o AAA.
- Ejemplos con pilas AAA: SONOFF SNZB-02B, SONOFF SNZB-02DR2.
- Podrás poner pilas recargables NiMH. Las pilas de botón (CR2032, CR2450, CR2477) no se recargan. Con recargables, algunos dispositivos avisan de pila baja demasiado pronto: la opción Seguimiento de las pilas lo sabe y lo tiene en cuenta.

### Calefacción de agua

- **Un cabezal termostático Zigbee por radiador de agua o por circuito de suelo radiante.**
- **Un relé para la caldera**, conectado en lugar del termostato de ambiente.
- Suelo radiante: un límite de temperatura de impulsión (unos 35 °C) y un termostato de seguridad del suelo radiante.
- Ejemplo de cabezal: SONOFF TRVZB (3 pilas AA).
- Si la entrada de termostato de tu caldera espera un contacto seco (sin tensión, lo más habitual): SONOFF MINI-ZBD (contacto seco, 12 a 48 V, 1 A).
- Si es de 230 V: SONOFF ZBMINIR2 (10 A, con neutro).
- El manual de la caldera lo indica. Si dudas, pregunta a un técnico de calefacción: un relé de 230 V en una entrada de muy baja tensión destruye la placa electrónica de la caldera.

### Seguimiento del gas

- **Un contador de gas inteligente Gazpar**, de GRDF.
- **La integración «GrDF Gazpar»**, que se instala desde el Marketplace de Home Assistant, con tu cuenta GRDF.
- Las lecturas llegan 2 o 3 días después del consumo: los últimos días aparecen más tarde.
- Indica el precio del kWh en Configurar, Opciones y notificaciones. Los importes no incluyen la cuota fija.
- Sin este seguimiento, la calefacción funciona igual.

## Otros elementos

- **Termómetro**: al menos una lectura cada cuarto de hora, con una precisión de 0,1 °C o mejor. Un sensor de presencia no es buena opción: lecturas espaciadas y pila que se agota pronto.
- **Previsión del tiempo**: una integración con previsiones por horas, por ejemplo Météo-France. Sin termómetro exterior, la temperatura exterior viene de ella.
- **Termómetro exterior** (opcional): lo más útil que puedes añadir. Colócalo a la sombra, ni pegado a metal, ni en una bolsa cerrada, ni detrás de una persiana. Una persiana cerrada dificulta la radio: si la señal baja por la noche, es por la persiana, no por el frío. Un termómetro mal colocado es peor que no tener termómetro.
- **Pilas recargables**: el seguimiento de las pilas aprende su duración real. Reconoce una pila recargable por su tensión.
- **Relé con temporizador interno** (opcional, ZHA): el relé se apaga solo si Home Assistant se detiene. Hace falta un firmware reciente. Un relé demasiado antiguo rechaza el temporizador: una alerta lo indica y propone desactivarlo. Zigbee2MQTT no controla este temporizador.

## Errores que evitar

- **Cabezales que se cierran solos.** Un cabezal montado cerca de un radiador caliente puede creer que ya ha llegado a la temperatura. Una desviación de temperatura ajustada en el cabezal (por ejemplo −6 °C) corrige este error. La prueba de los cabezales comprueba que se abren en menos de 3 minutos. Después, observa durante 30 minutos: el cabezal no debe cerrarse solo cuando el radiador está caliente.
- **Desviación negativa y casa fría.** Con −6 °C, un cabezal que mide 11 °C cree estar a 5 °C: la temperatura de cierre de 5 °C ya no lo cierra. En una casa en ausencia, a unos 11 o 12 °C, las habitaciones ya no se regulan una por una. Usa una temperatura Ausente más alta o una desviación menor, y haz la prueba en una casa ya caliente.
- **Cabezales a todo o nada.** El asistente propone una temperatura de apertura de 30 °C y una de cierre de 5 °C. La temperatura que mide un cabezal se ignora: el tubo la falsea.
- **Suelo radiante: impulsión limitada.** Limita el agua de impulsión a unos 35 °C, en la caldera o con una válvula mezcladora. Si no, la losa se puede dañar. No actives el control real antes de hacerlo. Conserva un termostato de seguridad del suelo radiante, en serie con el relé: el relé no lo sustituye. Un suelo nuevo debe secarse primero con la caldera sola, sin control de la integración, según las instrucciones del fabricante.
- **Radiadores.** Ningún ajuste particular de la temperatura de impulsión.
- **Relé de la caldera.** Sustituye al termostato de ambiente. Las protecciones internas de la caldera siguen en su sitio y deben funcionar sin Home Assistant. Después de un corte de corriente, comprueba que el relé se ha quedado apagado.
- **Bomba de circulación.** Contra válvulas todas cerradas, se desgasta. Prevé un by-pass o un radiador sin cabezal.
- **Red Zigbee.** Añade al menos un dispositivo conectado a la corriente que haga de repetidor Zigbee, por ejemplo un enchufe. Si el relé de la caldera es el único, los sensores que pasan por él dejan de responder cuando se avería. Los indicadores de señal de ZHA están desactivados por defecto. Activarlos recarga ZHA (más o menos 1 minuto) y ayuda a colocar los dispositivos.
- **Pilas.** Una pila baja vuelve irregular un termómetro. Se aconseja el seguimiento de las pilas para los cabezales y los termómetros.

## Cabezales que regulan, caldera que arranca sola

Dos opciones del asistente, las dos facultativas.

- **Cabezales con temperatura objetivo.** El cabezal regula él mismo su apertura. Debe indicar si calienta. Una sonda externa es opcional: si el cabezal la acepta, la integración le envía la temperatura de la habitación. Sin ella, la integración aprende la diferencia entre el cabezal y la habitación y la compensa. Con suelo radiante, no se aconseja: la losa es demasiado lenta para un cabezal que regula.
- **Caldera que arranca sola.** La integración solo controla los cabezales. Sin sensor de funcionamiento, no sabe si la caldera ha calentado: el aprendizaje puede equivocarse y las horas de gas son una estimación. Un sensor que ya esté en Home Assistant resuelve este punto. La caldera puede bombear contra cabezales cerrados: prevé un by-pass.
