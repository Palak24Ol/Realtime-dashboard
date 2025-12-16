import psutil, time, requests, os
from dotenv import load_dotenv

load_dotenv()

INGEST_URL = os.environ.get('INGEST_URL', 'http://backend:8000')
SERVER_ID = os.environ.get('SERVER_ID', '00000000-0000-0000-0000-000000000001')

def collect():
    net = psutil.net_io_counters()
    return {
        'cpu_percent': psutil.cpu_percent(interval=1),
        'mem_percent': psutil.virtual_memory().percent,
        'disk_percent_root': psutil.disk_usage('/').percent,
        'net_in_bytes': net.bytes_recv,
        'net_out_bytes': net.bytes_sent
    }

if __name__ == '__main__':
    while True:
        payload = {
            'server_id': SERVER_ID,
            'ts': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'metrics': collect()
        }
        try:
            requests.post(
                INGEST_URL + '/api/v1/metrics',
                json=payload,
                timeout=5
            )
            print('sent', payload)
        except Exception as e:
            print('err', e)

        time.sleep(5)
