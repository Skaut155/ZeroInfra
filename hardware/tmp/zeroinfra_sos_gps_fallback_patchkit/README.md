# ZeroInfra — SOS con posición de la T-Beam o del móvil

## Qué consigue

Un único `EMG1 v1 / PRIVATE_APP=256` que incluye la ubicación de acuerdo con esta prioridad:

1. Si la app conoce coordenadas válidas del **nodo propio conectado** (`MeshNode.hasPosition`), las utiliza.
2. Si no las conoce, consulta el **GPS/servicio de ubicación del móvil** (con permiso del usuario) y las inserta en el SOS.
3. Si ninguna fuente está disponible, envía el **SOS sin coordenadas**; no lo bloquea.

Ejemplos de texto dentro del mismo EMG1: `@41.38879,2.11296 SOS` o `SOS`.

**La funcionalidad se implementa en Flutter.** El firmware existente no puede leer por su cuenta el GPS del smartphone: el smartphone tiene que enviarlo como parte del SOS por BLE. El firmware EMG1 que ya tienes instalado transmite ese texto por LoRa, sin modificar la cabecera, el cifrado, `EmergencyWire.h`, `Router.cpp`, ni los mecanismos de prioridad, OPEN-SOS, retransmisión o ACK.

El paquete incluye una modificación **opcional** del firmware (`--firmware-trace`) para añadir `EMG_SOS_TX_GPS` al log serie cuando el teléfono envía un ALERT. Solo sirve para verificar que el payload del SOS contiene coordenadas. **No es necesaria para que funcione el GPS de respaldo.**

## Archivos

### Flutter (funcionalidad necesaria)

- `app/lib/data/location/sos_position_resolver.dart` (nuevo): decide qué posición usar. Obtiene ubicación actual del móvil mediante `geolocator` cuando no hay ubicación de la placa; limita los tiempos de espera y descarta coordenadas inválidas o antiguas del móvil.
- `app/lib/data/meshtastic/meshtastic_client.dart`: `sendSos()` llama al resolvedor, aplica la misma elección al EMG1 emitido y al `EmergencyAlert` local, e imprime `EMG_SOS_GPS_SOURCE` (`tbeam`, `phone`, `none`).
- `app/pubspec.yaml`: añade `geolocator` (`^14.1.2`, resoluble con Flutter del proyecto).
- `app/android/app/src/main/AndroidManifest.xml`: comprueba permisos `ACCESS_FINE_LOCATION` y `ACCESS_COARSE_LOCATION` (si ya existen, no los duplica).
- `app/ios/Runner/Info.plist`: añade explicación del permiso de ubicación si está presente el proyecto iOS.
- `app/test/data/sos_position_resolver_test.dart`: tres casos con proveedor de teléfono simulado (T-Beam, móvil, ninguno).

### Firmware (solo si usas `--firmware-trace`)

- `hardware/firmware-emergency/src/mesh/Router.cpp`: registra `EMG_SOS_TX_GPS` antes de enviar el ALERT local procedente de la API del teléfono; no modifica ni un byte transmitido.
- `hardware/firmware-emergency/src/modules/optional/Emergency/EmergencyGpsText.h`: reutiliza el archivo existente o lo añade si faltaba, para validar el prefijo `@lat,lon`.

El formato EMG1 **no identifica la procedencia** de las coordenadas. El origen (`tbeam` o `phone`) solo aparece en el log de Flutter. El registro del firmware demuestra los valores que llegan, no qué sensor los obtuvo.

## Aplicar el patchkit

Coloca la carpeta descomprimida en `~/UNI/Q7/zeroinfra_sos_gps_fallback_patchkit/`, junto al directorio `ZeroInfra`.

```bash
cd ~/UNI/Q7/ZeroInfra
git status --short

# 1. Comprobar SIN escribir:
python3 ../zeroinfra_sos_gps_fallback_patchkit/apply_patch.py . --show-diff

# 2. Aplicar cambio FUNCIONAL (Flutter):
python3 ../zeroinfra_sos_gps_fallback_patchkit/apply_patch.py . --apply

# 3. Dependencias, formato y validación:
cd app
flutter pub get
dart format lib/data/location/sos_position_resolver.dart \
  lib/data/meshtastic/meshtastic_client.dart \
  test/data/sos_position_resolver_test.dart
flutter test test/data/sos_position_resolver_test.dart
flutter analyze
flutter run
```

La aplicación **tiene que recompilarse/reinstalarse** en el teléfono: actualizar el firmware de las placas sin actualizar Flutter no proporcionaría el GPS del móvil.

### Opcional: diagnóstico del firmware

Si también quieres poder verificar por monitor serie las coordenadas salientes, vuelve a la raíz del proyecto y ejecuta:

```bash
cd ~/UNI/Q7/ZeroInfra
python3 ../zeroinfra_sos_gps_fallback_patchkit/apply_patch.py . \
  --firmware-trace --show-diff
python3 ../zeroinfra_sos_gps_fallback_patchkit/apply_patch.py . \
  --firmware-trace --apply

git -C hardware/firmware-emergency diff --check
cd hardware/firmware-emergency
pio run -e tbeam-emergency
pio device list
pio run -e tbeam-emergency -t upload --upload-port /dev/ttyACM0
```

