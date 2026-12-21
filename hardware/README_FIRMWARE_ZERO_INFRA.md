# ZeroInfra — Cambios del firmware y guía de testing

**Proyecto:** ZeroInfra · firmware Meshtastic personalizado para LilyGO T-Beam  
**Referencia de desarrollo:** Meshtastic `2.8.2.b48e1e0`  
**Actualización documental:** 9 de diciembre de 2026

Este README reúne los cambios descritos en `patchkit-01.md`, `patchkit-02.md`, `PLAN_CRISTINA_DEMO.md` y `README_GPS_apply.md`, y los pone en contexto con los parches posteriores del proyecto: **OPEN-SOS, diagnóstico de prioridad, relay-once, GPS por texto y configuración de telemetría**. Está pensado para guardarse en `hardware/README_FIRMWARE_ZERO_INFRA.md`.

> **Alcance de la comprobación:** los documentos y los patchkits describen la implementación prevista; **no equivalen a una auditoría del commit que hay flasheado en cada T-Beam**. Antes de atribuir una funcionalidad a una placa, comprueba los archivos, las macros de compilación y el binario instalado usando el apartado de testing. Algunas ampliaciones posteriores no aparecen en los dos primeros `patchkit-0X.md`.

## 1. Cambios realizados en el firmware

### 1.1. Protocolo de emergencias EMG1 (`PRIVATE_APP = 256`)

**Concepto.** Se ha añadido un protocolo de aplicación propio, `EMG1`, para distinguir las emergencias del chat convencional. **No sustituye la cabecera LoRa de Meshtastic ni crea otro canal radioeléctrico.** El puerto de aplicación `256` permite que ambos tipos de mensajes circulen por el mismo canal cifrado:

- Chat: `TEXT_MESSAGE_APP = 1`, payload UTF-8.
- SOS: `PRIVATE_APP = 256`, payload binario `EMG1`.
- Posición convencional: `POSITION_APP = 3`.

**Por qué se necesita.** El proyecto requiere identificador y gravedad de alerta, caducidad, confirmaciones, resolución y recuperación, algo que no proporciona un simple mensaje de texto.

**Estructura EMG1 v1:** `magic` (4 B), `version` (1 B), `kind` (1 B), `severity` (1 B), `flags` (1 B), `id` (4 B), `expiresUnix` (4 B) y `originNode` (4 B): **20 bytes**, seguidos de hasta **160 bytes UTF-8**. Los `ALERT` utilizan severidad 1, 2 o 3. En esta versión los tres niveles tienen la **misma prioridad radioeléctrica**, `ALERT = 110`.

**Archivos:**

- `src/modules/optional/Emergency/EmergencyWire.h`: estructura, tipos, codificación y validación EMG1.
- `src/modules/optional/Emergency/Emergency.h` y `Emergency.cpp`: inicialización del módulo, recepción y procesamiento.
- `src/modules/optional/Emergency/EmergencyConfig.h`: límites y parámetros.
- `platformio.ini`: activación en los entornos experimentales.

### 1.2. Gestión del ciclo de vida de una emergencia

**Concepto.** El firmware distingue cinco tipos de mensajes:

| Tipo | Código | Uso |
|---|---:|---|
| `ALERT` | 1 | Crear una emergencia. |
| `RECEIPT` | 2 | Confirmar que el **módulo** receptor procesó una alerta unicast que solicitaba recibo. |
| `RESOLVED` | 3 | Comunicar la resolución de una alerta previamente creada. |
| `FETCH` | 4 | Solicitar una alerta que otro nodo conserve en memoria. |
| `REPLAY` | 5 | Devolver una alerta almacenada al nodo solicitante. |

**Por qué se necesita.** Permite deduplicar una misma alerta, identificar su resolución y recuperar información recibida mientras otro nodo estaba desconectado. El `MeshPacket.id` sirve para la deduplicación del transporte; la pareja `(EMG1.originNode, EMG1.id)` identifica **la emergencia** aunque cambie el paquete de radio, por ejemplo durante un `REPLAY`.

Hay almacenamiento **volátil** de hasta **8 alertas**, con antigüedad limitada aproximadamente a una hora. No es una base de datos persistente. `RECEIPT` no significa que una persona haya leído el SOS, y **no se genera automáticamente para todos los broadcasts**. El `RESOLVED` no garantiza que la caché del firmware borre o marque todas las copias anteriores como resueltas: la app debe mantener ese estado.

**Archivos:** `Emergency.cpp`, `EmergencyConfig.h`, `EmergencyWire.h`.

### 1.3. OPEN-SOS: cualquier nodo válido puede solicitar ayuda

**Concepto.** La primera versión utilizaba `EMERGENCY_AUTHORIZED_ORIGINS[]`. El parche **OPEN-SOS** sustituyó esa lista por una validación de NodeNum: cualquier nodo con identificador válido puede emitir una alerta.

**Por qué se necesita.** No tiene sentido que una red de auxilio exija registrar manualmente a cada usuario antes de que pueda pedir socorro. **Permitir solicitar ayuda no equivale a confiar criptográficamente en quien la solicita**: un NodeNum se puede suplantar.

**Archivos:**

