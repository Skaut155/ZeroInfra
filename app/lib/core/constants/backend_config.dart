/// Conexión con el backend (broker EMQX ) y formato de los temas.
///
///   flutter run --dart-define=MQTT_USER=… --dart-define=MQTT_PASSWORD=…
///
/// Con `--dart-define=MQTT_ENABLED=false` la app no se conecta al backend.
abstract final class BackendConfig {
  static const bool enabled = bool.fromEnvironment(
    'MQTT_ENABLED',
    defaultValue: true,
  );
  static const String host = String.fromEnvironment(
    'MQTT_HOST',
    defaultValue: 'nattech.fib.upc.edu',
  );
  static const int port = int.fromEnvironment('MQTT_PORT', defaultValue: 40375);
  static const String username = String.fromEnvironment('MQTT_USER');
  static const String password = String.fromEnvironment('MQTT_PASSWORD');

  /// Cada cuánto se publican las métricas del nodo (lo fija el backend).
  static const Duration metricsInterval = Duration(minutes: 5);

  /// Mensajes guardados mientras no hay conexión; se descarta el más antiguo.
  static const int maxQueued = 100;

  /// `zeroinfra/nodes/<node_id>/metrics`, cada [metricsInterval].
  static String metricsTopic(int nodeNum) =>
      'zeroinfra/nodes/${nodeId(nodeNum)}/metrics';

  /// `zeroinfra/nodes/<node_id>/alerts`, una publicación por alerta.
  static String alertsTopic(int nodeNum) =>
      'zeroinfra/nodes/${nodeId(nodeNum)}/alerts';

  /// Número de nodo en 8 cifras hexadecimales, sin `!` (`82e09b4e`).
  static String nodeId(int nodeNum) =>
      (nodeNum & 0xFFFFFFFF).toRadixString(16).padLeft(8, '0');
}
