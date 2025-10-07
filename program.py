from enum import Enum
import os
import subprocess
import re
import threading

import serial

import mysql.connector
from mysql.connector import Error

from datetime import datetime
import time

SAVE_DELAY = 1.0  # sekundy między kolejnymi odczytami zapisami
DB_CONFIG = {
    "host": "localhost",
    "user": "data_saver",
    "password": "zaq1@WSX",
    "database": "measurements_db",
    "autocommit": False
}

PORT_TANK_MAP = {
    "1-1.1": "MiernikA",
    "1-1.2": "MiernikB",
    "1-1.3": "MiernikC",
}


SERIAL_BAUDRATE = 9600
SERIAL_TIMEOUT = 1.0

def find_ttyusb_devices():
    results = []
    dev_path = "/dev"

    # ls /dev/ttyUSB*
    tty_devices = [f for f in os.listdir(dev_path) if f.startswith("ttyUSB")]
    print(f"[INFO] Znalezione urządzenia ttyUSB*: {tty_devices}")

    for dev in tty_devices:
        full_path = os.path.join(dev_path, dev)

        try:
            # czyta dane o hierarchi usb dla danego pliku (dev / urządzenia)
            cmd = ["udevadm", "info", "-a", "-n", full_path]
            grep = subprocess.run(cmd, capture_output=True, text=True, check=True)
            # sprawdzmy tylko KERENELS więc jest bez pierwszej lini
            kernel_lines = [line for line in grep.stdout.splitlines() if "KERNELS==" in line]
            # wybiera tylko linie z KERNELS -> odpowiednik | grep KERNELS==

            # czy jest linia która nas interesuje
            if len(kernel_lines) < 3:
                print(f"[WARN] {full_path}: za mało linii KERNELS (znaleziono {len(kernel_lines)})")
                continue

            # 3. pozycja w naszych liniach (4 normalnie ale ignorujemy pierwszą w której jest KERNEL== a nie KERNELS)
            line = kernel_lines[2].strip()

            # wybranie portu usb
            match = re.search(r'KERNELS=="([^"]+)"', line)
            if not match:
                print(f"[WARN] {full_path}: nie udało się wyciągnąć portu z linii: {line}")
                continue

            port_id = match.group(1)
            print("port_id: ", port_id)

            if port_id in PORT_TANK_MAP:
                tank_name = PORT_TANK_MAP[port_id]
                results.append({
                    "port": port_id,
                    "name": tank_name,
                    "path": full_path
                })
                print(f"[INFO] Dopasowano: {tank_name} ({port_id}) -> {full_path}")
            else:
                print(f"[INFO] Port {port_id} nie jest zdefiniowany w PORT_TANK_MAP")

        except subprocess.CalledProcessError as e:
            print(f"[ERROR] Nie udało się wykonać udevadm dla {full_path}: {e}")
        except Exception as e:
            print(f"[ERROR] Nieoczekiwany błąd dla {full_path}: {e}")

    # zwraca liste obiektow {port, name, path}
    return results

def connect_db():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        if conn.is_connected():
            print("[INFO] Połączono z bazą danych MySQL")
            return conn
    except Error as e:
        print(f"[ERROR] Błąd połączenia z MySQL: {e}")
        return None

def add_measurement(conn, value: float, path: str, device_name: str, port: str):
    try:
        cursor = conn.cursor()
        sql = """
            INSERT INTO measurements (value, path, device_name, port, timestamp)
            VALUES (%s, %s, %s, %s, %s)
        """
        now = datetime.now()
        cursor.execute(sql, (value, path, device_name, port, now))
        conn.commit()
        print(f"[INFO] Dodano pomiar: {value} ({device_name} | {path} | {port}) o czasie {now}")
    except Error as e:
        conn.rollback()
        print(f"[ERROR] Nie udało się dodać pomiaru: {e}")
    finally:
        cursor.close()

class TransmitionFormat(Enum):
    ASCII = 'asci'  # "\x02{msg}\x03"
    LINE =  'line'  # "{msg}\n"
    CRLF =  'crlf'  # "{msg}\r\n"

def read_line(serial_conn) -> str:
    return serial_conn.readline().decode("utf-8", errors="ignore").strip()

def read_between(serial_conn, start_byte: bytes, end_byte: bytes) -> str:
    buffer = bytearray()
    started = False
    while True:
        byte = serial_conn.read(1)
        if not byte:
            break  # timeout
        if byte == start_byte:
            buffer.clear()
            started = True
            continue
        if started:
            if byte == end_byte:
                break
            buffer.extend(byte)
    return buffer.decode("utf-8", errors="ignore")

def read_chunk(serial_conn, transmition_format: TransmitionFormat) -> str:
        # print("transmition_format: ", transmition_format)
        if transmition_format == TransmitionFormat.ASCII:
            return read_between(serial_conn, b'\x02', b'\x03')
        elif transmition_format == TransmitionFormat.LINE:
            return read_line(serial_conn)
        elif transmition_format == TransmitionFormat.CRLF:
            return serial_conn.read_until(b'\r\n')
        else:
            raise ValueError(f"Unknown transmission format: {transmition_format}")

def parse_measurement_data(data: str) -> float:
    try:
        match = re.search(r"[-+]?\d*\.?\d+", data)
        if match:
            return float(match.group())
        else:
            raise ValueError("Brak liczby w ciągu")
    except Exception as e:
        print(f"Błąd parsowania danych: {e}")
        return 0.0

def read_save_loop(db_conn, serial_conn, transmition_format: TransmitionFormat, stop_event: threading.Event, device_data):
    last_save_time = time.time()

    while not stop_event.is_set():
        try:
            # czytanie non-stop
            data = read_chunk(serial_conn=serial_conn, transmition_format=transmition_format)
            if data:
                print(f"[{serial_conn.port}] data: {data}")
                value = parse_measurement_data(data)

            # zapisywanie co SAVE_DELAY
            current_time = time.time()
            if (current_time - last_save_time) >= SAVE_DELAY:
                add_measurement(db_conn, value, device_data["path"], device_data["name"], device_data["port"])
                print(f"[{serial_conn.port}] Zapisano wartość: {value}")
                last_save_time = current_time

        except Exception as e:
            print(f"[{serial_conn.port}] Błąd w wątku: {e}")

def  main():
    # return list of {port, name, path} objects
    serial_devices = find_ttyusb_devices()

    if len(serial_devices) < 1:
        print("Error: Nie znaleziono żadnego urządzenia. Koniec programu (-1)")
        exit(-1)

    # db connection
    db_conn = connect_db()


    # reading loop thread for each serial port
    serial_ports = []
    stop_event = threading.Event()
    threads = []

    for device in serial_devices:
        serial_connection = serial.Serial(device["path"], SERIAL_BAUDRATE, timeout=SERIAL_TIMEOUT)
        serial_ports.append(serial_connection)
        t = threading.Thread(
            target=read_save_loop,
            args=(db_conn, serial_connection, TransmitionFormat.CRLF, stop_event, device),
            daemon=True
        )
        t.start()
        threads.append(t)
        print(f"[THREAD] Uruchomiono wątek dla {device['name']} ({serial_connection.port})")

    try:
        # główna pętla – trzyma proces przy życiu
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[MAIN] Zatrzymywanie...")
        stop_event.set()
        for t in threads:
            t.join()
        for conn in serial_ports:
            conn.close()
        db_conn.close()
        print("[MAIN] Zakończono.")


if __name__ == "__main__":
    main()