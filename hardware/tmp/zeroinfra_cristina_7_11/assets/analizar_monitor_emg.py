#!/usr/bin/env python3
"""Resume trazas EMG1/Meshtastic de PlatformIO sin modificar las placas."""
import argparse
import csv
from pathlib import Path
import re

EMG_PATTERN = re.compile(r'EMG_APP_RX,kind=(\d+),origin=([0-9a-fA-F]+),from=([0-9a-fA-F]+),id=([0-9a-fA-F]+),severity=(\d+)')
MESH_PATTERN = re.compile(r'\bid=(?:0x)?([0-9a-fA-F]+)')
TOKENS = ('EMG_APP_RX', 'EMG_RELAY_PRIORITY', 'EMG_RELAY_DIAG',
          'EMG_TXQ', 'Rebroadcast msg', 'Ignore dupe incoming msg',
          'Started Tx', 'Completed sending', 'Lora RX')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('logfile')
    p.add_argument('--csv', default='analisis_emg.csv')
    a = p.parse_args()
    lines = Path(a.logfile).read_text(encoding='utf-8', errors='replace').splitlines()
    data = []
    counts = {tok: 0 for tok in TOKENS}
    for n, line in enumerate(lines, 1):
        for tok in TOKENS:
            if tok in line:
                counts[tok] += 1
                mesh_id = MESH_PATTERN.search(line)
                emg = EMG_PATTERN.search(line)
                event = {'EMG_APP_RX':'EMG_APP_RX','Started Tx':'TX_START',
                         'Completed sending':'TX_DONE','Lora RX':'RX_LORA',
                         'EMG_RELAY_PRIORITY':'RELAY_PRIORITY',
                         'EMG_RELAY_DIAG':'RELAY_DIAG',
                         'Ignore dupe incoming msg':'DUPE_FILTER',
                         'Rebroadcast msg':'RELAY_PREPARE',
                         'EMG_TXQ':'TXQ_STATS'}[tok]
                data.append([n, event, mesh_id.group(1) if mesh_id else '',
                             emg.group(4) if emg else '',
                             emg.group(1) if emg else '', line.strip()])
                break
    with Path(a.csv).open('w', newline='', encoding='utf-8') as f:
        out = csv.writer(f)
        out.writerow(['line','event','mesh_packet_id','emg_alert_id','emg_kind','raw_log'])
        out.writerows(data)
    for event, total in counts.items():
        print(f'{event}: {total}')
    print('CSV:', a.csv)
    if counts['EMG_RELAY_PRIORITY'] == 0:
        print('AVISO: este log NO confirma la promoción a prioridad 110 en relays.')


if __name__ == '__main__':
    main()
