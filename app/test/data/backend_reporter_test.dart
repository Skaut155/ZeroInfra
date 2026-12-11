import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:zeroinfra/data/backend/backend_reporter.dart';
import 'package:zeroinfra/data/backend/mqtt_publisher.dart';
import 'package:zeroinfra/data/mesh_repository.dart';
import 'package:zeroinfra/data/radio_stats.dart';
import 'package:zeroinfra/models/emergency_alert.dart';
import 'package:zeroinfra/models/mesh_message.dart';
import 'package:zeroinfra/models/mesh_node.dart';

const int _me = 0x82e09b4e;
const int _other = 0x1a21fd32;

// Solo implementa lo que usa BackendReporter; el resto lanza
// NoSuchMethodError si alguien lo llamara.
class _StubRepository implements MeshRepository {
  final messagesController = StreamController<MeshMessage>.broadcast();
  final alertsController = StreamController<EmergencyAlert>.broadcast();
  int? node = _me;
  List<MeshNode> nodeList = [];
  RadioStats? stats;

  @override
  Stream<MeshMessage> get messages => messagesController.stream;
  @override
  Stream<EmergencyAlert> get alerts => alertsController.stream;
  @override
  int? get myNodeNum => node;
  @override
  List<MeshNode> get nodes => nodeList;
  @override
  RadioStats? get radioStats => stats;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakePublisher implements MqttPublisher {
  bool connected = true;
  final published = <({String topic, Map<String, dynamic> json})>[];
  final _controller = StreamController<bool>.broadcast();

  void setConnected(bool value) {
    connected = value;
    _controller.add(value);
  }

  @override
  bool get isConnected => connected;
  @override
  Stream<bool> get connectedStream => _controller.stream;
  @override
  void start() {}
  @override
  bool publish(String topic, String payload) {
    if (!connected) return false;
    published.add((
      topic: topic,
      json: jsonDecode(payload) as Map<String, dynamic>,
    ));
    return true;
  }

  // No cierra el stream: un test crea un segundo reportador sobre él.
  @override
  Future<void> dispose() async {}
}

MeshMessage _text(String id, {required bool mine}) => MeshMessage(
  id: id,
  senderId: MeshNode.idFromNum(mine ? _me : _other),
  senderName: 'x',
  recipientId: MeshMessage.broadcastId,
  content: 'hola',
  timestamp: DateTime.now(),
  isMe: mine,
);

EmergencyAlert _alert(int origin, {bool resolved = false}) => EmergencyAlert(
  id: 0x1a2b3c4d,
  originNode: origin,
  severity: 3,
  text: 'SOS',
  expiresUnix: 0,
  senderNode: origin,
  destinationNode: 0xFFFFFFFF,
  channel: 0,
  meshPacketId: 1,
  receivedAt: DateTime.now(),
  status: resolved
      ? EmergencyDeliveryStatus.resolved
      : EmergencyDeliveryStatus.prepared,
  latitude: 41.5,
  longitude: 2.25,
  isVerified: true,
);

RadioStats _stats(int relay, int dropped) => RadioStats(
  txRelay: relay,
  txDropped: dropped,
  channelUtilization: 4.567,
  receivedAt: DateTime.now(),
);

MeshNode _node(int num, {required bool me, required DateTime heard}) =>
    MeshNode(
      id: MeshNode.idFromNum(num),
      name: 'n',
      latitude: 41.388812,
      longitude: 2.113045,
      batteryLevel: 90,
      snr: 5,
      lastHeard: heard,
      nodeNum: num,
      isMe: me,
    );

Future<void> settle() => Future<void>.delayed(Duration.zero);

void main() {
  late _StubRepository repository;
  late _FakePublisher publisher;
  late BackendReporter reporter;
  late DateTime now;

  setUp(() {
    now = DateTime(2026, 12, 7, 10);
    repository = _StubRepository();
    publisher = _FakePublisher();
    reporter = BackendReporter(
      repository,
      publisher,
      interval: const Duration(hours: 1), // El test llama a mano.
      clock: () => now,
    )..start();
  });

  tearDown(() => reporter.dispose());

  test('las métricas siguen el contrato del backend', () async {
    repository.nodeList = [
      _node(_me, me: true, heard: now),
      _node(_other, me: false, heard: now.add(const Duration(minutes: 1))),
      // Oído antes de la ventana: no cuenta como conectado.
      _node(
        0x0a0b0c03,
        me: false,
        heard: now.subtract(const Duration(hours: 1)),
      ),
    ];
    repository.messagesController
      ..add(_text('a', mine: true))
      // Mismo mensaje con otro estado de entrega: se cuenta una vez.
      ..add(_text('a', mine: true))
      ..add(_text('b', mine: false))
      ..add(_text('c', mine: false));
    repository.alertsController
      ..add(_alert(_me))
      ..add(_alert(_other))
      ..add(_alert(_other, resolved: true));
    await settle();

    reporter.publishMetrics();

    final metrics = publisher.published.last;
    expect(metrics.topic, 'zeroinfra/nodes/82e09b4e/metrics');
    expect(metrics.json, {
      'messages_received': 2,
      'messages_sent': 1,
      'connected_nodes': 1,
      'alerts_sent': 1,
      'alerts_received': 1,
      'gps': {'latitude': 41.388812, 'longitude': 2.113045},
    });
  });

  test('cada alerta se publica al momento en su tema', () async {
    repository.alertsController.add(_alert(_other));
    await settle();

    final alert = publisher.published.single;
    expect(alert.topic, 'zeroinfra/nodes/82e09b4e/alerts');
    expect(alert.json['kind'], 'alert');
    expect(alert.json['origin'], '1a21fd32');
    expect(alert.json['id'], '1a2b3c4d');
    expect(alert.json['latitude'], 41.5);
    expect(alert.json.containsKey('verified'), isFalse);
  });

  test('LocalStats se envía como diferencia entre ventanas', () async {
    repository.stats = _stats(100, 3);
    reporter.publishMetrics();
    expect(publisher.published.last.json['messages_relayed'], 0);
    expect(publisher.published.last.json['channel_utilization'], 4.57);

    repository.stats = _stats(130, 5);
    reporter.publishMetrics();
    expect(publisher.published.last.json['messages_relayed'], 30);
    expect(publisher.published.last.json['tx_dropped'], 2);

    // La placa se reinicia: el contador vuelve a empezar.
    repository.stats = _stats(4, 0);
    reporter.publishMetrics();
    expect(publisher.published.last.json['messages_relayed'], 4);
  });

  test('sin broker se encola y se envía en orden al reconectar', () async {
    publisher.connected = false;
    reporter.publishMetrics();
    repository.alertsController.add(_alert(_other));
    await settle();
    expect(publisher.published, isEmpty);
    expect(reporter.pending, 2);

    publisher.setConnected(true);
    await settle();

    expect(reporter.pending, 0);
    expect(publisher.published.map((p) => p.topic.split('/').last), [
      'metrics',
      'alerts',
    ]);
  });

  test('la cola descarta lo más antiguo al llenarse', () async {
    await reporter.dispose();
    reporter = BackendReporter(
      repository,
      publisher,
      interval: const Duration(hours: 1),
      maxQueued: 2,
      clock: () => now,
    )..start();
    publisher.connected = false;
    for (var i = 1; i <= 3; i++) {
      repository.messagesController.add(_text('m$i', mine: true));
      await settle();
      reporter.publishMetrics();
    }
    expect(reporter.pending, 2);

    publisher.setConnected(true);
    await settle();
    // Quedan las ventanas 2 y 3, con un mensaje enviado cada una.
    expect(publisher.published.map((p) => p.json['messages_sent']), [1, 1]);
  });

  test('sin ningún nodo conectado no se publica nada', () {
    repository.node = null;
    reporter.publishMetrics();
    expect(publisher.published, isEmpty);
  });
}
