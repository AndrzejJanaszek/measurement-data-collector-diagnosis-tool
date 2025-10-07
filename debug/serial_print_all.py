import serial

SERIAL_PATH = "/dev/ttyUSB0"   # <-- zmień na właściwą ścieżkę
BAUDRATE = 9600
TIMEOUT = 1  # sekundy

def main():
    try:
        with serial.Serial(SERIAL_PATH, BAUDRATE, timeout=TIMEOUT) as ser:
            print(f"[INFO] Otworzono port: {SERIAL_PATH} (baud={BAUDRATE})")
            while True:
                data = ser.read(ser.in_waiting or 1)  # czyta wszystko co dostępne
                if data:
                    try:
                        decoded = data.decode('utf-8', errors='replace')
                        print("decoded: ", decoded, "\nraw: ", data, end="", flush=True)
                    except Exception as e:
                        print(f"[DECODE ERROR] {e} | RAW: {data}")
    except serial.SerialException as e:
        print(f"[ERROR] Nie udało się otworzyć portu {SERIAL_PATH}: {e}")

if __name__ == "__main__":
    main()