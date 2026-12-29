# Las persianas

La integración lee la posición de tus persianas. Si se lo pides, las controla: las abre por la mañana, las cierra por la noche y protege la casa del calor.

![Periodo cálido: la persiana se cierra antes del sol y luego se vuelve a abrir. Periodo frío: el sol entra](../../custom_components/chauffage_predictif/schemas/es/volets.svg)

## Lo que necesitas

- **Tus persianas deben aparecer en Home Assistant como entidades de tipo «Persiana»**, que puedas abrir y cerrar desde Home Assistant.
- **Deben indicar su posición.**
- Sin la posición, la integración no ve cuándo mueves una persiana a mano y no puede respetar tu elección.
- Somfy: central TaHoma, integración Overkiz de Home Assistant. Los motores io-homecontrol indican su posición. Los motores RTS no la indican.
- Bubendorff o Legrand: pasarela iDiamant with Netatmo, integración Netatmo de Home Assistant.
- Persianas cableadas: un módulo de persiana Zigbee colocado detrás del interruptor.

## Ponerlo en marcha

1. En la pantalla de cada habitación, declara la persiana de cada ventana. En la página de la integración, usa **Reconfigurar** en la habitación.
2. Abre **Configurar**, **Persianas**. Marca **Controlar las persianas** y elige qué persianas quieres incluir. Las demás siguen en tus manos.
3. Deja que la integración anote lo que haría durante unos días. El registro del sensor «Persianas» muestra las últimas 40 decisiones. Ejemplo: «Habría cerrado Ventanal del salón: sol en el cristal».
4. Si las decisiones te convencen, enciende **Control real de las persianas** (página **Persianas**), apagado al principio.

Las órdenes solo salen si la casilla está marcada, el interruptor encendido, la observación terminada y ningún otro sistema controla tus persianas. La calefacción puede seguir en simulación.

## La protección solar

En periodo **Automático**, la integración prevé la temperatura de cada habitación para dos días, con las persianas abiertas.

- Se queda por debajo de su límite: el sol entra.
- Lo superaría: las persianas necesarias se cierran antes de que llegue el sol y se vuelven a abrir cuando ha pasado.
- Menos de 12 °C fuera de media en esos dos días: ninguna persiana se cierra por el sol.

El límite es el ajuste «Temperatura máxima». Súbelo si una habitación queda demasiado oscura. Tres excepciones:

- Sin el sol, la habitación necesitaría calefacción: el límite sube a 25 °C.
- Se anuncia un calor intenso: el límite baja un grado.
- Veranillo enfría la casa ([bomba de calor](GUIDE_HEAT_PUMP.md)): el límite se queda 1 °C por debajo del Confort del aire acondicionado.

La página **Persianas** muestra **Periodo cálido** si hay una protección prevista, **Periodo frío** si no, y explica por qué. Ejemplo: «Salón alcanzaría 26,4 °C al sol, con un límite de 25 °C».

También puedes imponer el periodo:

- **Siempre cálido**: las persianas al sol se cierran.
- **Siempre frío**: ninguna persiana se cierra por el sol.

La previsión usa lo que la integración ha aprendido de cada habitación o, si no, una estimación según sus cristales. Nunca cuenta con que ventiles. Sin previsiones por horas, solo cuenta el calor intenso.

Veranillo también te dice cuándo abrir y cerrar las ventanas: mira [Abrir las ventanas en el momento adecuado](DAILY_USE.md#abrir-las-ventanas-en-el-momento-adecuado). No instales además la integración «A la fresca»: hace lo mismo, para las casas que Veranillo no calienta.

## Los ajustes

En la página **Persianas** o en **Configurar**, **Persianas**: los mismos valores.

- **Apertura de la zona de día** y **Apertura de los dormitorios**: horas a partir de las que se abren, 07:30 y 09:00 al principio. Una persiana nunca se abre antes de la salida del sol.
- «Cierre nocturno: minutos antes de la puesta de sol»: 30 al principio.
- «Temperatura máxima»: el límite de cada habitación en verano, 20 °C al principio y siempre Confort + 2 °C como mínimo.
- **Sensor de presencia** (opcional): el cierre nocturno solo se hace si no se ha detectado a nadie en todo el día.

## Las funciones, una por una

Cada función tiene un interruptor en la tarjeta «Funciones de las persianas». Solo actúan si **Controlar las persianas** está marcado.

| Función | Qué hace | Al principio |
|---|---|---|
| Apertura de la mañana | Abre después de la salida del sol, nunca antes de la hora ajustada | activada |
| Cierre nocturno | Cierra antes de la puesta de sol si nadie ha pasado por casa en todo el día | activada |
| Protección solar | Cierra antes de que llegue el sol si la habitación se calentaría demasiado, y luego vuelve a abrir | activada |
| Respetar los cambios a mano | No toca una persiana durante 2 horas después de que la muevas | activada |
| Modo ausencia | Mantiene cerradas las persianas sin marcar cuando una zona está en Ausente | activada |
| Sensor de presencia | Evita el cierre nocturno si alguien ha pasado por casa | activada |
| Abrir todas las persianas | Mira más abajo | apagada |
| Cerrar la última persiana | Mira más abajo | apagada |

Si apagas **Protección solar**, se vuelven a abrir las persianas que la integración había cerrado por el sol.

## Dos aperturas, dos cierres

«Apertura de la mañana» abre sola, a la hora ajustada. «Abrir todas las persianas» espera a que tú muevas una: por la mañana, cuando abres una persiana a mano, las demás se abren también. Los dormitorios no se mueven, salvo que los hayas elegido.

Del mismo modo, «Cierre nocturno» cierra solo. «Cerrar la última persiana» espera a que todas las demás estén cerradas y luego cierra la última.

Elige las persianas, los días y las horas en **Configurar**, **Persianas**: hasta 4 reglas de apertura y una de cierre. Solo las activa el gesto de una persona, nunca una orden de la integración.

## Ausencia

Cuando una zona está en Ausente, las persianas controladas se quedan cerradas. Solo las marcadas como **Abiertas también durante una ausencia** siguen abriéndose y cerrándose. Una persiana que abres a mano se queda abierta 2 horas y luego se vuelve a cerrar.

## Límites de seguridad

- Una persiana se mueve como máximo 12 veces al día, con al menos 20 minutos entre dos movimientos.
- Una persiana se abre o se cierra del todo. Excluye los toldos y las venecianas exteriores: el viento puede dañarlos.
- Si otro sistema ya controla tus persianas, **Control real de las persianas** no se puede encender.
- Una alerta indica las automatizaciones que también mueven una persiana controlada. Nunca se modifican. Para que ignoren los movimientos de la integración, haz que comprueben el estado «Persiana en movimiento».
