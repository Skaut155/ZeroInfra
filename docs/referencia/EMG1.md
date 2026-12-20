# Formato EMG1 (referencia)

EMG1 es el formato de las alertas de emergencia. Lo comparten el firmware, la app y la herramienta CLI. Por qué existe y cómo lo usa cada parte se explica en la memoria del proyecto (apartados «Contratos entre componentes: formato EMG1» y «Diseño del protocolo EMG1»).

| Implementación | Fichero |
|---|---|
| Firmware (C++) | `hardware/meshtastic_emergency_patchkit/overlay/src/modules/optional/Emergency/EmergencyWire.h` |
| App (Dart) | `app/lib/core/emergency_codec.dart` |
| CLI (Python) | `hardware/meshtastic_emergency_patchkit/tools/emergency_cli.py` |

Las tres usan los mismos vectores binarios de prueba (en la app, `app/test/emergency_codec_test.dart`).

## Transporte

- Va en el campo `payload` de un `Data` de Meshtastic con `portnum = PRIVATE_APP` (256).
- No cambia la trama LoRa ni las cabeceras de Meshtastic. El cifrado es el del canal.
- Tamaño: 20 bytes de cabecera más 0–160 bytes de texto UTF-8.

## Cabecera (20 bytes, enteros en little-endian)

| Bytes | Campo | Tipo | Valores |
|---|---|---|---|
| 0–3 | `magic` | 4 × ASCII | `E` `M` `G` `1` (`45 4D 47 31`) |
| 4 | `version` | uint8 | 1 |
| 5 | `kind` | uint8 | 1 ALERT · 2 RECEIPT · 3 RESOLVED · 4 FETCH · 5 REPLAY |
| 6 | `severity` | uint8 | 0–3 |
| 7 | `flags` | uint8 | bit 0: pedir recibo de aplicación (solo en ALERT dirigido a un nodo). El resto de bits, a 0. |
| 8–11 | `id` | uint32 | Identificador de la alerta. Junto con `originNode`, identifica una alerta. |
| 12–15 | `expiresUnix` | uint32 | Hora Unix de caducidad; 0 = sin caducidad. |
| 16–19 | `originNode` | uint32 | NodeNum de quien emitió la alerta original (no necesariamente quien envía el paquete). |
| 20– | `text` | UTF-8 | Hasta 160 bytes. |

## Tipos

| Tipo | Uso | Texto | Reglas |
|---|---|---|---|
| ALERT | Pedir ayuda. | Obligatorio | `severity` ≥ 1; `id` y `originNode` distintos de 0. |
| RECEIPT | Recibo de procesamiento de un ALERT que lo pidió. | Prohibido | `flags` = 0. |
| RESOLVED | Cancelar una alerta (mismo `id` y `originNode`). | Opcional | `flags` = 0. |
| FETCH | Pedir a un nodo las alertas que tiene guardadas. | Prohibido | `id` y `originNode` pueden ser 0 (comodín: la última). |
| REPLAY | Respuesta a un FETCH: reenvía una alerta guardada. | Obligatorio | `severity` ≥ 1; `flags` = 0. |

Un mensaje que no cumple estas reglas se descarta entero.

## Posición en el texto

EMG1 no tiene campos de posición. La app pone las coordenadas al principio del texto, con 5 decimales y separadas del resto por un espacio:

```text
@41.38879,2.11296 SOS    alerta con posición
SOS                      alerta sin posición
```

Un texto sin el prefijo, o con un prefijo mal formado, sigue siendo una alerta válida sin posición.

## Cómo lo envía la app

Valores de `app/lib/data/meshtastic/emergency_policy.dart` (`EmergencyPolicy`), que son lo único que hay que tocar para cambiarlos:

| Parámetro | Valor |
|---|---|
| Destino | Difusión (`0xFFFFFFFF`), para que el firmware la firme |
| Canal | 0 |
| `want_ack` | sí |
| `hop_limit` | 7 |
| Prioridad | `ALERT` (110) |
| `severity` | 3 |
| `expiresUnix` | 0 |
| Texto | `SOS`, con la posición delante si la hay |

- **SOS:** un ALERT con `originNode` = nodo propio e `id` aleatorio distinto de 0. Un solo paquete; los reintentos los hace el firmware.
- **Cancelación:** un RESOLVED con el mismo `id` y `originNode`.

## Cómo lo recibe la app

- **ALERT y RESOLVED:** se aceptan solo si `originNode` coincide con el `from` del paquete.
- **REPLAY:** se acepta, pero nunca cuenta como verificado.
- **RECEIPT y FETCH:** se ignoran (los gestiona el firmware).
- Una alerta (`originNode` + `id`) se procesa una sola vez, aunque llegue por varios caminos. Las caducadas se ignoran.
- Una alerta es «verificada» si `MeshPacket.xeddsa_signed` es verdadero, es decir, si el firmware verificó la firma del emisor.

## Probar sin la app

```bash
cd hardware/meshtastic_emergency_patchkit
python3 tools/emergency_cli.py --origin 0x82e09b4e --text "Alerta de prueba"   # solo muestra la trama
python3 tools/emergency_cli.py --port /dev/ttyACM1 --listen                     # escucha PRIVATE_APP
```

Más opciones en [`hardware/testing-emg1-python-cli.md`](../../hardware/testing-emg1-python-cli.md).
