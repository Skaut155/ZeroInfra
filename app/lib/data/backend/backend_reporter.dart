import 'dart:async';
import 'dart:collection';
import 'dart:convert';

import '../../core/constants/backend_config.dart';
import '../../models/emergency_alert.dart';
import '../../models/mesh_message.dart';
import '../../models/mesh_node.dart';
import '../mesh_repository.dart';
import '../radio_stats.dart';
import 'backend_messages.dart';
import 'mqtt_publisher.dart';

/// Envía al backend, por MQTT y con la conexión a internet del móvil, lo que
/// pasa en el nodo conectado:
///
/// - cada [interval], las métricas de la ventana (`.../metrics`);
/// - cada alerta EMG1, propia o recibida, al momento (`.../alerts`).
///
/// Sin conexión con el broker guarda los mensajes en una cola de [maxQueued]
/// (se descarta el más antiguo) y la vacía, en orden, al reconectar. La cola
/// vive en memoria: se pierde si se cierra la app.
class BackendReporter {
  BackendReporter(
    this._repository,
    this._publisher, {
    this.interval = BackendConfig.metricsInterval,
    this.maxQueued = BackendConfig.maxQueued,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final MeshRepository _repository;
  final MqttPublisher _publisher;
  final Duration interval;
  final int maxQueued;
  final DateTime Function() _clock;

  /// Se llama cada vez que cambia algo visible ([isConnected], [pending],
  /// [lastPublishedAt]); lo usa `BackendProvider`.
  void Function()? onChange;

  final Queue<({String topic, String payload})> _queue = Queue();
  // Ids de mensajes ya contados: los propios llegan varias veces (un aviso
  // por cada cambio de estado de entrega).
  final Set<String> _countedIds = {};
  static const int _maxCountedIds = 1000;

  final List<StreamSubscription<dynamic>> _subscriptions = [];
  Timer? _timer;
  late MetricsWindow _window;
  // Última lectura de LocalStats usada como referencia, y de qué nodo era.
  RadioStats? _baseline;
  int? _baselineNode;
  // Último nodo conectado: las alertas y métricas pendientes se publican a
  // su nombre aunque el enlace BLE se haya cortado.
  int? _lastNodeNum;
  DateTime? _lastPublishedAt;
  bool _started = false;

  bool get isConnected => _publisher.isConnected;

  /// Mensajes a la espera de conexión con el broker.
  int get pending => _queue.length;

  /// Última vez que se entregó algo al broker; null si aún nunca.
  DateTime? get lastPublishedAt => _lastPublishedAt;

  /// Empieza a escuchar la malla, a contar y a conectar con el broker.
  void start() {
    if (_started) return;
    _started = true;
    _window = MetricsWindow(_clock());
    _subscriptions.addAll([
      _repository.messages.listen(_onMessage),
      _repository.alerts.listen(_onAlert),
      _publisher.connectedStream.listen(_onBrokerChange),
    ]);
    _timer = Timer.periodic(interval, (_) => publishMetrics());
    _publisher.start();
  }

  void _onMessage(MeshMessage message) {
    _rememberNode();
    // Los SOS se cuentan aparte, como alertas.
    if (message.isSos) return;
    if (!_countedIds.add(message.id)) return;
    if (_countedIds.length > _maxCountedIds) {
      _countedIds.remove(_countedIds.first);
    }
    if (message.isMe) {
      _window.messagesSent++;
    } else {
      _window.messagesReceived++;
    }
  }

  void _onAlert(EmergencyAlert alert) {
    final node = _rememberNode();
    final resolved = alert.status == EmergencyDeliveryStatus.resolved;
    if (!resolved) {
      if (alert.originNode == node) {
        _window.alertsSent++;
      } else {
        _window.alertsReceived++;
      }
    }
    if (node == null) return;
    _send(
      BackendConfig.alertsTopic(node),
      jsonEncode(BackendMessages.alert(alert)),
    );
  }

  /// Publica (o encola) las métricas de la ventana actual y empieza otra.
  /// La llama el temporizador; los tests la llaman directamente.
  void publishMetrics() {
    final now = _clock();
    final node = _rememberNode();
    final window = _window;
    _window = MetricsWindow(now);
    if (node == null) return; // Nunca ha habido un nodo conectado.

    MeshNode? me;
    var connected = 0;
    for (final n in _repository.nodes) {
      if (n.isMe) {
        me = n;
      } else if (n.lastHeard.isAfter(window.start)) {
        connected++;
      }
    }

    // LocalStats trae contadores acumulados: se envía la diferencia con la
    // lectura de la ventana anterior del mismo nodo.
    final stats = _repository.radioStats;
    int? relayed;
    int? dropped;
    if (stats != null) {
      final base = _baselineNode == node ? _baseline : null;
      relayed = base == null ? 0 : _delta(stats.txRelay, base.txRelay);
      dropped = base == null ? 0 : _delta(stats.txDropped, base.txDropped);
      _baseline = stats;
      _baselineNode = node;
    }

    _send(
      BackendConfig.metricsTopic(node),
      jsonEncode(
        BackendMessages.metrics(
          window: window,
          connectedNodes: connected,
          me: me,
          relayed: relayed,
          dropped: dropped,
          channelUtilization: stats?.channelUtilization,
        ),
      ),
    );
  }

  // Si la placa se ha reiniciado, el contador vuelve a empezar desde 0.
  static int _delta(int current, int previous) =>
      current >= previous ? current - previous : current;

  int? _rememberNode() {
    final node = _repository.myNodeNum;
    if (node != null) _lastNodeNum = node;
    return _lastNodeNum;
  }

  void _send(String topic, String payload) {
    // Si hay cola, se respeta el orden: el mensaje nuevo va detrás.
    if (_queue.isEmpty && _publisher.publish(topic, payload)) {
      _lastPublishedAt = _clock();
    } else {
      if (_queue.length >= maxQueued) _queue.removeFirst();
      _queue.addLast((topic: topic, payload: payload));
    }
    onChange?.call();
  }

  void _onBrokerChange(bool connected) {
    if (connected) {
      while (_queue.isNotEmpty) {
        final next = _queue.first;
        if (!_publisher.publish(next.topic, next.payload)) break;
        _queue.removeFirst();
        _lastPublishedAt = _clock();
      }
    }
    onChange?.call();
  }

  Future<void> dispose() async {
    _timer?.cancel();
    for (final sub in _subscriptions) {
      await sub.cancel();
    }
    await _publisher.dispose();
  }
}