Ajusta el puerto y entorno de compilación a tu T-Beam real (`tbeam-emergency-aging` si es esa variante). **Flashea solo si has aplicado el diagnóstico opcional.** El parche exige encontrar `EmergencyWire.h` y los anclajes concretos de `Router.cpp`; se detiene si no coinciden con tu checkout.

## Cómo comprobar desde terminal y móvil

Para pruebas en laboratorio con dos T-Beam, configuradas en la misma red LoRa y con antenas:

1. En A, conectada por BLE a la app ZeroInfra, ejecuta `flutter run` desde `app/` y pulsa SOS. Busca `EMG_SOS_GPS_SOURCE,source=tbeam` si la app tiene posición de la placa, o `source=phone` si no la tiene. `source=none` indica que no se pudo obtener ninguna.
2. Si activaste el diagnóstico del firmware, conecta A también por USB, **sin utilizar `meshtastic --info` simultáneamente**, y observa:

   ```bash
   pio device monitor -p /dev/ttyACM0 -b 115200
   ```

   Deberías ver `EMG_SOS_TX_GPS,origin=...,id=...,lat_e5=...,lon_e5=...` con coordenadas, o `EMG_SOS_TX_GPS,...,no_gps=1` si se envía sin ellas. No indica la procedencia de las coordenadas; el log de Flutter sí.
3. En B, puedes comprobar la recepción con el listener del patchkit GPS anterior (cierra primero cualquier monitor serie de B):

   ```bash
   source ~/meshtastic-test/bin/activate
   python3 ~/UNI/Q7/zeroinfra_gps_sos_option_a/tools/emg1_gps_cli.py \
      --port /dev/ttyACM1 --listen
   ```

   Alternativamente, desde la aplicación ZeroInfra conectada a B, comprueba que la alerta recibida muestra la posición correcta. El listener necesita `meshtastic` y `pypubsub` instalados en el Python activo.

### Casos de prueba importantes

- **Placa con GPS y posición recibida por Flutter**: debe salir `source=tbeam` y un `@lat,lon SOS`. El GPS del móvil no se consulta.
- **Placa sin posición en la app, móvil con servicios de ubicación y permisos**: debe salir `source=phone` y un `@lat,lon SOS` (las coordenadas del teléfono).
- **Sin posición de placa, sin permisos de ubicación o sin señal del móvil**: `source=none` y se envía `SOS` de todos modos.

Para simular el segundo caso en un laboratorio no uses un GPS falso en emergencias reales. Lo adecuado es una placa que todavía no haya proporcionado coordenadas a la app (por ejemplo, tras conectarse en interior). Si el nodo tiene una última posición guardada, la app seguirá dándole prioridad; ver la siguiente limitación.

## Limitaciones

- `MeshNode.hasPosition` **no indica la antigüedad del fix de la placa**. Este patchkit da prioridad a toda posición válida conocida de la T-Beam. Si necesitas que una posición antigua se trate como ausente, hay que añadir `positionFixAt` al modelo y propagar la hora válida de los mensajes `Position`; no debe usarse `lastHeard` como fecha de posición.
- La ubicación del móvil se solicita **en el momento del SOS**, no en segundo plano. Requiere que el usuario autorice permisos. El SOS nunca debe depender de una conexión a Internet.
- `LocationSettings.timeLimit = 7 s` y el permiso con límite de 8 s pueden retrasar ligeramente el envío cuando falta el GPS de la placa. Si fallan, se envía sin ubicación. La petición de permiso puede permanecer visible en el sistema aunque la app haya agotado su espera.
- Las coordenadas dentro de `EMG1` son texto en un único mensaje: no se genera otro `POSITION_APP` por LoRa y no se cambia `EmergencyWire.h`. `@lat,lon` tiene cinco decimales como formato, sin garantizar esa precisión en la medición.
- El parche **no modifica MQTT ni el envío de métricas al backend**. Este fallback se aplica al SOS; para utilizarlo también en las métricas MQTT, hay que integrar un proveedor común en `BackendReporter` de acuerdo con vuestro contrato JSON.
- El aplicador fue probado en una **maqueta de los anclajes del código y con pruebas C++ aisladas**. No hemos compilado el firmware real ni ejecutado Flutter sobre vuestro checkout privado. Ejecuta las pruebas indicadas antes de usarlo con el proyecto.
- Los archivos originales se copian a `.zeroinfra_sos_gps_backups/<UTC>/`. No subas las copias a Git. Añade el directorio a `.git/info/exclude` o exclúyelo manualmente al preparar el commit.

## Pruebas incluidas, sin hardware

```bash
cd ~/UNI/Q7/zeroinfra_sos_gps_fallback_patchkit
python3 test_patch.py
g++ -std=c++17 -Wall -Wextra -Werror -I. test_gps_prefix.cpp -o /tmp/test_gps_prefix
/tmp/test_gps_prefix
```
