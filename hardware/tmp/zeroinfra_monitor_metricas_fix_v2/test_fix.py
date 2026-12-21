#!/usr/bin/env python3
"""Prueba local/offline del parser y el instalador (sin hardware)."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import sys

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from zeroinfra_escuchar_metricas import format_telemetry, origin_metadata, unpack_frames, MAGIC
from instalar_fix import main as installer


class FakeStats:
    def __init__(self, data):
        self.data = data
        self.DESCRIPTOR = SimpleNamespace(fields_by_name={key: object() for key in data})

    def __getattr__(self, key):
        return self.data[key]


class FakeTelemetry:
    def __init__(self, data):
        self.local_stats = FakeStats(data)

    def WhichOneof(self, name):
        assert name == 'variant'
        return 'local_stats'


def main():
    # Simula Protobuf 2.7.x sin num_tx_dropped. Debe seguir siendo utilizable.
    label, val = format_telemetry(FakeTelemetry({
        'uptime_seconds': 900, 'num_packets_tx': 7, 'num_packets_rx': 9,
        'num_tx_relay': 3, 'channel_utilization': 0.123456,
    }))
    assert label == 'LocalStats'
    assert val['num_packets_rx'] == 9
    assert val['channel_utilization'] == 0.1235
    assert 'num_tx_dropped' not in val

    # Simula Protobuf con el campo adicional.
    label, val = format_telemetry(FakeTelemetry({'num_tx_dropped': 5}))
    assert label == 'LocalStats' and val['num_tx_dropped'] == 5

    assert origin_metadata(SimpleNamespace(**{'from': 42}), 42)['source_type'] == 'local'
    assert origin_metadata(SimpleNamespace(**{'from': 7}), 42)['source_type'] == 'remote'
    assert origin_metadata(SimpleNamespace(**{'from': 0}), 42)['source_type'] == 'unspecified'
    frame = MAGIC + b'\x00\x02\x18\x01'
    assert unpack_frames(bytearray(frame)) == [b'\x18\x01']

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)/'zeroinfra_escuchar_metricas.py'
        p.write_text("""def format_telemetry(telemetry):
    x = {'num_tx_dropped': s.num_tx_dropped,}
    print('Handshake Protobuf OK (config_complete_id).')
""")
        assert installer([str(p), '--show-diff']) == 0
        assert 's.num_tx_dropped' in p.read_text()
        assert installer([str(p), '--apply']) == 0
        assert 'Compatibilidad: ignora los campos' in p.read_text()
        assert installer([str(p), '--apply']) == 0
        assert len(list(Path(td).glob('*.bak.*'))) == 1
    print('OK: campos opcionales, origen de nodo, trama y actualización segura')


if __name__ == '__main__':
    main()
