# Cómo se toman las decisiones

Esta página es para curiosos. Aquí no hay nada que ajustar.

La integración decide cuándo encender para alcanzar la temperatura pedida a la hora pedida, gastando la menor energía posible. Todo lo que depende de la casa viene de la configuración introducida en el asistente. Un dato mal escrito se rechaza con un mensaje claro, o se indica en las alertas de Home Assistant.

> **Calefacción de agua**
>
> La integración controla un relé para la caldera y cabezales termostáticos, que usa como válvulas. El gas, la caldera y los cabezales solo afectan a este tipo.

> **Radiadores eléctricos**
>
> La integración controla un relé por radiador. No hay caldera ni cabezales. Crea un termostato por relé: una temperatura objetivo alta lo enciende, una baja lo apaga. Con una temperatura objetivo intermedia, el relé sigue el termómetro de la habitación; sin medición, se queda apagado. Estos termostatos solo obedecen si **Control real** y **Calefacción general** están encendidos, y durante la prueba de los radiadores. Si no, rechazan las órdenes y muestran el estado del relé.

> **Bomba de calor aire-aire**
>
> El cálculo decide cuándo y a qué temperatura calentar cada habitación, y lo traduce en órdenes para las unidades, que regulan ellas mismas su potencia. Las unidades conectadas a una misma unidad exterior están todas en calor o todas en frío. El mando a distancia conserva la prioridad ([GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md)). Probado solo en simulación.

## Los cuatro papeles

| Papel | Qué hace |
|---|---|
| Calendario | Lee la cuadrícula y las excepciones, publica el horario de las próximas 48 horas por zona |
| Recogida de datos | Reúne cada 5 minutos las previsiones, el sol, la humedad |
| Aprendizaje | Ajusta el modelo térmico de cada habitación |
| Regulador | Decide en cada pasada: arrancar, parar, precalentar |

Una salvaguarda alerta sin controlar nada. Los cálculos se ejecutan de uno en uno, en un orden fijo, sin bloquear nunca Home Assistant.

## El tipo de calefacción

El asistente pregunta el tipo de calefacción. La elección fija los valores iniciales, no la lógica. El modelo los sustituye por mediciones desde las primeras veces que calienta.

- **Suelo radiante**: mucha inercia. La temperatura sube de 0,3 a 0,5 °C por hora y la losa sigue calentando después de parar. Los precalentamientos duran horas.
- **Radiadores**: respuesta rápida, tiempo de reacción de unos minutos a una hora, subida de 1 a 2 °C por hora. Los radiadores eléctricos se tratan como radiadores.

![Un suelo radiante reacciona en varias horas, un radiador en menos de una hora](../../custom_components/chauffage_predictif/schemas/es/emetteurs.svg)

## Temperaturas objetivo y calendario

La semana habitual se ajusta en la cuadrícula de la página **Programa**. La integración la escribe en su propio calendario local, creado al guardar por primera vez. El calendario de tus excepciones se lee, pero nunca se escribe en él.

Cada zona sigue la cuadrícula y las excepciones, leídas juntas. Confort gana a Eco. Ausente y Antihielo tienen prioridad sobre los dos; entre ellos, gana la temperatura objetivo más baja. Los eventos que no se reconocen se ignoran. Si falla la lectura de un calendario, se conserva el horario anterior durante 24 horas como máximo. Si solo responde uno de los dos, ese se sigue leyendo y una alerta lo indica.

Un momento sin ninguna temperatura objetivo, por ejemplo una cuadrícula que nunca se ha guardado, da Antihielo y una alerta.

![La cuadrícula, el calendario de excepciones y el resultado](../../custom_components/chauffage_predictif/schemas/es/semaine.svg)

## El precalentamiento

Para estar a la temperatura Confort a la hora indicada, la integración calcula:

    duración = diferencia / (velocidad de subida + sol previsto) + tiempo de reacción

Busca la duración más corta que llega a tiempo. No arranca tarde ni antes de lo necesario. Una vez en marcha, la calefacción funciona al menos durante el tiempo de reacción aprendido: en la primera hora todavía no se nota ningún efecto.

El precalentamiento busca la temperatura objetivo menos una tolerancia, de 0,5 °C por defecto. Una tolerancia mayor ahorra energía, a cambio de un inicio de Confort un poco más fresco. Se cambia en los ajustes avanzados de **Configurar**.