- `EmergencyConfig.h`: política de origen sin lista cerrada.
- `Emergency.cpp`: recepción y validaciones coherentes con OPEN-SOS.
- `EmergencyRelayPriority.h`: reconocimiento de orígenes válidos conservando el requisito de firma para los retransmisores.
- `src/mesh/Router.cpp`: clasificación de alertas locales.

**Estado anterior que NO debe reproducirse:** las instrucciones de `patchkit-01.md` y `patchkit-02.md` para rellenar una allowlist pertenecen al diseño anterior a OPEN-SOS.

### 1.4. Prioridad local `ALERT = 110`

**Concepto.** Cuando el nodo genera un `EMG1 ALERT` válido, el firmware puede asignarle la prioridad interna `meshtastic_MeshPacket_Priority_ALERT` (**110**). `HIGH = 100` y `ACK = 120` permiten comparar su posición relativa.

**Por qué se necesita.** Cuando hay varios paquetes pendientes, las solicitudes de auxilio deben poder adelantarse a tráfico ordinario. La prioridad **no es un campo de la cabecera LoRa** y no obliga a transmitir inmediatamente: siguen existiendo CAD, espera de radio y duty cycle.

**Archivos:**

- `src/mesh/Router.cpp`, `Router::sendLocal()`.
- `src/modules/optional/Emergency/EmergencyRelayPriority.h`, `promoteLocal()`.
- `src/mesh/MeshPacketQueue.cpp`, donde se ordenan/seleccionan paquetes.

**Importante para el testing:** si Flutter ya envía un `MeshPacket` con `priority=110`, observar ese valor **en el emisor** no demuestra por sí solo que `promoteLocal()` lo haya calculado.

### 1.5. Prioridad en retransmisores (*per-hop*)

**Concepto.** Un nodo intermedio vuelve a clasificar una copia del SOS antes de introducirla en su cola TX. Si la reconoce como `EMG1 ALERT`, puede descifrarla y Meshtastic **ha verificado** la firma XEdDSA de su origen, le asigna prioridad local **110**.

**Por qué se necesita.** El campo `priority` **no viaja por radio**. Sin reclasificación, un relay puede retransmitir una alerta como un paquete ordinario. La firma evita conceder prioridad privilegiada automáticamente a cualquier paquete que se autodenomine emergencia.

**Archivos:**

- `src/modules/optional/Emergency/EmergencyRelayPriority.h`: `eligible()`, `promoteRelay()` y validaciones de firma/origen.
- `src/mesh/NextHopRouter.cpp`, `NextHopRouter::perhapsRebroadcast()`: intenta promocionar la **copia destinada a retransmitirse**.
- `src/mesh/Router.cpp`: tratamiento local.
- `platformio.ini`: macro `EMERGENCY_PER_HOP_PRIORITY`.

**Limitación no resuelta solo con el diseño:** un paquete sin firma verificada, opaco, incompatible o demasiado grande para firmarse puede retransmitirse con prioridad normal, pero **no recibe necesariamente 110**. Es una funcionalidad experimental que exige comprobar el estado de la firma y los logs de B; no se debe dar por demostrada por el mero hecho de recibir un SOS.

### 1.6. Diagnóstico de prioridad y cola TX

**Concepto.** Se añadieron contadores y registros para observar las decisiones de cola y verificar si la clasificación del SOS sobrevive hasta la transmisión:

- `EMG_TXQ`: aceptados, rechazados, expulsados, cancelados, extracciones, ocupación máxima, espera media/máxima, inicios TX y actividad CAD.
- `EMG_RXQ`, `EMG_RELIABLE`: información de recepción y eventos de envío fiable/ACK/NAK cuando esas trazas estén habilitadas.
- `EMG_RELAY_DIAG`: evaluación del relay: `reason`, `sig_ok`, `prior_before`, `prior_after`, `promoted`.
- `EMG_RELAY_PRIORITY`: promoción conseguida a 110.
- `EMG_TXQ_DIAG`: entrada/salida de cola de paquetes con prioridad 110.

**Por qué se necesita.** Recibir `EMG_APP_RX` y ver `Rebroadcast msg` **no demuestra** que la prioridad se haya aplicado ni que el transceptor haya emitido el paquete. Es necesario correlacionar el **mismo `MeshPacket.id`** con `Started Tx` y `Completed sending`.

**Archivos:**

- `src/mesh/MeshPacketQueue.h` y `.cpp`: contadores, marcas de tiempo, cola y trazas.
- `src/mesh/RadioLibInterface.h` y `.cpp`: CAD, inicios TX y resumen periódico.
- `src/mesh/Router.cpp`: cola RX.
- `src/mesh/ReliableRouter.cpp`: ACK/NAK.
- `EmergencyRelayPriority.h` y `NextHopRouter.cpp`: inspección de la promoción.
- `platformio.ini`: `EMERGENCY_METRICS`, `EMERGENCY_PRIORITY_TRACE` si las defines están activadas.

**Interpretación:** `enqueue_attempt` no confirma aceptación en cola; `dequeue` tampoco confirma transmisión por radio. Los contadores `EMG_TXQ` son acumulados, no corresponden exclusivamente al último SOS.

### 1.7. *Aging* opcional de la cola

**Concepto.** Los paquetes ordinarios con prioridad menor que 100 obtienen una **prioridad efectiva**, únicamente para la selección del siguiente paquete, que aumenta un punto por cada 4 s de espera; como máximo +25 puntos y sin superar 99.

