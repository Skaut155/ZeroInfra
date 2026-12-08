import '../../core/constants/backend_config.dart';
import '../../models/emergency_alert.dart';
import '../../models/mesh_node.dart';

/// Contadores de una ventana de métricas (5 minutos por defecto).
class MetricsWindow {
  MetricsWindow(this.start);

  /// Inicio de la ventana; los nodos oídos desde entonces cuentan como
  /// conectados.
  final DateTime start;
  int messagesSent = 0;
  int messagesReceived = 0;
  int alertsSent = 0;
  int alertsReceived = 0;
}

/// Construye los JSON del contrato acordado con el backend.
abstract final class BackendMessages {
  /// JSON de `zeroinfra/nodes/<node_id>/metrics`.
  ///
  /// [relayed], [dropped] y [channelUtilization] salen de `LocalStats`; si
  /// la placa aún no lo ha enviado son null y no se incluyen. `gps` solo va
  /// si el nodo propio tiene posición. La altitud no se incluye: la capa de
  /// datos no la guarda.
  static Map<String, Object?> metrics({
    required MetricsWindow window,
    required int connectedNodes,
    MeshNode? me,
    int? relayed,
    int? dropped,
    double? channelUtilization,
  }) {
    return {
      'messages_received': window.messagesReceived,
      'messages_sent': window.messagesSent,
      'messages_relayed': ?relayed,
      'tx_dropped': ?dropped,
      if (channelUtilization != null)
        'channel_utilization': _round(channelUtilization, 2),
      'connected_nodes': connectedNodes,
      'alerts_sent': window.alertsSent,
      'alerts_received': window.alertsReceived,
      if (me != null && me.hasPosition)
        'gps': {
          'latitude': _round(me.latitude, 6),
          'longitude': _round(me.longitude, 6),
        },
    };
  }

  /// JSON de `zeroinfra/nodes/<node_id>/alerts`: una alerta o su
  /// cancelación, propia o de otro nodo.
  static Map<String, Object?> alert(EmergencyAlert alert) {
    return {
      'kind': alert.status == EmergencyDeliveryStatus.resolved
          ? 'resolved'
          : 'alert',
      'origin': BackendConfig.nodeId(alert.originNode),
      'id': alert.id.toRadixString(16).padLeft(8, '0'),
      'severity': alert.severity,
      if (alert.hasPosition) 'latitude': _round(alert.latitude!, 6),
      if (alert.hasPosition) 'longitude': _round(alert.longitude!, 6),
      'verified': alert.isVerified,
      'timestamp': DateTime.now().millisecondsSinceEpoch ~/ 1000,
    };
  }

  static double _round(double value, int decimals) =>
      double.parse(value.toStringAsFixed(decimals));
}
