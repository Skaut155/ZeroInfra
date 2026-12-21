# ZeroInfra: comunicación de emergencia sin infraestructura

ZeroInfra permite que varias personas se comuniquen con el móvil en una zona sin internet ni cobertura móvil. Cada móvil se conecta por Bluetooth a una placa LoRa, y las placas forman una red mallada que retransmite mensajes, posiciones y alertas SOS con prioridad. Cuando un móvil tiene internet, la app envía las métricas de su nodo y las alertas a un backend que las muestra en Grafana.

Proyecto de la asignatura PTI (FIB, UPC). Equipo: Cristina Frías, Shiqi Liang, Andrés Pociello y Carlos Sanz.

> La motivación, los objetivos, el diseño de cada componente, las decisiones tomadas, las pruebas y las limitaciones se explican en la **memoria del proyecto**. Este repositorio contiene el código y la documentación para montarlo, usarlo y modificarlo.

![Arquitectura de ZeroInfra](docs/img/arquitectura.png)

## Componentes

| Carpeta | Qué es | Documentación |
|---|---|---|
| `hardware/` | Firmware de las placas LilyGO T-Beam (Meshtastic 2.8.2 con los parches del proyecto, en el submódulo `firmware-emergency`), parches y herramienta de pruebas EMG1. | [`hardware/`](hardware/) |
| `app/` | App Flutter para Android: pestañas Nodos, Chat, Mapa y SOS, conexión BLE con la placa y envío al backend. | [`app/README.md`](app/README.md), [`docs/`](docs/) |
| `backend/` | EMQX, mqtt2prometheus, alerts-exporter, Prometheus y Grafana sobre k3s. | [`backend/README.md`](backend/README.md) |
| `protos/` | Definiciones Protobuf de Meshtastic que usa la app. | [`docs/referencia/PROTOBUF.md`](docs/referencia/PROTOBUF.md) |

## Puesta en marcha

La guía completa para replicar el sistema (flashear y configurar las placas, backend, app y comprobación final) está en **[`docs/SETUP.md`](docs/SETUP.md)**.

Para probar solo la app, sin placas:

```bash
cd app
flutter pub get
flutter run --dart-define=FAKE_MESH=true
flutter test        # 44 tests, sin placa ni red
```

## Documentación técnica

| Documento | Contenido |
|---|---|
| [`docs/SETUP.md`](docs/SETUP.md) | Montar el sistema desde cero y comprobar que funciona. |
| [`docs/APP_CAPA_DATOS.md`](docs/APP_CAPA_DATOS.md) | Guía de la capa de datos para desarrollar las vistas de la app: providers, modelos, chat, SOS y tests. |
| [`docs/referencia/BLE.md`](docs/referencia/BLE.md) | Conexión BLE con la placa: características, orden de conexión, mensajes y permisos. |
| [`docs/referencia/EMG1.md`](docs/referencia/EMG1.md) | Formato binario de las alertas de emergencia y cómo lo envía y recibe la app. |
| [`docs/referencia/MQTT.md`](docs/referencia/MQTT.md) | Qué publica la app en el backend, cuándo y cómo configurarlo. |
| [`docs/referencia/PROTOBUF.md`](docs/referencia/PROTOBUF.md) | Origen de los `.proto` y cómo regenerar el código. |
| [`backend/README.md`](backend/README.md) | Despliegue, contrato MQTT y operación del backend. |
| [`docs/BACKEND.md`](docs/BACKEND.md) | Máquinas, acceso al clúster, cortafuegos y credenciales del backend. |
| `hardware/*.md` | Flasheo de las placas, parches del firmware y herramienta CLI de pruebas. |

## Estado

Prototipo funcional probado con placas T-Beam y móviles Android. No está pensado para emergencias reales: la seguridad se basa en el cifrado por canal de Meshtastic, la autenticación del broker MQTT está desactivada y no se ha probado en una malla grande. Además, los mapas sin conexión se descargan del servidor público de OpenStreetMap, cuyas [condiciones de uso](https://operations.osmfoundation.org/policies/tiles/) no permiten descargar zonas por adelantado; para un uso real habría que usar un proveedor que lo admita o mapas preparados de antemano. Las limitaciones completas y el trabajo futuro están en la memoria.

## Licencia

ZeroInfra se distribuye bajo la licencia GPL-3.0 ([`LICENSE`](LICENSE)), la misma que [Meshtastic](https://github.com/meshtastic/firmware), porque incluye una versión modificada de su firmware (`hardware/firmware-emergency`) y código generado a partir de sus [definiciones Protobuf](https://github.com/meshtastic/protobufs) (`protos/`, `app/lib/generated/`).

Meshtastic® es una marca registrada de Meshtastic LLC. ZeroInfra no está afiliado a Meshtastic LLC ni cuenta con su respaldo.