\[
P_{efectiva}=\min(99,\ P_{original}+\min(25,\lfloor t_{espera}/4s\rfloor))
\]

**Por qué se necesita.** Evita que mensajes normales antiguos queden indefinidamente detrás de otros mensajes normales más recientes. No permite adelantar paquetes `HIGH` (100), `ALERT` (110) ni `ACK` (120). No altera permanentemente `MeshPacket.priority`.

**Archivos:** `src/mesh/EmergencyQueuePolicy.h`, `src/mesh/MeshPacketQueue.h`, `src/mesh/MeshPacketQueue.cpp`, `platformio.ini`.

- `tbeam-emergency`: **sin aging**.
- `tbeam-emergency-aging`: **con aging**.

El cambio de orden al volver a evaluar la cola necesita validación con tráfico real.

### 1.8. Conservación de retransmisiones SOS y espera temprana (*relay-once*)

**Concepto.** Como ampliación posterior al segundo patchkit, se diseñaron dos reglas experimentales:

1. **`EMG_RELAY_KEEP`**: cuando B ya tiene una copia de `ALERT` pendiente y oye un duplicado retransmitido por otro nodo, **no cancela automáticamente su primera copia**. La deduplicación evita que el duplicado genere otra copia.
2. **`EMG_RELAY_EARLY`**: un SOS remoto broadcast **que ya tenga prioridad local 110** utiliza una ventana de retransmisión más temprana, parecida a la del rol `ROUTER`.

**Por qué se necesita.** En zonas con cobertura desigual, dos relays pueden alcanzar destinos distintos; cancelar sistemáticamente una copia podría reducir la cobertura. La espera temprana intenta disminuir el retraso de un SOS ya validado.

**Archivos:**

- `src/mesh/FloodingRouter.cpp`, `FloodingRouter::perhapsCancelDupe()`.
- `src/mesh/RadioInterface.cpp`, `RadioInterface::shouldRebroadcastEarlyLikeRouter()`.
- `platformio.ini`, `EMERGENCY_SOS_RELAY_ONCE` y `EMERGENCY_SOS_RELAY_EARLY`.

**Coste y límites:** puede aumentar el tráfico en una malla densa. No desactiva CAD, duty cycle, `hop_limit` ni garantiza transmisión en un plazo fijo. **La aceleración solo se aplica cuando el relay ya tiene prioridad 110.** El log `EMG_RELAY_KEEP` por sí solo no demuestra que la retransmisión haya salido por radio.

### 1.9. Coordenadas GPS dentro del mismo SOS (opción A)

**Concepto.** Las coordenadas se colocan como **texto dentro del payload EMG1 v1**, por ejemplo `@41.38879,2.11296 SOS`. No son campos nuevos de los 20 bytes de cabecera EMG1. La aplicación o una herramienta de pruebas construye el texto; el firmware lo transporta sin cambiar el protocolo.

**Por qué se necesita.** Una emergencia debe poder indicar el lugar de origen sin enviar una segunda trama independiente, manteniendo compatibilidad con el formato ya implementado por Flutter.

**Archivos del firmware:**

- `src/modules/optional/Emergency/EmergencyGpsText.h`: parser opcional del prefijo de coordenadas.
- `src/modules/optional/Emergency/Emergency.cpp`: registro `EMG_GPS_RX` para `ALERT`/`REPLAY` aceptados.
- `src/modules/optional/Emergency/EmergencyConfig.h`: `EMERGENCY_GPS_TEXT_TRACE` para activar/desactivar esos logs.
- **No** se modificó `EmergencyWire.h` para esta opción.

El registro usa `lat_e5` y `lon_e5` (grados × 100 000). El SOS **también puede enviarse sin GPS**. El parser de diagnóstico no convierte una coordenada malformada en motivo automático de rechazo de la alerta.

### 1.10. GPS estándar, telemetría y MQTT: reparto de responsabilidades

**Concepto.** Meshtastic ya proporciona `POSITION_APP` (latitud/longitud y altitud cuando existe y está habilitada) y telemetría/`LocalStats`. Se añadió una configuración de fábrica y una herramienta de configuración por USB para las T-Beam. **La placa no publica el JSON en MQTT**: lo hace Flutter por Internet usando la conexión del móvil.

**Por qué se necesita.** ZeroInfra centraliza las métricas de los últimos cinco minutos sin activar Wi-Fi del ESP32, que interferiría con la arquitectura BLE de las placas, y sin almacenar credenciales de EMQX en el firmware.

**Archivos del firmware:**

- `userPrefs.jsonc`: `USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL = 300` como **valor de fábrica**, no como una actualización automática de dispositivos existentes.
- `tools/zeroinfra_configurar_tbeam.py`: configuración explícita por USB de telemetría, MQTT/Wi-Fi y flags opcionales de altitud.
- `docs/ZEROINFRA_FIRMWARE_MQTT_GPS.md`: instrucciones y arquitectura.
- Los módulos originales Meshtastic de posición y telemetría siguen funcionando sin cambiar los esquemas `.proto`.

