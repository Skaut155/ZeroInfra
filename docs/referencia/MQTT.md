# Publicación MQTT desde la app (referencia)

Qué publica la app en el backend, cuándo y cómo configurarlo. El formato de cada campo y lo que hace el backend con él están en el contrato MQTT del backend ([`backend/README.md`](../../backend/README.md#mqtt-contract)). Por qué publica la app y no una placa se explica en la memoria del proyecto.

Código: `app/lib/data/backend/` (`backend_reporter.dart`, `backend_messages.dart`, `mqtt_publisher.dart`) y `app/lib/core/constants/backend_config.dart`.

## Conexión

| | Valor |
|---|---|
| Broker por defecto | `nattech.fib.upc.edu:40375` (EMQX en las máquinas de la FIB) |
| Protocolo | MQTT sobre TCP, sin TLS |
| QoS | 1 |
| Client id | Distinto en cada instalación, para que dos móviles no se expulsen del broker |
| Keep alive | 60 s, con reconexión automática |

## Opciones de compilación

| `--dart-define` | Por defecto | Qué hace |
|---|---|---|
| `MQTT_ENABLED` | `true` | Con `false`, la app no se conecta al backend. |
| `MQTT_HOST`, `MQTT_PORT` | `nattech.fib.upc.edu`, `40375` | Broker. |
| `MQTT_USER`, `MQTT_PASSWORD` | vacíos | Solo si el broker tiene la autenticación activada. Nunca se guardan en el repositorio. |

## Qué publica

`<node_id>` es el NodeNum del **nodo conectado al móvil**, en 8 dígitos hexadecimales sin `!` (por ejemplo `82e09b4e`).

| Tema | Cuándo | Contenido |
|---|---|---|
| `zeroinfra/nodes/<node_id>/metrics` | Cada 5 minutos | Contadores de la ventana de 5 minutos: mensajes enviados y recibidos, alertas enviadas y recibidas, nodos oídos en la ventana y, si la placa los ha enviado, retransmitidos, descartados y uso del canal. `gps` solo si el nodo propio tiene posición. |
| `zeroinfra/nodes/<node_id>/alerts` | En cuanto se envía, recibe o cancela un SOS | `kind` (`alert` o `resolved`), `origin`, `id`, `severity`, posición si la hay y `timestamp`. |

- Las alertas de otros nodos también se publican, en el tema del nodo conectado y con su `origin` real. El backend las agrupa por `origin` + `id`.
- Los valores de `LocalStats` de la placa son acumulados; la app publica la diferencia con la ventana anterior.
- La altitud no se envía.

## Sin conexión

- Si no hay conexión con el broker, los mensajes se guardan en una cola de 100 y se envían en orden al reconectar. Si la cola se llena, se descarta el más antiguo.
- La cola vive en memoria y se pierde al cerrar la app.
- Si no se ha conectado ningún nodo, no se publica nada. Si se corta el enlace con la placa, lo pendiente se publica a nombre del último nodo conectado.

## Comprobar qué llega

```bash
mosquitto_sub -h nattech.fib.upc.edu -p 40375 -t 'zeroinfra/#' -v
```
