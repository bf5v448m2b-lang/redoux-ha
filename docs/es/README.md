# Veranillo (Redoux) para Home Assistant: calefacción predictiva habitación por habitación y persianas contra el calor

[English](../../README.md) · [Français](../../README.fr.md) · [Deutsch](../de/README.md) · [Nederlands](../nl/README.md) · [Italiano](../it/README.md) · **Español** · [Polski](../pl/README.md)

<img src="../../custom_components/chauffage_predictif/brand/icon.png" width="160" alt="Una casa: persiana cerrada al sol en el lado de verano, nieve que se derrite y ventana iluminada en el lado de invierno">

**La temperatura adecuada a la hora que quieras en invierno, una casa protegida del exceso de calor en verano.**

Un veranillo es una racha de días templados en plena época de frío. En tu casa, llega a la hora que tú quieras.

Tú dices cuándo quieres la casa caliente. Veranillo aprende cómo se calienta y se enfría cada habitación, tiene en cuenta la previsión del tiempo y enciende justo en el momento adecuado. Evita calentar antes de lo necesario, por el planeta y por la factura.

- **Anticipación.** La calefacción arranca antes con mucho frío y más tarde cuando el sol va a ayudar. Se detiene antes del final cuando basta con el calor ya acumulado.
- **Aprendizaje.** Para cada habitación, la integración mide lo rápido que sube la temperatura, el tiempo de reacción de la calefacción, las pérdidas según la temperatura exterior y el sol que entra. Parte de valores medios y se afina con las semanas.
- **Calendario.** Ajustas la semana de cada zona (Confort o Eco) en una cuadrícula horaria, y las excepciones, como las vacaciones, en un calendario de Home Assistant.
- **Persianas (opcional).** La integración lee su posición para saber cuánto sol entra. También puede controlarlas: las abre por la mañana y las cierra por la noche. Si una habitación va a calentarse demasiado, cierra sus persianas antes de que llegue el sol y las vuelve a abrir cuando ha pasado.
- **Vigilancia.** Cada vez que la calefacción funciona, la temperatura debe subir. Si no sube, Veranillo detiene la calefacción y te avisa.

Al principio no se controla nada: la integración observa y anota lo que habría hecho. Activarás el control real más tarde, cuando sus decisiones te parezcan acertadas.

**Novedades de la versión 0.5.0**

- **Siete idiomas**: francés, inglés, alemán, neerlandés, italiano, español y polaco.
- **Ventilación.** En verano, una previsión por la noche te dice cuándo abrir las ventanas y cuándo cerrarlas.
- **Páginas según la temporada**: la calefacción en invierno, la protección contra el calor en verano.

**Versión beta.** Revisa sus decisiones en simulación antes de confiarle tu calefacción.

![Del material al control real, en siete etapas](../images/es/parcours.svg)

## Qué guía leer

Necesitas Home Assistant 2026.12 o posterior, un adaptador Zigbee y un termómetro por habitación. La integración se instala desde el Marketplace de Home Assistant y se configura desde la interfaz, sin editar ningún archivo.

| Tu calefacción | Guía |
|---|---|
| Suelo radiante o radiadores de agua, con caldera | [GUIDE_WATER.md](GUIDE_WATER.md) |
| Radiadores eléctricos | [GUIDE_ELECTRIC.md](GUIDE_ELECTRIC.md) |
| Bomba de calor aire-aire (splits), probada solo en simulación | [GUIDE_HEAT_PUMP.md](GUIDE_HEAT_PUMP.md) |

Después: [DAILY_USE.md](DAILY_USE.md) para el día a día, [SHUTTERS.md](SHUTTERS.md) para las persianas, [PRESENCE.md](PRESENCE.md) para la presencia y el límite de potencia, [WATER_HARDWARE.md](WATER_HARDWARE.md) para los detalles del material de la calefacción de agua, [HOW_IT_WORKS.md](HOW_IT_WORKS.md) y [WHY.md](WHY.md) para entender cómo funciona.

## Instalar

[![Abrir este repositorio en el Marketplace de tu Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=bf5v448m2b-lang&repository=redoux-ha&category=integration)

1. En **Ajustes, Marketplace**, añade el repositorio desde un enlace: `https://github.com/bf5v448m2b-lang/redoux-ha`.
2. Instala «Warm Spell (Redoux)» y reinicia si Home Assistant lo pide.
3. Añádela en **Ajustes, Dispositivos y servicios**.

## Seguridad

La integración controla tu calefacción. Un ordenador puede bloquearse, un relé puede quedarse pegado, una conexión de radio puede caerse: los dispositivos de seguridad de tu instalación deben seguir en su sitio y funcionar sin Home Assistant.

Antes del control real, lee el apartado «Seguridad» de tu guía y haz las pruebas: [calefacción de agua](GUIDE_WATER.md#seguridad), [radiadores eléctricos](GUIDE_ELECTRIC.md#seguridad) o [bomba de calor](GUIDE_HEAT_PUMP.md#seguridad). Instalas y usas esta integración bajo tu responsabilidad, sin garantía.

## Ayuda de Claude (opcional)

Con una cuenta de Claude, puedes añadir una ayuda para resolver problemas y un seguimiento de 30 días, en modo de solo lectura: [VOLET_CLAUDE.md](../VOLET_CLAUDE.md), [DIAGNOSTIC_1ER_MOIS.md](../DIAGNOSTIC_1ER_MOIS.md) (en francés). La calefacción nunca necesita la cuenta de Claude.

## Preguntas frecuentes

**¿Cómo tener la casa caliente a la hora que quiero sin encender demasiado pronto?**
Veranillo mide lo rápido que se calienta cada habitación, consulta la previsión del tiempo y calcula la hora de arranque. Tú solo ajustas la hora a la que quieres la casa caliente.

**¿Qué diferencia hay con un termostato programable?**
Un termostato programable arranca a una hora fija. Veranillo arranca antes con mucho frío, más tarde cuando el sol va a ayudar, y se detiene antes del final si basta con el calor acumulado.

**¿Con qué tipos de calefacción funciona?**
Suelo radiante, radiadores de agua, radiadores eléctricos y bomba de calor aire-aire.

**¿Se puede probar sin riesgo?**
Sí. Al principio, Veranillo observa y anota lo que habría hecho. No controla nada sin tu permiso.

**¿Hace falta una cuenta o un servicio en línea?**
No. Todo se calcula en tu casa, dentro de Home Assistant.

## Repositorio

`custom_components/chauffage_predictif/`: la integración. `suivi/` y `outils/`: la ayuda de Claude y las herramientas. `tests/`, `tests_ha/`: las pruebas. `docs/`: la documentación, incluido [el método de trabajo](../METHODE.md) (en francés).

## Licencia

[MIT](../../LICENSE): puedes usarlo, modificarlo y compartirlo libremente.