**Diferencia importante:** el intervalo `telemetry.device_update_interval = 300` afecta a la telemetría del nodo, pero **no garantiza** que Flutter reciba muestras nuevas de `LocalStats` exactamente cada 300 segundos. La publicación MQTT cada cinco minutos y los deltas de contadores corresponden a Flutter/backend. Los Protobuf Dart de `app/lib/generated/` tampoco son código C++ del firmware.

---

## 2. Testing paso a paso

### 2.1. Preparar el equipo y localizar los scripts

**Requisitos:** Debian/Linux, Python 3 con bibliotecas `meshtastic` y `pypubsub` para los clientes serie, PlatformIO (`pio`) y CLI `meshtastic` compatibles con el firmware; dos T-Beam para pruebas de enlace y preferiblemente **tres** para la prueba de priorización por salto. Utiliza **un canal privado de laboratorio**, la región y el preset correctos, y antenas adecuadas. No generes falsos SOS en mallas públicas.

Los ejemplos suponen:

```text
~/UNI/Q7/ZeroInfra/
└── hardware/
    ├── firmware-emergency/                # submódulo del firmware
    └── tools/                             # herramientas del plan de pruebas, si se instalaron
```

Las herramientas de otros ZIP pueden estar en `~/UNI/Q7/` o dentro de `hardware/` según dónde los descomprimiste. No supongas que están instaladas solo por aparecer en este documento. Localízalas:

```bash
cd ~/UNI/Q7/ZeroInfra
find hardware "$HOME/UNI/Q7" -type f \( \
  -name 'emergency_cli.py' -o \
  -name 'priority_probe.py' -o \
  -name 'emg1_gps_cli.py' -o \
  -name 'saturacion_controlada.py' -o \
  -name 'analizar_monitor_emg.py' -o \
  -name 'zeroinfra_configurar_tbeam.py' \) 2>/dev/null | sort -u
```

**Si falta una herramienta, extrae el ZIP correspondiente y conserva su estructura.** Las rutas de ejemplo de los apartados siguientes son las del patchkit original o su ubicación instalada.

En Debian, comprueba:

```bash
python3 --version
pio --version
meshtastic --version
python3 -c 'from pubsub import pub; import meshtastic; print("Bibliotecas OK")'
```

**No abras dos clientes USB a la vez sobre el mismo puerto:** `pio device monitor`, `meshtastic --info`, `emergency_cli.py --listen` y Flutter por USB no deben competir por `/dev/ttyACM*`. BLE y USB pueden coexistir, pero las pruebas deben indicar por qué interfaz estás observando cada evento.

### 2.2. Identificar las placas, el commit y las macros activas

Desde el firmware:

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
pio device list
git status --short
git rev-parse --short HEAD

grep -nE 'EMERGENCY_(ENABLE_MODULE|APP_PRIORITY|AGING|PER_HOP_PRIORITY|PRIORITY_TRACE|SOS_RELAY_ONCE|SOS_RELAY_EARLY|METRICS)' platformio.ini

grep -RnE 'EMG_APP_RX|EMG_GPS_RX|EMG_RELAY_DIAG|EMG_RELAY_KEEP|EMG_RELAY_EARLY|EMG_TXQ' src/mesh src/modules/optional/Emergency
```

Anota para cada placa: `/dev/ttyACM0` o `/dev/ttyACM1`, NodeNum `!xxxxxxxx`, versión, región, preset y commit. Los puertos serie pueden cambiar entre conexiones. Si la macro o el archivo correspondiente **no aparece**, el parche no está necesariamente incorporado a esa copia del firmware.

Con el monitor serie cerrado en A:

```bash
meshtastic --port /dev/ttyACM0 --info
meshtastic --port /dev/ttyACM0 --get lora.region
meshtastic --port /dev/ttyACM0 --get lora.modem_preset
```

Para `--origin` en las herramientas, transforma el Node ID mostrado como `!82e09b4e` en el entero hexadecimal `0x82e09b4e` **sin cambiar sus dígitos**.

### 2.3. Compilar, flashear y comprobar el arranque

**Sin aging:**

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
pio run -e tbeam-emergency
```

**Con aging, para una prueba separada:**

```bash
pio run -e tbeam-emergency-aging
```

Tras `SUCCESS`, instala **exactamente** el entorno que hayas compilado. Ejemplo para B:

```bash
pio run -e tbeam-emergency -t upload --upload-port /dev/ttyACM1
pio device monitor -p /dev/ttyACM1 -b 115200
```

No utilices `tbeam-emergency-aging` para compilar y luego `tbeam-emergency` para subir: estarías probando un binario distinto. Después de flashear, revisa que los logs de arranque correspondan al firmware esperado. Repite en los nodos necesarios.

### 2.4. Configurar GPS, telemetría y Bluetooth

Detén el monitor serie antes de usar la CLI. Primero **consulta** la configuración:

```bash
meshtastic --port /dev/ttyACM0 --get telemetry.device_telemetry_enabled
meshtastic --port /dev/ttyACM0 --get telemetry.device_update_interval
meshtastic --port /dev/ttyACM0 --get position.position_flags
meshtastic --port /dev/ttyACM0 --get mqtt.enabled
meshtastic --port /dev/ttyACM0 --get network.wifi_enabled
meshtastic --port /dev/ttyACM0 --get bluetooth.enabled
```

