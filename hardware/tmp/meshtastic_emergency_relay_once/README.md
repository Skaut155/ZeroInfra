# ZeroInfra: EMG1 relay-once + early-signed relay

Parche **incremental** para firmware Meshtastic **2.8.2 b48e1e0** con los parches anteriores (`EmergencyWire.h`, `EmergencyRelayPriority.h`, `NextHopRouter::promoteRelay`) aplicados. No modifica el protocolo EMG1, el formato LoRa, Flutter ni el backend.

## Qué modifica

1. `src/mesh/FloodingRouter.cpp`: cuando llega un **duplicado** LoRa de un `ALERT` EMG1 válido que ya tiene su primera copia en TX, mantiene esa copia en vez de cancelarla. La rutina de deduplicación sigue descartando el duplicado, de modo que **no se crean más copias** con cada recepción. Emitirá `EMG_RELAY_KEEP,...` cuando haya copia pendiente.
2. `src/mesh/RadioInterface.cpp`: cuando un paquete remoto broadcast llega con **prioridad local ALERT=110** (asignada por el parche firmado anterior), usa la misma ventana aleatoria de espera *temprana* que un nodo `ROUTER`. Emitirá `EMG_RELAY_EARLY,...`.
3. `platformio.ini`: activa `EMERGENCY_SOS_RELAY_ONCE=1` y `EMERGENCY_SOS_RELAY_EARLY=1` en los dos entornos `tbeam-emergency` y `tbeam-emergency-aging`.

**Importante:** conservar una copia pendiente de ALERT **no implica conceder prioridad 110 a un paquete sin firma**. Si la firma no se verifica, el SOS puede retransmitirse con prioridad normal y ventana normal; este parche no altera la política de autenticación. La aceleración de la ventana solo se aplica a paquetes remotos con prioridad local 110.

Un nodo con una copia pendiente realizará, como máximo, su primera retransmisión normal de ese ID (salvo comportamiento excepcional de retransmisión fiable o sustitución de hop limit que ya existiera). No modifica `hop_limit`, el algoritmo CAD, el cumplimiento del *duty cycle*, ni las confirmaciones. Puede aumentar la ocupación de LoRa en redes densas. Prueba inicialmente con tres placas en un entorno controlado.

## Instalación

Desde el directorio que contenga el paquete descomprimido:

```bash
python3 meshtastic_emergency_relay_once/tools/apply_emg_relay_once.py \
    ZeroInfra/hardware/firmware-emergency --show-diff

python3 meshtastic_emergency_relay_once/tools/apply_emg_relay_once.py \
    ZeroInfra/hardware/firmware-emergency --apply
```

El segundo comando exige un árbol Git limpio. Los archivos originales se copian a `.emg_relay_once_backups/` en el submódulo; añade esta carpeta al `.gitignore` local o bórrala solo después de verificar la compilación.

```bash
cd ZeroInfra/hardware/firmware-emergency
git diff --check
pio run -e tbeam-emergency
pio run -e tbeam-emergency -t upload --upload-port /dev/ttyACM1
pio device monitor -p /dev/ttyACM1 -b 115200 | tee /tmp/emg-relay-b.log
```

## Interpretación de logs

- `EMG_APP_RX`: B procesó una alerta recibida.
- `Rebroadcast msg from ...`: B decidió preparar un reenvío.
- `EMG_RELAY_PRIORITY ... priority=110`: B consiguió verificar y promocionar la prioridad.
- `EMG_RELAY_EARLY`: B usará la ventana rápida (similar a ROUTER) para ese envío.
- `EMG_RELAY_KEEP`: B recibió una copia duplicada, pero conserva su copia ya pendiente de TX.
- `Started Tx (id=0x...)` y `Completed sending (id=0x...)`: B terminó transmitiendo la copia.

Un mensaje `EMG_RELAY_KEEP` **no es confirmación de TX**. Debe correlacionarse con `Started Tx` y `Completed sending` usando el mismo `MeshPacket.id`.

## Qué NO garantiza

No se puede prometer que B retransmita antes que A repita un SOS en todas las condiciones: las transmisiones dependen del tiempo de espera elegido aleatoriamente, interferencias, cola de TX, CAD, restricciones legales de tiempo de emisión y otros nodos.

**Para comparar alcance real**, coloca C al alcance de B pero fuera del alcance directo de A y registra qué rutas llegan. Comprueba también que la ocupación del canal no aumenta de forma excesiva.

## Prueba del script

`python3 meshtastic_emergency_relay_once/tests/test_apply.py`

Las pruebas solo validan el aplicador y sus anclajes sobre una estructura simulada. No sustituyen compilar con PlatformIO ni probar las T-Beam.