La calefacción se detiene antes del final del Confort, con una antelación igual al tiempo de reacción aprendido: el calor acumulado mantiene la temperatura objetivo hasta el final. No se calienta nada para el periodo siguiente.

![La calefacción arranca antes de la hora Confort y se detiene antes del final](../../custom_components/chauffage_predictif/schemas/es/prechauffe.svg)

## El sol

Para cada habitación, la integración estima el sol previsto en 24 horas. Parte de las previsiones, las nubes, las ventanas y la posición de las persianas. El sol previsto acorta la subida y, por tanto, retrasa el arranque. Si el sol basta para llevar la habitación a la temperatura objetivo en la próxima media hora, no se enciende nada. La espera es limitada: si la habitación no se calienta como estaba previsto, la calefacción arranca.

## Habitaciones pequeñas y habitaciones abiertas

Una habitación abierta a otra acepta una diferencia mayor mientras la otra está a buena temperatura. El relé solo se enciende si al menos una habitación pide calor.

> **Calefacción de agua**
>
> Con la opción «Habitación pequeña: no encender nunca la caldera solo para ella», una cocina, por ejemplo, se calienta a la vez que otra habitación, o justo antes de su arranque calculado.

## El aprendizaje

El aprendizaje ajusta parámetros por habitación, nunca el código. Mide las pérdidas, el calor interno, la ganancia solar de los cristales, la velocidad de subida y el tiempo de reacción.

- Olvida despacio: una medición cuenta la mitad después de más o menos un mes.
- Descarta las mediciones falseadas: ventana abierta, calor residual, poca diferencia entre dentro y fuera, humedad que sube deprisa, salto tras un cambio de pila.
- Usa la inercia desde la primera medición, combinada con los valores iniciales.
- No adivina nada: si no se conoce la posición de una persiana, la medición se descarta.

En caso de avería o de prueba a mano, el interruptor **Mediciones alteradas** pone el aprendizaje en pausa. Una alerta te recuerda que lo reanudes en el momento adecuado.

![El aprendizaje se pone en pausa en caso de avería o de prueba manual](../../custom_components/chauffage_predictif/schemas/es/pause_apprentissage.svg)

### El modelo de dos depósitos

Cada habitación tiene también un modelo preciso que separa el aire, que reacciona deprisa, y el emisor de calor (el suelo radiante o el radiador), que reacciona despacio. Simula cientos de combinaciones de potencia, constante de tiempo y tiempo de reacción. Puntúa cada una según lo bien que predice la temperatura siguiente.

Toma el relevo del modelo simple solo si:

- han pasado 7 días de aprendizaje (ajustable de 1 a 60);
- en las tres últimas llegadas, el error mediano es de 45 minutos como máximo (20 con radiadores) e inferior al del modelo simple.

Devuelve el control si empeora, y una notificación avisa en los dos casos. Solo decide la hora de arranque, con una diferencia máxima de 2 horas respecto al modelo simple (1 hora con radiadores). La parada y las protecciones siguen siendo las del modelo simple.

> **Calefacción de agua**
>
> Si los cabezales tienen un ajuste de desviación de la temperatura local, la integración puede aprender esta desviación. Después de cada periodo Confort, compara la temperatura que lee el cabezal con la del termómetro. Las condiciones son estrictas: habitación calentada 2 de los últimos 3 días, mediciones recientes, habitación cerca de su temperatura objetivo, ventanas cerradas. A partir de 3 mediciones, la desviación aprendida sustituye a la desviación fija. En observación y en simulación, no se envía nada: la página **Habitaciones** muestra el valor.

## Valores iniciales

Los ajustes numéricos toman un valor aconsejado al crearse. Ejemplos: duración mínima de un ciclo 15 minutos, espera del sol 45 minutos, límite de horas de las pruebas 6 horas. Se permite un valor más bajo, pero la página **Inicio** y una alerta que no bloquea nada lo indican.

## Las protecciones

