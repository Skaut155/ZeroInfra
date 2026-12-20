# Cómo montar ZeroInfra desde cero

Guía para replicar el sistema completo: placas, backend y app. Cada paso enlaza la documentación detallada de su parte. Qué hace cada componente y por qué está diseñado así se explica en la memoria del proyecto.

## 0. Qué hace falta

| | Mínimo |
|---|---|
| Placas | 2 LilyGO T-Beam (ESP32 + LoRa 868 MHz + GPS) con antena. Con 3 o más se puede probar el multisalto. |
| Móviles | Android 7.0 o superior (API 24), uno por placa. iOS compila pero no se ha probado con la placa. |
| Ordenador | Linux con Git, Python 3, [PlatformIO](https://platformio.org/) y la CLI de Meshtastic (`pip install meshtastic`). |
| App | Flutter y Android SDK, como se explica en [`app/README.md`](../app/README.md). |
| Backend (opcional) | `kubectl` y `helm` con acceso a un clúster Kubernetes. Sin backend la malla y la app funcionan igual. |

## 1. Clonar el repositorio

El firmware es un submódulo. Su URL usa SSH; si no tienes clave SSH en GitHub, haz que Git use HTTPS antes de clonar:

```bash
git config --global url."https://github.com/".insteadOf git@github.com:
git clone --recurse-submodules https://github.com/Skaut155/ZeroInfra.git
cd ZeroInfra
```

## 2. Flashear las placas

El submódulo `hardware/firmware-emergency` ya contiene Meshtastic 2.8.2 con los parches del proyecto. Para preparar PlatformIO la primera vez, sigue [`hardware/flashing-esp32.md`](../hardware/flashing-esp32.md).

```bash
cd hardware/firmware-emergency
pio run -e tbeam-emergency                # compilar
pio device list                           # ver los puertos de las placas
pio run -e tbeam-emergency -t upload --upload-port /dev/ttyACM0
```

Repite el `upload` con el puerto de cada placa. Si no tienes permiso sobre el puerto: `sudo usermod -aG dialout "$USER"` y vuelve a iniciar sesión. La variante `tbeam-emergency-aging` añade la política experimental de *aging* de la cola; para el uso normal, `tbeam-emergency`.

## 3. Configurar las placas

Con cada placa conectada por USB (cambia `/dev/ttyACM0` por su puerto):

```bash
# Región europea (868 MHz)
meshtastic --port /dev/ttyACM0 --set lora.region EU_868

# Que use la posición del móvil: sin posición fija, posición exacta en el canal 0
# y emisión cada 5 minutos, al mismo ritmo que la app
meshtastic --port /dev/ttyACM0 --remove-position
meshtastic --port /dev/ttyACM0 --ch-index 0 --ch-set module_settings.position_precision 32
meshtastic --port /dev/ttyACM0 --set position.broadcast_secs 300
```

**Todas las placas deben compartir el mismo canal y clave.** Copia el canal de la primera a las demás:

```bash
meshtastic --port /dev/ttyACM0 --info | grep -i "channel url"   # en la primera placa
meshtastic --port /dev/ttyACM1 --seturl '<URL copiada>'          # en cada una de las demás
```

Comprueba la configuración con `meshtastic --port /dev/ttyACM0 --info`. Si `position_precision` del canal 0 vale 0, la placa no emite ninguna posición.

## 4. Backend (opcional)

Por defecto la app publica en el broker desplegado en las máquinas de la FIB (`nattech.fib.upc.edu:40375`). Para montar un backend propio, sigue «Installing from scratch» en [`backend/README.md`](../backend/README.md) y compila la app apuntando a él (paso 5).

## 5. Compilar e instalar la app

Prepara el entorno según [`app/README.md`](../app/README.md) y, con el móvil conectado por USB:

```bash
cd app
flutter pub get
flutter run                                   # backend por defecto
flutter run --dart-define=MQTT_HOST=<host> --dart-define=MQTT_PORT=<puerto>   # otro backend
flutter run --dart-define=MQTT_ENABLED=false  # sin backend
flutter run --dart-define=FAKE_MESH=true      # sin placas, con una malla simulada
```

Si el broker tiene la autenticación activada, añade `--dart-define=MQTT_USER=… --dart-define=MQTT_PASSWORD=…`. Las credenciales no se guardan nunca en el repositorio. Todas las opciones están en [`referencia/MQTT.md`](referencia/MQTT.md#opciones-de-compilación).

En el móvil hay que activar el Bluetooth y aceptar los permisos de «Dispositivos cercanos» y de ubicación.

## 6. Comprobar que todo funciona

1. **Vincular:** en la pestaña Nodos, busca la placa y pulsa «Vincular». Introduce el PIN que aparece en su pantalla. Debe aparecer la lista de nodos de la malla.
2. **Mensajes:** envía un mensaje de difusión desde el móvil A y comprueba que llega al B. El icono debe pasar a confirmado cuando otro nodo lo retransmite.
3. **Posición:** en el mapa de A aparece su propia posición en unos segundos (al aire libre o junto a una ventana). En el mapa de B, A aparece en un máximo de 5 minutos.
4. **SOS:** pulsa SOS en A. En B debe aparecer la alerta en la pestaña SOS y en el chat. Para verlo en la placa, abre su monitor serie y busca `EMG_APP_RX` (y `EMG_RELAY_PRIORITY` en una placa que retransmita):
   ```bash
   meshtastic --port /dev/ttyACM1 --set security.debug_log_api_enabled true
   pio device monitor -p /dev/ttyACM1 -b 115200
   ```
5. **Backend:** si el móvil tiene internet, la alerta aparece en Grafana en 30–90 segundos y las métricas del nodo cada 5 minutos. Para ver qué llega al broker:
   ```bash
   mosquitto_sub -h nattech.fib.upc.edu -p 40375 -t 'zeroinfra/#' -v
   ```

Sin la app también se pueden enviar y escuchar alertas desde el ordenador con [`hardware/testing-emg1-python-cli.md`](../hardware/testing-emg1-python-cli.md).

## 7. Tests automáticos

| Parte | Cómo |
|---|---|
| App (44 tests, sin placa ni red) | `cd app && flutter test` |
| Firmware (sin placa) | Los `tests/` de cada parche en `hardware/` (ver su documentación) |
| Backend (sin placas) | `backend/simulator/`, ver «Testing» en [`backend/README.md`](../backend/README.md#testing) |

## 8. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| La app no encuentra la placa | Bluetooth apagado o permisos denegados. En Android 11 o inferior, también la ubicación. |
| No aparece el diálogo del PIN (Xiaomi) | Llega como notificación; también se puede emparejar desde Ajustes → Bluetooth. Más casos en [`referencia/BLE.md`](referencia/BLE.md#problemas-frecuentes). |
| Los nodos no salen en el mapa | La placa no tiene posición: revisa el paso 3 (`position_precision` y `--remove-position`) y que el móvil tenga la ubicación activada. |
| Nada nuevo en Grafana | Ver «Troubleshooting» en [`backend/README.md`](../backend/README.md#troubleshooting). |
| `git clone` falla en el submódulo | Falta la configuración HTTPS del paso 1. |