Si has instalado `zeroinfra_firmware_only_patchkit` en el submódulo, utiliza **primero el dry-run**:

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0
```

Revisa los comandos y ejecuta con `--apply` solo si son los deseados:

```bash
python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0 --apply
```

Esta herramienta intenta activar telemetría a **300 segundos** y desactivar MQTT/Wi-Fi del nodo; no cambia automáticamente los flags de altitud. **No es lo mismo que publicar MQTT cada 5 minutos desde Flutter.** En una placa ya configurada, cambiar `userPrefs.jsonc` y reflashear no garantiza actualizar estos parámetros persistentes.

Para una **demo estática** existe también, si se instaló, `hardware/tools/configurar_placa_demo.py`:

```bash
cd ~/UNI/Q7/ZeroInfra
python3 hardware/tools/configurar_placa_demo.py \
  --port /dev/ttyACM0 --fixed-position \
  --lat 41.38879 --lon 2.11296 --alt 100

# Solo tras revisar el dry-run; configura realmente la placa:
python3 hardware/tools/configurar_placa_demo.py \
  --port /dev/ttyACM0 --fixed-position \
  --lat 41.38879 --lon 2.11296 --alt 100 --apply
```

Las coordenadas son **datos de prueba**. Al volver a un ensayo en movimiento, **desactiva** la posición fija:

```bash
python3 hardware/tools/configurar_placa_demo.py \
  --port /dev/ttyACM0 --restore-gps --apply
```

**Altitud:** revisa los flags antes de usar `--set-altitude-flags` o `--include-altitude`, porque estas herramientas pueden sustituir otros flags activos. La presencia de altitud en el Protobuf no garantiza que Flutter la incluya en el JSON del backend.

**BLE:** conecta el móvil a la T-Beam y busca en el monitor `BLE incoming connection`, `Pairing complete`, `BluetoothStatus CONNECTED`, `Client wants config` y `Config Send Complete`. Para diagnosticar pérdidas de conexión, busca `BLE disconnected`, `BluetoothStatus DISCONNECTED` y `bonded=1`. Si estás comparando el bonding de una placa específica, registra el evento de conexión y reconexión antes de borrar emparejamientos.

### 2.5. Probar primero el chat convencional y la recepción LoRa

Usa A como emisor `/dev/ttyACM0` y B como receptor `/dev/ttyACM1`.

**Terminal B:**

```bash
pio device monitor -p /dev/ttyACM1 -b 115200
```

**Terminal A:**

```bash
meshtastic --port /dev/ttyACM0 --sendtext 'PRUEBA CHAT ZERO INFRA'
```

En B, localiza `Lora RX`, `decoded message (...Portnum=1...)` y, si retransmite, `Rebroadcast msg`, `Started Tx` y `Completed sending` con el **mismo ID**. Esto verifica el enlace básico, no EMG1.

### 2.6. Enviar y recibir un SOS EMG1 (`ALERT`)

Para esta prueba utiliza el `emergency_cli.py` del **primer patchkit**. Supongamos que lo descomprimiste en `~/UNI/Q7/meshtastic_emergency_patchkit/`. Sustituye `0x82e09b4e` por el NodeNum real de A.

**Terminal A, previsualizar sin emitir:**

```bash
python3 ~/UNI/Q7/meshtastic_emergency_patchkit/tools/emergency_cli.py \
  --port /dev/ttyACM0 --mode alert \
  --origin 0x82e09b4e --severity 3 \
  --text 'SOS TEST' 
```

**Terminal A, transmitir realmente:**

```bash
python3 ~/UNI/Q7/meshtastic_emergency_patchkit/tools/emergency_cli.py \
  --port /dev/ttyACM0 --mode alert \
  --origin 0x82e09b4e --severity 3 \
  --text 'SOS TEST' --send
```

**Terminal B:** mantén `pio device monitor` y busca:

```text
[RadioIf] Lora RX (...)
[Router] decoded message (...Portnum=256...)
EMG_APP_RX,kind=1,origin=...,from=...,id=...,severity=3
Rebroadcast msg from ...               # Solo si B decide preparar relay
Started Tx (id=0x...)                  # Solo si realmente inicia relay
Completed sending (id=0x...)           # Solo si completa la TX
```

Como alternativa de **decodificación desde Python**, detén el monitor en B (Ctrl+C) y ejecuta:

```bash
python3 ~/UNI/Q7/meshtastic_emergency_patchkit/tools/emergency_cli.py \
  --port /dev/ttyACM1 --listen
```

El listener puede recibir mensajes que estaban pendientes de descarga para el cliente; no tomes el instante de impresión como hora exacta de recepción por radio. No abras `--listen` y `pio device monitor` simultáneamente sobre B.

**OPEN-SOS:** repite con una tercera placa cuyo NodeNum nunca hayas incluido en una lista. Debe poder originar una alerta válida; no confundas recepción con autenticación criptográfica.

### 2.7. Enviar `RESOLVED` y diferenciar recibos

El script permite `RESOLVED`, reutilizando **el mismo `EMG1.id`** que imprimió al generar el `ALERT`:

```bash
python3 ~/UNI/Q7/meshtastic_emergency_patchkit/tools/emergency_cli.py \
  --port /dev/ttyACM0 --mode resolved \
  --origin 0x82e09b4e --id 0x49dbb042 \
  --text 'Emergencia resuelta' --send
