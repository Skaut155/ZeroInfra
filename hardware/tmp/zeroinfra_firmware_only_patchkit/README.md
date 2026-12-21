# ZeroInfra — parche solo para el firmware

Este parche es incremental y **no toca** `app/`, `protos/`, `backend/` ni el publicador MQTT de Flutter.

## Qué hace

1. En `userPrefs.jsonc`, deja `USERPREFS_CONFIG_DEVICE_TELEM_UPDATE_INTERVAL = 300` segundos como **valor de fábrica** para nuevas placas o tras restablecer valores de fábrica. Este ajuste no sustituye a la configuración persistente que ya existe en las T-Beam.
2. Añade `tools/zeroinfra_configurar_tbeam.py` para configurar por USB una placa ya flasheada: telemetría habilitada, intervalo de 300 segundos, MQTT del nodo desactivado y Wi-Fi del nodo desactivado, manteniendo Bluetooth.
3. Opcionalmente permite `--set-altitude-flags` para incluir altitud MSL en los paquetes `POSITION_APP`, pero **reemplaza todos los flags actuales** (úsalo solo si has revisado la configuración previa). Por defecto, no los cambia.
4. Añade `docs/ZEROINFRA_FIRMWARE_MQTT_GPS.md` con las comprobaciones pertinentes.

**Lo que NO cambia**: EMG1, routing, cola TX, `protobufs/`, clases Dart, JSON MQTT, broker. El firmware Meshtastic 2.8.2 ya incorpora `PositionModule` con latitud, longitud, altitud y telemetría `LocalStats`. El backend recibe JSON desde Flutter; si Flutter descarta la altitud, este parche no puede arreglarlo.

## Aplicar sobre el firmware (no sobre la raíz de ZeroInfra)

Descomprime el ZIP en `~/UNI/Q7/`. Luego:

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
python3 ~/UNI/Q7/zeroinfra_firmware_only_patchkit/apply_firmware_only.py . --show-diff
python3 ~/UNI/Q7/zeroinfra_firmware_only_patchkit/apply_firmware_only.py . --apply

git diff --check
git diff -- userPrefs.jsonc
```

El aplicador **no requiere directorios `overlay`** y no sobrescribe herramientas que ya existan con contenido distinto. Si no reconociese la versión de `userPrefs.jsonc`, se detiene sin modificarla.

## Aplicar ajustes a una T-Beam ya configurada

No necesitas recompilar para cambiar los valores persistentes por USB. Con el cliente web desconectado del puerto:

```bash
cd ~/UNI/Q7/ZeroInfra/hardware/firmware-emergency
python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0
python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0 --apply
```

Comprueba:

```bash
meshtastic --port /dev/ttyACM0 --get telemetry.device_telemetry_enabled
meshtastic --port /dev/ttyACM0 --get telemetry.device_update_interval
meshtastic --port /dev/ttyACM0 --get mqtt.enabled
meshtastic --port /dev/ttyACM0 --get network.wifi_enabled
meshtastic --port /dev/ttyACM0 --get position.position_flags
```

La altitud en el GPS necesita una posición válida y que `position.position_flags` incluya `ALTITUDE | ALTITUDE_MSL`. Meshtastic puede añadir altitud MSL en `POSITION_APP` cuando los datos estén disponibles. **No se debe asumir que Flutter la conservará en el JSON**: eso requiere soporte en la app.

Si realmente quieres reemplazar los flags por los seis estándar de demostración, y has verificado los que había, utiliza:

```bash
python3 tools/zeroinfra_configurar_tbeam.py --port /dev/ttyACM0 --set-altitude-flags --apply
```

> Precaución: la publicación cada 5 minutos desde Flutter no obliga a enviar telemetría por LoRa cada 5 minutos. El intervalo de la placa puede verse limitado o escalado por Meshtastic. Un valor bajo aumenta el tráfico radioeléctrico. Si los contadores LocalStats llegan ya por BLE con suficiente frecuencia, se puede mantener un intervalo LoRa mayor.

## Compilación y Git

```bash
pio run -e tbeam-emergency
# Solo si quieres instalar el binario compilado:
pio run -e tbeam-emergency -t upload --upload-port /dev/ttyACM0
```

`userPrefs.jsonc` sirve de **valor de fábrica**: no se aplicará a una placa previamente configurada solo por volver a flashear. El script de configuración por USB sí modifica sus ajustes actuales.

```bash
git add userPrefs.jsonc tools/zeroinfra_configurar_tbeam.py docs/ZEROINFRA_FIRMWARE_MQTT_GPS.md
git commit -m "chore: configure ZeroInfra firmware telemetry defaults and node setup"
git push
cd ../..
git add hardware/firmware-emergency
git commit -m "chore: update ZeroInfra firmware submodule"
git push
```

No incluyas la carpeta `.zeroinfra_firmware_backups/` en ningún commit.
