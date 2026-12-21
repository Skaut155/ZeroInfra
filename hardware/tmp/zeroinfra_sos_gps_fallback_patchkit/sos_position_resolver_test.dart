import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart' show LocationPermission;

import 'package:zeroinfra/models/mesh_node.dart';
import 'package:zeroinfra/data/location/sos_position_resolver.dart';

void main() {
  final noFix = MeshNode.unknown(123);

  test('GPS del movil cuando falta posicion de la T-Beam', () async {
    final result = await resolveSosPosition(
      noFix,
      phonePositionProvider: () async => const SosPosition(
        41.38879, 2.11296, SosPositionSource.phone,
      ),
    );
    expect(result?.source, SosPositionSource.phone);
    expect(result?.latitude, 41.38879);
  });

  test('un fallo del movil no bloquea el SOS', () async {
    final result = await resolveSosPosition(
      noFix,
      phonePositionProvider: () async => throw Exception('sin GPS'),
    );
    expect(result, isNull);
  });

  test('GPS de T-Beam tiene prioridad', () async {
    final ownNode = noFix.copyWith(latitude: 41.4, longitude: 2.1);
    var consultedPhone = false;
    final result = await resolveSosPosition(
      ownNode,
      phonePositionProvider: () async {
        consultedPhone = true;
        return const SosPosition(1, 1, SosPositionSource.phone);
      },
    );
    expect(result?.source, SosPositionSource.tbeam);
    expect(consultedPhone, isFalse);
  });
}
