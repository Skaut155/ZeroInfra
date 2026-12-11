/// Contadores de radio del nodo propio, tomados del `LocalStats` que la
/// placa envía al móvil por telemetría (puerto TELEMETRY_APP).
///
/// Los contadores son acumulados desde que arrancó la placa; quien quiera
/// valores por intervalo tiene que restar dos lecturas.
class RadioStats {
  const RadioStats({
    required this.txRelay,
    required this.txDropped,
    required this.channelUtilization,
    required this.receivedAt,
  });

  /// Paquetes de otros nodos que esta placa ha retransmitido.
  final int txRelay;

  /// Paquetes descartados porque la cola de transmisión estaba llena.
  final int txDropped;

  /// Ocupación del canal LoRa en el último minuto, en %.
  final double channelUtilization;

  /// Cuándo llegó la lectura al móvil.
  final DateTime receivedAt;
}
