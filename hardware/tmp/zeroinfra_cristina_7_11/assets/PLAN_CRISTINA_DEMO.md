# ZeroInfra · Preparación de placas y pruebas (7–11 de diciembre de 2026)

Basado en `PARA_CRISTINA.md` de Shiqi y el plan conjunto. La publicación MQTT y el procesamiento `LocalStats` en Flutter son trabajo ya adelantado por Shiqi. **Este parche no edita su código**. El firmware EMG1 tampoco necesita una modificación C++ para la integración con MQTT.

## Qué tengo que dejar preparado

- **Placas:** registrar nombre/NodeNum, puerto y commit exacto del submódulo firmware utilizado. Configurar y comprobar la telemetría de dispositivo y, solo para la demo estática, la posición fija y precisión del canal 0.
- **BLE:** comprobar emparejamiento, reconexión y recepción de `LocalStats`. Investigar el dispositivo `FCE8C0` que no conserva el bonding. Comparar `BluetoothStatus`, `Pairing complete`, `bonded=1` y `BLE disconnected` en el monitor; no borrar el emparejamiento sin guardar antes los datos de la prueba.
- **Saturación:** enviar tráfico controlado desde una placa, generar logs CSV y estudiar `EMG_TXQ`, `EMG_RELAY_PRIORITY`, `EMG_RELAY_DIAG`, `Started Tx`, `Completed sending` y ACK.
- **Campo:** fijar roles y distancias, registrar mensajes transmitidos/recibidos, saltos, RSSI/SNR, tiempos, pérdidas y retransmisiones. Medir sin y con carga normal.
- **Memoria:** documentar formato EMG1, prioridades, limitaciones de firma, aging y comparación de rendimiento.

## Diferencia clave: cada cinco minutos

Shiqi publica métricas de la aplicación en EMQX cada **300 segundos**. La T-Beam puede enviar `LocalStats` a la API del móvil con una periodicidad diferente del intervalo de la *telemetría difundida por LoRa*. Poner `telemetry.device_update_interval = 300` no garantiza que Flutter reciba un `LocalStats` nuevo exactamente cada 300 segundos. Verificarlo en la aplicación y en el monitor antes de sacar conclusiones.

Los contadores `num_tx_relay` y `num_tx_dropped` son acumulados. Al agregarlos en una ventana de 5 minutos, Flutter/backend deben calcular diferencias entre muestras y tratar reinicios o reinicializaciones. La ocupación de canal es un porcentaje, no un contador: no calcular su delta.

## Arquitectura: el nodo NO publica en EMQX

`T-Beam ←BLE→ Flutter → datos móviles/Wi-Fi → EMQX:40375 → mqtt2prometheus → Prometheus → Grafana`.

**No activar Wi-Fi del ESP32 ni MQTT del firmware.** La app debe mantener BLE. No copiar credenciales MQTT a la placa ni al repositorio. La ruta histórica al "gateway" en diagramas viejos debe revisarse en la documentación del equipo: el backend actual recibe publicaciones de Flutter.

## Instalación del patch en el repo

Desde `~/UNI/Q7`:

```bash
python3 apply_cristina_plan.py ZeroInfra             # inspección, sin cambios
python3 apply_cristina_plan.py ZeroInfra --apply     # añade solo herramientas y documentación
```

Para validar los scripts nuevos:

```bash
python3 ZeroInfra/hardware/tools/configurar_placa_demo.py --help
python3 ZeroInfra/hardware/tools/saturacion_controlada.py --help
python3 ZeroInfra/hardware/tools/analizar_monitor_emg.py --help
```

El aplicador **no escribe** directamente en una T-Beam. Debes ejecutar la configuración por cada puerto serie y con `--apply`, después de haber desconectado `pio device monitor`/Flutter del mismo dispositivo.

## Configuración de la T-Beam de laboratorio

Primero identificar cada placa y anotar su versión:

```bash
meshtastic --port /dev/ttyACM0 --info
meshtastic --port /dev/ttyACM0 --get telemetry.device_telemetry_enabled
meshtastic --port /dev/ttyACM0 --get telemetry.device_update_interval
meshtastic --port /dev/ttyACM0 --get position.position_flags
meshtastic --port /dev/ttyACM0 --get bluetooth.enabled
```

Para preparar la T-Beam, **primero dry-run**:

```bash
python3 ZeroInfra/hardware/tools/configurar_placa_demo.py --port /dev/ttyACM0 \
  --fixed-position --lat LAT_DE_PRUEBA --lon LON_DE_PRUEBA --alt ALTITUD_DE_PRUEBA
```

Sustituye los marcadores por números reales y revisa el resultado. Cuando sea correcto, añade `--apply`. La utilidad enviará comandos para activar telemetría a 300 s, desactivar Wi-Fi/MQTT de la placa y establecer la posición estática con precisión de canal 0 igual a 32 bits. Separa comandos para permitir reinicios del ESP32. No hay IP/contraseña MQTT en este script.

