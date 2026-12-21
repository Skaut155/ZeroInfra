# Comprobaciones de firmware: GPS, Protobuf y métricas

- **Firmware**: Meshtastic genera y recibe mensajes `Data`/`MeshPacket` con Protobuf propios del submódulo `protobufs/` y las clases NanoPB generadas en `src/mesh/generated/meshtastic/`. **No compila** a partir de `ZeroInfra/protos/`.
- **GPS**: `src/modules/PositionModule.cpp` genera `POSITION_APP` (`3`) a partir de `localPosition`. `latitude_i` y `longitude_i` se envían si están disponibles; `altitude` se incluye cuando se activan `ALTITUDE` y `ALTITUDE_MSL` y existe un valor válido.
- **Estadísticas**: `LocalStats` viaja en telemetría; Flutter puede consultar esa información por BLE y agregarla por ventanas. El dispositivo no envía JSON MQTT.
- **EMG1**: mensaje privado en el puerto `256`, independiente de los `POSITION_APP`. No se añade altitud a su estructura binaria.
- **Broker MQTT**: en ZeroInfra publica el móvil mediante Internet; no activar Wi-Fi y MQTT en la T-Beam para esta arquitectura.
- **Límite**: fijar 300 s en telemetría no asegura 12 publicaciones LoRa por hora; las restricciones de la región, el rol, el canal y el tráfico pueden escalarlas.

Para confirmar que la posición se envía en el firmware puedes buscar `Position packet` en `pio device monitor` y `Portnum=3` en el log. El valor real de la altitud puede necesitar comprobarse desde el cliente BLE/Protobuf, ya que el log de posición habitual imprime principalmente latitud y longitud.

No hagas `git submodule update --remote` para sincronizar Protobuf automáticamente: contrasta la versión del firmware y del cliente Flutter antes de actualizar esquemas.
