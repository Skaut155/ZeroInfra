# Conexión BLE con el nodo Meshtastic (referencia)

Ficha técnica de cómo habla la app con la placa por Bluetooth Low Energy. El porqué de cada decisión y los problemas que llevaron a este orden de conexión están en la memoria del proyecto (apartado «App: integración con el nodo y capa de datos»).

Código: `app/lib/data/ble/` (transporte) y `app/lib/data/meshtastic/meshtastic_client.dart` (protocolo). Referencia oficial: [Client API de Meshtastic](https://meshtastic.org/docs/development/device/client-api/).

## Servicio y características

Constantes en `app/lib/core/constants/meshtastic_ble.dart`. Los mensajes que viajan por estas características son los de [`PROTOBUF.md`](PROTOBUF.md).

| Característica | UUID | Uso en la app |
|---|---|---|
| Servicio | `6ba1b218-15a8-461f-9fa8-5dcae273eafd` | Filtro del escaneo y servicio que se busca al conectar. |
| toRadio | `f75c76d2-129e-4dad-a1dd-7866124401e7` | Escritura con respuesta de cada `ToRadio`. |
| fromRadio | `2c55e69e-4993-11ed-b878-0242ac120002` | Se lee hasta obtener una lectura vacía; cada lectura es un `FromRadio`. |
| fromNum | `ed9da18c-a800-4f66-a670-aa7547e34453` | Solo sus notificaciones, como aviso de que hay datos en fromRadio. |
| LogRecord | `5a3d6e49-06e6-4423-9944-e9de8cdf9547` | No se usa. |

## Orden de conexión (`MeshtasticBleService.connect`)

1. Se cierran las conexiones que flutter_blue_plus tenga abiertas.
2. `device.connect(mtu: null)`.
3. En Android, si el móvil no estaba emparejado: `createBond()` (PIN de la pantalla de la placa, como mucho 60 s).
4. `discoverServices(subscribeToServicesChanged: false)`. Si no aparece el servicio, se borra la caché GATT y se descubre otra vez.
5. En Android, lectura de fromRadio, que solo responde con el enlace cifrado. Si falla con el móvil ya emparejado, la placa ha perdido el emparejamiento: se borra en el móvil y hay que volver a conectar con el PIN.
6. En Android, `requestMtu(512)` con un reintento.
7. Suscripción a fromNum.
8. `MeshtasticClient` escribe `ToRadio{want_config_id = nonce}` (aleatorio, a partir de 100000), vacía fromRadio y espera `config_complete_id` con el mismo nonce durante 30 s como máximo.

Después, cada notificación de fromNum provoca un vaciado de fromRadio, sin dos lecturas en paralelo.

## Qué procesa el cliente

| `FromRadio` | Acción |
|---|---|
| `my_info` | Número del nodo propio. |
| `node_info` | Crea o actualiza un nodo (nombre, posición, batería, SNR, saltos, última vez oído). |
| `channel` | Añade o actualiza un canal; los `DISABLED` se quitan. |
| `config` | Solo `lora.hop_limit`. |
| `config_complete_id` | Fin de la descarga. |
| `queue_status` | Con `res != 0` el mensaje pasa a `failed`. |
| `packet` | Según el puerto (tabla siguiente). |

| Puerto | Acción |
|---|---|
| `TEXT_MESSAGE_APP` (1) | Mensaje de texto. |
| `POSITION_APP` (3) | Posición del nodo (0,0 = sin posición). |
| `NODEINFO_APP` (4) | Nombres. |
| `ROUTING_APP` (5) | Acuse o error de un paquete propio (`request_id`). |
| `TELEMETRY_APP` (67) | Batería (0–100). |
| `PRIVATE_APP` (256) | Alerta EMG1 (ALERT, RESOLVED, REPLAY), ver [`EMG1.md`](EMG1.md). |

## Envío

| Paquete | `to` | Canal | `want_ack` | `hop_limit` | Prioridad |
|---|---|---|---|---|---|
| Texto | destino o `0xFFFFFFFF` | el elegido | sí | el del nodo, o 3 | por defecto |
| SOS (EMG1) | `0xFFFFFFFF` | 0 | sí | 7 | `ALERT` |
| Posición del móvil (`POSITION_APP`, `LOC_EXTERNAL`) | el propio nodo | 0 | no | — | `BACKGROUND` |

El `id` de cada paquete se genera en la app. Carga útil máxima: 233 bytes.

## Permisos (`PermissionService`)

- **Android 12+:** `BLUETOOTH_SCAN` y `BLUETOOTH_CONNECT` (el manifiesto declara `neverForLocation`).
- **Android 11 o inferior:** ubicación.
- **iOS:** Bluetooth.
- **Ubicación para el GPS del móvil:** la pide `geolocator` la primera vez que se lee tras conectar.

## Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| Xiaomi: no aparece el diálogo del PIN | La petición llega como notificación. También se puede emparejar desde Ajustes → Bluetooth. |
| «La placa no reconoce el emparejamiento guardado» | La app ya lo ha borrado: vuelve a vincular e introduce el PIN. |
| Una placa concreta no empareja con ningún móvil | Comprobar con la app oficial de Meshtastic; si tampoco, revisar `bluetooth` en `meshtastic --info` o hacer `--factory-reset`. |
