"""Lightweight company governance provisioning and simulated salary clock."""

import argparse
import time

from ai_neo.store import Store


def main():
    parser = argparse.ArgumentParser(description='Liêm Studio system room worker')
    parser.add_argument('--db', default='var/ai-neo.sqlite3')
    args = parser.parse_args()
    store = Store(args.db)
    print('Worker ba phòng hệ thống đang chạy', flush=True)
    try:
        while True:
            try:
                for _ in range(100):
                    if not store.system_wages_once():
                        break
                store.provision_system_workflow_once()
            except Exception as error:
                print(f'Điều hành ba phòng: {error}', flush=True)
            time.sleep(15)
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