```

**Antes de ejecutar**, sustituye `0x49dbb042` (identificador de ejemplo) por el `ALERT_ID` real que imprimió tu envío anterior. En B deberá aparecer `EMG_APP_RX,kind=3,...` con el **mismo `EMG1.id`** y un `MeshPacket.id` nuevo.

`ROUTING_APP` (`Portnum=5`) es el mecanismo de ACK/errores del routing de Meshtastic. Un `Generate implicit ack` tras escuchar a otro retransmisor **no equivale** a un `EMG1 RECEIPT`: para estudiar este último usa `ALERT` unicast con `--destination !xxxxxxxx --receipt --send`, y confirma en la aplicación o listener que se procesa el tipo `kind=2`. Los recibos están sujetos a condiciones de canal y temporización.

### 2.8. Recuperación de alertas: `FETCH` y `REPLAY`

Esta prueba requiere que B haya recibido y conservado en RAM una alerta previa de A, y que C conozca su dirección (`!bbbbbbbb`). **No uses el mismo puerto USB simultáneamente para monitor y cliente Python**.

1. Envía un `ALERT` desde A con `--send` y anota el `EMG1.id` y `originNode` que aparecen en la CLI. Comprueba en B `EMG_APP_RX`.
2. Desde C solicita a B una alerta almacenada; puedes pedir la más reciente sin especificar un ID:

```bash
python3 ~/UNI/Q7/meshtastic_emergency_patchkit/tools/emergency_cli.py \
  --port /dev/ttyACM2 --mode fetch --destination '!bbbbbbbb' --send
```

3. Sustituye `!bbbbbbbb` por el Node ID **real de B** y comprueba en C (`--listen`) que llega un `EMG1` de tipo `REPLAY` (`kind=5`) con el origen y el identificador de la alerta original. Si no se recupera, revisa caducidad, reinicios, límite de ocho entradas y que la petición llegue a B.

Este test comprueba recuperación de aplicación, **no** que todos los nodos puedan reconstruir el historial completo. Para obtener el mensaje desde el cliente que hizo el `FETCH`, cierra primero su proceso de envío y abre `--listen` en ese puerto, si necesitas recibir los datos pendientes.

### 2.9. SOS con GPS en el mismo mensaje

Si tienes extraído `zeroinfra_gps_sos_option_a`, usa `emg1_gps_cli.py`. Esta prueba **inyecta coordenadas de ejemplo** en el texto; no comprueba por sí sola el receptor GPS físico de la placa.

**Terminal A, sin transmitir:**

```bash
python3 ~/UNI/Q7/zeroinfra_gps_sos_option_a/tools/emg1_gps_cli.py \
  --port /dev/ttyACM0 --origin 0x82e09b4e \
  --lat 41.38879 --lon 2.11296 \
  --text 'SOS GPS test'
```

**Terminal A, con transmisión:**

```bash
python3 ~/UNI/Q7/zeroinfra_gps_sos_option_a/tools/emg1_gps_cli.py \
  --port /dev/ttyACM0 --origin 0x82e09b4e \
  --lat 41.38879 --lon 2.11296 \
  --text 'SOS GPS test' --send
```

**Terminal B:**

```bash
pio device monitor -p /dev/ttyACM1 -b 115200
```

Comprueba `EMG_APP_RX,kind=1` y, si el parche de diagnóstico GPS está instalado y habilitado, `EMG_GPS_RX,...lat_e5=4138879,lon_e5=211296`.

Si solo aparece `EMG_APP_RX`, el SOS puede haber llegado perfectamente: revisa `EmergencyGpsText.h`, `EMERGENCY_GPS_TEXT_TRACE` y el formato de texto antes de concluir que falla LoRa.

### 2.10. Prioridad 110 en el nodo intermedio (prueba crítica)

**Para evaluar la propagación real, usa tres placas:** A origina el SOS, B retransmite, C recibe. Configura la prueba para comprobar que C recibe mediante B, no directamente desde A, manteniendo los límites legales. Asegúrate de que B tenga el firmware con `EMERGENCY_PER_HOP_PRIORITY` y, para diagnóstico, `EMERGENCY_PRIORITY_TRACE`.

**Terminal B, capturar y guardar el monitor:**

```bash
pio device monitor -p /dev/ttyACM1 -b 115200 | tee /tmp/emg_b_priority.log
```

**Terminal A, enviar una alerta corta:**

```bash
python3 ~/UNI/Q7/meshtastic_emergency_priority_diagnostics/tools/priority_probe.py send \
  --port /dev/ttyACM0 --origin 0x82e09b4e \
  --text 'SOS PRIORIDAD' --severity 3

python3 ~/UNI/Q7/meshtastic_emergency_priority_diagnostics/tools/priority_probe.py send \
  --port /dev/ttyACM0 --origin 0x82e09b4e \
  --text 'SOS PRIORIDAD' --severity 3 --send
```

Detén el monitor en B con Ctrl+C y analiza:

```bash
python3 ~/UNI/Q7/meshtastic_emergency_priority_diagnostics/tools/priority_probe.py \
  analyze /tmp/emg_b_priority.log