**Importante:** una posición fija en la placa no debe usarse como GPS real cuando la persona se mueve. Para volver a la posición del receptor GPS:

```bash
python3 ZeroInfra/hardware/tools/configurar_placa_demo.py --port /dev/ttyACM0 --restore-gps --apply
```

Para incluir altitud en mensajes estándar de posición, revisar `position.position_flags`. Opcionalmente `--include-altitude` envía `--pos-fields ALTITUDE ALTITUDE_MSL`; esto puede sustituir otros flags activos. No aplicarlo sin revisarlos. La altitud no se añade automáticamente a la cabecera EMG1 ni a los JSON MQTT.

## Verificación con Flutter

- Conectar el móvil a cada nodo por BLE y comprobar `BluetoothStatus CONNECTED` / `Config Send Complete` en el monitor.
- Confirmar que Flutter recibe los `LocalStats` con `num_tx_relay`, `num_tx_dropped` y `channel_utilization`, junto con la hora de recepción de cada muestra.
- Buscar en `flutter run` o `adb logcat`: `EMG1 recibido:` y `EMG1 enviado: kind=`. Los estados de recepción incluyen `aceptada`, `descartada (repetida)`, `descartada (caducada)` y `alerta cancelada`.
- Correlacionar IDs EMG1, IDs de paquete Meshtastic y tiempos con los logs del firmware. Un ACK de routing no equivale a un `RECEIPT` EMG1.
- Comprobar la publicación MQTT desde la app **sin utilizar el MQTT del nodo**.

## Saturación: protocolo reproducible

1. Dos o tres T-Beam, misma banda y mismo canal *privado de laboratorio*; anotar firmware y posiciones.
2. Abrir `pio device monitor` sobre la receptora y guardar un archivo con `tee` o redirigir una captura; no abrir el mismo puerto simultáneamente con Python.
3. Enviar primero tráfico normal a 2 mensajes/min durante 1 minuto; repetir con 4 y 6 mensajes/min, comprobando duty cycle y CAD. No forzar tasas que incumplan límites de la región ni saturar mallas públicas.
4. Enviar una alerta EMG1 aislada y medir cuánto tarda frente a mensajes normales en espera. Para modo EMG1, la herramienta exige `--confirmed-lab`.
5. Registrar: tamaño, `MeshPacket.id`, `EMG1.id`, `EMG_TXQ.wait_avg_ms`, `wait_max_ms`, `evicted`, `rejected`, `canceled`, `EMG_RELAY_PRIORITY`, ACK, `RSSI` y `SNR`.
6. Repetir con `tbeam-emergency` y `tbeam-emergency-aging`, manteniendo las mismas condiciones.

Ejemplo controlado de prueba normal (sin transmitir):

```bash
python3 ZeroInfra/hardware/tools/saturacion_controlada.py \
    --port /dev/ttyACM0 --mode text --rate 2 --minutes 1
```

Añadir `--send` para transmitir. CSV local por defecto `saturacion_zero_infra.csv`.

Analizar un log guardado:

```bash
python3 ZeroInfra/hardware/tools/analizar_monitor_emg.py \
    monitor_B.log --csv resultado_B.csv
```

No se puede afirmar prioridad **por salto** únicamente viendo `priority=110` en el nodo emisor. Buscar `EMG_RELAY_PRIORITY` o `EMG_RELAY_DIAG` y `Started Tx` en el nodo retransmisor con el mismo identificador.

## Registro de resultados para el informe

| Placa | NodeNum | Commit firmware | Región/preset | Puerto | Telemetría | Posición de prueba | BLE |
|---|---|---|---|---|---|---|---|
| A | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente |
| B | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente |
| C | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente | pendiente |

| Escenario | Mensajes/min | Mensajes enviados | Recibidos | Duplicados/cancelados | Media espera TX | 110 verificado en relay | RSSI/SNR | Observaciones |
|---|---:|---:|---:|---:|---:|---|---|---|
| Sin carga | | | | | | | | |
| Carga moderada | | | | | | | | |
| Aging activado | | | | | | | | |

## Pendientes que requieren comprobarse en las placas

- Si el cliente Python disponible admite `--setalt`, `--pos-fields` y la configuración de telemetría en vuestra versión.
- Si `LocalStats` llega con la frecuencia esperada y si Flutter conserva la sesión BLE.
- Causa del emparejamiento BLE no persistente de `FCE8C0` (no se deduce del documento).
- Si `position.position_flags` incluye altitud y si el backend la recibe.
- Si el firmware con prioridad por salto realmente registra su promoción y no solo reenvía los paquetes.