- **Calentamiento sin efecto**: si una zona calienta mucho tiempo y la temperatura no sube, se cuenta un fallo. A los tres fallos, la calefacción se bloquea y una notificación lo indica. Una subida suficiente borra los fallos.
- **Termómetro que no responde**: si no da lecturas desde hace 120 minutos, se considera que no responde. Un termómetro exterior averiado se sustituye por la previsión del tiempo.
- **Otro sistema de calefacción**: si controla de verdad la calefacción, la observación y la simulación siguen siendo posibles, pero el control real se rechaza. Si reaparece durante el control real, este se apaga y una alerta lo explica.
- **Parada de la integración**: si está desactivada, eliminada o no puede arrancar en control real, apaga los relés y lo indica. Una simple recarga no apaga nada. En simulación, no apaga nada: los relés pertenecen a tu otra calefacción.
- **Órdenes por radio**: espaciadas para no sobrecargar la red Zigbee, salvo la de apagar un relé, siempre inmediata.
- **Puesta en servicio**: el control real solo es posible con la lista completa. La prueba y los 3 días de simulación se comprueban solos. Lo demás se marca a mano.

![Tras varios calentamientos sin efecto, la calefacción se bloquea hasta que pulses Rearmar](../../custom_components/chauffage_predictif/schemas/es/chauffe_sans_effet.svg)

> **Calefacción de agua**
>
> El relé nunca se enciende sin que un cabezal haya confirmado que está abierto. La integración lee el estado real del cabezal; la temperatura objetivo que muestra no basta. Al parar, primero se apaga el relé y luego se cierran los cabezales, para que la bomba de circulación no trabaje contra válvulas cerradas. En control real, un relé encendido a mano sin petición de calor se apaga después de 5 minutos; en simulación, solo recibes un aviso. Al salir del control real, el relé se apaga. Si la caldera funciona sola, cada cabezal recibe una vez la temperatura Eco. Con el corte de seguridad (opcional), el relé se apaga solo si Home Assistant se detiene.

> **Bomba de calor aire-aire**
>
> Por debajo de 8 °C en una habitación, una unidad controlada vuelve a arrancar en calefacción. Las órdenes del día son limitadas. Si Home Assistant se detiene, cada unidad mantiene su último ajuste.

> **Radiadores eléctricos**
>
> Al arrancar, no se envía ninguna orden: la temperatura objetivo se adapta al estado real del relé. Si la integración se desactiva durante el control real, los relés encendidos se apagan. Cuando apagas **Control real** o **Calefacción general**, los relés se apagan y después ya no se controlan: otra calefacción puede usarlos.

## Las funciones opcionales

Cada una se activa desde la página **Funciones**. Desactivar una función solo quita su opción: la memoria, las lecturas y el historial se conservan.

- **Presencia**: una persona en casa pasa su zona a Confort hasta las 14:00, o hasta la noche ([PRESENCE.md](PRESENCE.md)). El **Confort temporal** lo hace cuando se lo pides.
- **Límite de potencia** (radiadores eléctricos): cuando la casa consume demasiado, las habitaciones menos frías esperan.
- **Refrigeración** (bomba de calor): sigue la misma cuadrícula; en verano, Confort significa fresco.
- **Humedad**: detecta cuándo se cocina, se ducha alguien, se ventila o hay gente, para descartar mediciones y no calentar para nada.
- **Persianas**: se leen para calcular el sol y se controlan si lo pides ([SHUTTERS.md](SHUTTERS.md)).
- **Pilas y señal**: sigue la tensión, reconoce el tipo de pila, aprende su duración real y avisa antes de que se agote. También anota la calidad de la señal Zigbee de cada dispositivo. RSSI: buena a −65 dBm o más, correcta a −75, débil a −85. Sin RSSI, LQI: buena a 150 o más, correcta a 100, débil a 50.
- **Pruebas durante la ausencia**: pruebas cortas en Confort o en Eco, cuando el calendario deja la zona en Ausente, Antihielo o sin evento. Nunca durante un Confort o un Eco programado. Como máximo 6 horas por prueba y 2 pruebas por zona y día, dentro de un límite de horas.

> **Calefacción de agua**
>
> **Gas**: lee el sensor de consumo para calcular el coste. El día del gas empieza a la hora de la lectura del proveedor. Se resta un consumo base de agua caliente para aislar la calefacción.

![Durante una ausencia, pruebas cortas en Confort o en Eco dentro de un límite de horas](../../custom_components/chauffage_predictif/schemas/es/essais_absence.svg)