```

**Qué significa cada resultado:**

| Registro en B | Conclusión que permite |
|---|---|
| `EMG_APP_RX` | B ha procesado EMG1. |
| `Rebroadcast msg` | B ha preparado un reenvío. |
| `EMG_RELAY_DIAG,...sig_ok=0` | No consta firma verificada; **no** afirmar prioridad por salto. |
| `EMG_RELAY_DIAG,...promoted=1,prior_after=110` | Se ha aplicado 110 a la copia del relay. |
| `EMG_TXQ_DIAG,stage=dequeue,...priority=110` | La copia ha salido de la cola con 110. |
| `Started Tx` + `Completed sending` del **mismo paquete** | B lo ha transmitido por LoRa. |
| C recibe ese paquete y está fuera de alcance de A | Evidencia del funcionamiento multihop. |

Si **no aparece** `EMG_RELAY_DIAG`, puede faltar la macro de compilación, el parche de diagnóstico o la creación de la copia retransmisible. **No asumas que los relays elevan siempre la prioridad.**

### 2.11. Comprobar `relay-once`, duplicados y retransmisión temprana

En B, mientras capturas un SOS:

```bash
grep -E 'EMG_RELAY_KEEP|EMG_RELAY_EARLY|Ignore dupe incoming msg|Rebroadcast msg|Started Tx|Completed sending' /tmp/emg_b_priority.log
```

- `Ignore dupe incoming msg`: Meshtastic detectó una copia redundante.
- `EMG_RELAY_KEEP`: B conservó su primera retransmisión pendiente en lugar de cancelarla al escuchar una copia.
- `EMG_RELAY_EARLY`: B seleccionó la ventana de espera temprana para un paquete localmente priorizado a 110.
- `Started Tx` / `Completed sending`: verifica si esa copia finalmente salió por radio.

La ausencia de `KEEP` no implica necesariamente fallo: **solo aparece si ocurre el escenario específico de recibir un duplicado mientras la copia sigue en la cola**. La ausencia de `EARLY` puede deberse a que no se obtuvo prioridad 110.

### 2.12. Pruebas de cola, saturación moderada y aging

La herramienta instalada por el plan de pruebas es `hardware/tools/saturacion_controlada.py`. **Por defecto no emite nada**: hace una simulación y escribe CSV; necesita `--send` para usar la radio.

**Terminal A, revisar comandos y escenario:**

```bash
cd ~/UNI/Q7/ZeroInfra
python3 hardware/tools/saturacion_controlada.py \
  --port /dev/ttyACM0 --mode text --rate 2 --minutes 1
```

**Terminal A, carga real controlada en canal privado:**

```bash
python3 hardware/tools/saturacion_controlada.py \
  --port /dev/ttyACM0 --mode text --rate 2 --minutes 1 \
  --csv /tmp/carga_texto_2por_min.csv --send
```

El nombre del CSV es orientativo: el ejemplo dura **1 minuto** y genera aproximadamente **2 mensajes**. Para una segunda ronda, ajusta `--rate 4` o `--rate 6` manteniendo la duración y vigilando el tiempo en aire. En entornos saturados reduce el ritmo si aparecen demasiados rechazos, CAD ocupado o límites regionales.

**Prueba EMG1 de laboratorio**, solo si el script está instalado y utilizas un canal aislado:

```bash
python3 hardware/tools/saturacion_controlada.py \
  --port /dev/ttyACM0 --mode emg1 \
  --origin 0x82e09b4e --rate 2 --minutes 1 \
  --confirmed-lab --send
```

Haz primero una ronda con `tbeam-emergency`, y otra **con el mismo escenario** tras instalar `tbeam-emergency-aging` en los nodos pertinentes. Registra `EMG_TXQ` (`wait_avg_ms`, `wait_max_ms`, `canceled`, `evicted`, `rejected`), `EMG_RELAY_DIAG`, CAD y tiempos de `Started Tx`/`Completed sending`.

En la receptora B, captura y analiza:

```bash
pio device monitor -p /dev/ttyACM1 -b 115200 | tee /tmp/monitor_B.log
# Detén con Ctrl+C antes de analizar el archivo.

python3 hardware/tools/analizar_monitor_emg.py \
  /tmp/monitor_B.log --csv /tmp/resultado_B.csv
```

El script resume eventos e IDs; no calcula por sí solo un PDR extremo a extremo fiable. Para ello cruza los IDs emitidos en A con los recibidos en C, y calcula `recibidos_únicos / enviados_únicos × 100`.

**No afirmar que aging mejora el rendimiento por una sola captura**: compara varias repeticiones, con mismas distancias, SF, banda, longitud del mensaje y carga.

### 2.13. Verificación BLE → Flutter → MQTT (solo comprobación de integración)

Este test confirma que las métricas y la posición se hacen visibles fuera de la placa. **No requiere activar MQTT del ESP32**.

1. Conecta Flutter por BLE, comprueba `BluetoothStatus CONNECTED` y que llegan `Position` y `LocalStats`.
2. Busca en los logs de Flutter `EMG1 recibido:` / `EMG1 enviado: kind=` para distinguir aceptados, repetidos, caducados y resoluciones.
3. Verifica que la **app**, no el firmware, publica métricas de ventana cada 300 s en `zeroinfra/nodes/<node_id>/metrics` y alertas inmediatas en `zeroinfra/nodes/<node_id>/alerts`.
4. Comprueba en el broker `nattech.fib.upc.edu:40375` con una suscripción autorizada, por ejemplo:

```bash
mosquitto_sub -h nattech.fib.upc.edu -p 40375 \
  -u 'USUARIO_EMQX' -P 'CLAVE_EMQX' \
  -t 'zeroinfra/nodes/+/metrics' -v
```

Los valores de usuario y contraseña son **marcadores**, no credenciales reales. Usa la configuración TLS acordada por el backend si está habilitada; evita exponer contraseñas en pantallas compartidas e historial de terminal. El hecho de recibir JSON en MQTT no demuestra automáticamente que Grafana haya actualizado el panel.

### 2.14. Pruebas unitarias locales de los patchkits (opcionales)

Si conservas los ZIP originales **extraídos con sus carpetas**, puedes comprobar la lógica de los parches sin T-Beam. Los nombres de las carpetas son los originales de los paquetes y podrían diferir de los que has guardado en `hardware/`:

```bash
# Pruebas del formato base EMG1 (si está extraído el primer ZIP):
cd ~/UNI/Q7/meshtastic_emergency_patchkit
python3 tests/test_patch_anchors.py
python3 tests/test_cli.py
g++ -std=c++17 -Wall -Wextra -Werror \
  tests/test_wire.cpp -o /tmp/emergency-wire-test
/tmp/emergency-wire-test

# Sobre firmware con OPEN-SOS (política de origen):
python3 ~/UNI/Q7/meshtastic_emergency_open_sos_patchkit/tests/run_tests.py \
  ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency

# Diagnóstico de prioridad sobre el firmware:
python3 ~/UNI/Q7/meshtastic_emergency_priority_diagnostics/tests/run_tests.py \
  ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency

# Pruebas aisladas del parser GPS:
cd ~/UNI/Q7/zeroinfra_firmware_gps_trace
python3 tests/test_applicator.py
g++ -std=c++17 -Wall -Wextra -Werror \
  -Ioverlay/src/modules/optional/Emergency \
  tests/test_gps_text.cpp -o /tmp/test_emg_gps_text
/tmp/test_emg_gps_text
```

Si no tienes esas carpetas, **no ejecutes estos comandos hasta localizarlas o extraerlas**. Una prueba unitaria de un header con mocks no confirma compilación PlatformIO ni comportamiento RF.

### 2.15. Guardar resultados y actualizar el submódulo

Registra por experimento: `commit` exacto, placa, NodeNum, región, preset/SF, canal, longitud del paquete, `MeshPacket.id`, `EMG1.id`, tiempo de radio, RSSI/SNR, pérdidas, retransmisiones, tiempo de cola y si se verificó la prioridad 110 en B.

Después de comprobar el trabajo, si existen cambios propios en el firmware:

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
git status
git diff --check
# Añade solo los archivos revisados, evitando directorios de backups.
git add -p  # Selecciona solo los cambios del firmware que quieres publicar
# Si has añadido cambios del firmware y ya están preparados:
git diff --cached --stat
git commit -m 'chore: update tested emergency firmware'
git push

cd ../..
git add hardware/firmware-emergency hardware/README_FIRMWARE_ZERO_INFRA.md
git commit -m 'docs: consolidate emergency firmware and testing guide'
git push
```

**Si únicamente añades este README al repositorio principal**, no tienes que crear ningún commit nuevo en el submódulo ni cambiar el puntero al firmware; basta con añadir `hardware/README_FIRMWARE_ZERO_INFRA.md` desde la raíz de ZeroInfra. `git add -p` permite seleccionar las diferencias; para archivos nuevos utiliza `git add ruta/del/archivo`. No hagas un commit vacío si no hay modificaciones en el submódulo.

---

### 2.16. Limitaciones que deben quedar claras en la demostración

- **Tamaño máximo en radio:** 255 bytes para el paquete Meshtastic completo, incluidos **16 bytes** de cabecera de radio. El mensaje EMG1 v1 añade **20 bytes** de cabecera dentro del contenido, más texto y sobrecarga variable Protobuf/cifrado/firma. Un SOS corto puede caber y aun así **no llevar firma**; comprueba `sig_ok`.
- **Prioridad por salto:** requiere que el relay realmente pueda clasificar y verificar el mensaje; ni todos los nodos ni todos los paquetes tendrán 110.
- **Managed flooding:** un relay puede decidir retransmitir y después cancelar o conservar la copia según la política y los duplicados. Solo `Completed sending` confirma que completó su TX; no que otro nodo recibiera.
- **Aging:** solo altera la selección local de paquetes con prioridad inferior a 100 y **no elimina** por completo la espera prolongada si hay tráfico continuo de mayor prioridad.
- **Duty cycle:** `EU_868` y `EU_433` se configuran con un 10 % en Meshtastic para sus bandas correspondientes; la transmisión de todos los mensajes y retransmisiones debe respetar el presupuesto, con potencia y región correctas.
- **GPS y MQTT:** el log `EMG_GPS_RX` verifica lectura de coordenadas de un SOS, no un GPS físico actualizado ni una publicación MQTT. Esta última la hace Flutter y debe verificarse por separado.
- **Uso previsto:** implementación experimental y académica; no es un sistema certificado de socorro ni debe utilizarse como único medio para emergencias reales.