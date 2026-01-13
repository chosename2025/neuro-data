import serial
import csv
import datetime
import time
from collections import deque

class EEGDataLogger:
    def __init__(self, port='COM3', baudrate=115200, csv_filename=None):
        """
        Инициализация логгера данных ЭЭГ

        Args:
            port (str): COM порт Arduino (COM3 для Windows, /dev/ttyUSB0 для Linux)
            baudrate (int): Скорость передачи (должна совпадать с Arduino)
            csv_filename (str): Имя CSV файла для сохранения
        """
        self.port = port
        self.baudrate = baudrate
        self.serial_conn = None
        
        if csv_filename is None:
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self.csv_filename = f"eeg_data_{timestamp}.csv"
        else:
            self.csv_filename = csv_filename
        
        self.data_buffer = deque(maxlen=1000)
        
        self.current_field = None
        self.current_value = None
        
    def connect(self):
        """Подключение к Arduino"""
        try:
            self.serial_conn = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=1
            )
            print(f"Подключено к {self.port} на скорости {self.baudrate}")
            time.sleep(2)
            return True
        except serial.SerialException as e:
            print(f"Ошибка подключения к {self.port}: {e}")
            return False
    
    def parse_data(self, data):
        """
        Парсинг данных из формата Arduino
        Ожидаемые поля: A0, A1, A2, A3
        """
        parsed_data = {}
        
        try:
            if isinstance(data, bytes):
                data = data.decode('utf-8', errors='ignore')
            
            i = 0
            while i < len(data):
                if data[i] == 'A' and i + 1 < len(data) and data[i+1].isdigit():
                    field = data[i:i+2]
                    i += 2
                    
                    value_str = ""
                    while i < len(data) and data[i].isdigit():
                        value_str += data[i]
                        i += 1
                    
                    if value_str:
                        parsed_data[field] = int(value_str)
                else:
                    i += 1
                    
        except Exception as e:
            print(f"Ошибка парсинга данных: {e}")
        
        return parsed_data
    
    def save_to_csv(self, data):
        """Сохранение данных в CSV файл"""
        try:
            data['timestamp'] = datetime.datetime.now().isoformat()
            
            with open(self.csv_filename, 'a', newline='', encoding='utf-8') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=data.keys())
                
                if csvfile.tell() == 0:
                    writer.writeheader()
                
                writer.writerow(data)
                
        except Exception as e:
            print(f"Ошибка сохранения в CSV: {e}")
    
    def start_logging(self, duration_minutes=None):
        """
        Начало записи данных
        
        Args:
            duration_minutes (int): Продолжительность записи в минутах (None - бесконечно)
        """
        if not self.connect():
            return
        
        print(f"Начало записи данных в файл: {self.csv_filename}")
        print("Нажмите Ctrl+C для остановки")
        
        start_time = time.time()
        data_count = 0
        
        try:
            while True:
                if duration_minutes and (time.time() - start_time) > (duration_minutes * 60):
                    print(f"Запись завершена по истечении {duration_minutes} минут")
                    break
                
                if self.serial_conn.in_waiting > 0:
                    try:
                        raw_data = self.serial_conn.readline()
                        
                        if raw_data:
                            parsed_data = self.parse_data(raw_data)
                            
                            if parsed_data:
                                self.save_to_csv(parsed_data)
                                data_count += 1
                                
                                if data_count % 100 == 0:
                                    print(f"Записано {data_count} строк данных...")
                                
                                if data_count % 10 == 0:
                                    self.print_latest_data(parsed_data)
                    
                    except Exception as e:
                        print(f"Ошибка чтения данных: {e}")
                
                time.sleep(0.01)
                
        except KeyboardInterrupt:
            print("\nОстановка записи по команде пользователя")
        finally:
            self.close()
            print(f"Всего записано {data_count} строк данных")
            print(f"Данные сохранены в: {self.csv_filename}")
    
    def print_latest_data(self, data):
        """Вывод последних данных для мониторинга"""
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] ", end="")
        for field, value in data.items():
            print(f"{field}:{value} ", end="")
        print()
    
    def close(self):
        """Закрытие соединения"""
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
            print("Соединение закрыто")

class EEGDataLoggerAdvanced(EEGDataLogger):
    def __init__(self, port='COM3', baudrate=115200, csv_filename=None):
        super().__init__(port, baudrate, csv_filename)
        self.buffer = b''
        
    def parse_bitronics_data(self, data):
        """
        Парсинг данных в формате BiTronics
        Формат: "A0" + byte_value + "A1" + byte_value + "A2" + byte_value + "A3" + byte_value
        """
        parsed_data = {}
        
        try:
            self.buffer += data
            
            fields = [b'A0', b'A1', b'A2', b'A3']
            
            for field in fields:
                field_str = field.decode('utf-8')
                
                field_index = self.buffer.find(field)
                if field_index != -1 and field_index + 2 < len(self.buffer):
                    value = self.buffer[field_index + 2]
                    parsed_data[field_str] = value
            
            if len(self.buffer) > 100:
                self.buffer = self.buffer[-50:]
                
        except Exception as e:
            print(f"Ошибка парсинга BiTronics данных: {e}")
        
        return parsed_data
    
    def start_logging(self, duration_minutes=None):
        """Улучшенная версия записи для BiTronics формата"""
        if not self.connect():
            return
        
        print(f"Начало записи BiTronics данных в файл: {self.csv_filename}")
        print("Нажмите Ctrl+C для остановки")
        
        start_time = time.time()
        data_count = 0
        
        try:
            while True:
                if duration_minutes and (time.time() - start_time) > (duration_minutes * 60):
                    print(f"Запись завершена по истечении {duration_minutes} минут")
                    break
                
                if self.serial_conn.in_waiting > 0:
                    try:
                        raw_data = self.serial_conn.read(self.serial_conn.in_waiting)
                        
                        if raw_data:
                            parsed_data = self.parse_bitronics_data(raw_data)
                            
                            if parsed_data:
                                parsed_data['raw_bytes'] = raw_data.hex()
                                
                                self.save_to_csv(parsed_data)
                                data_count += 1
                                
                                if data_count % 100 == 0:
                                    print(f"Записано {data_count} строк данных...")
                                
                                if data_count % 10 == 0:
                                    self.print_latest_data(parsed_data)
                    
                    except Exception as e:
                        print(f"Ошибка чтения данных: {e}")
                
                time.sleep(0.01)
                
        except KeyboardInterrupt:
            print("\nОстановка записи по команде пользователя")
        finally:
            self.close()
            print(f"Всего записано {data_count} строк данных")
            print(f"Данные сохранены в: {self.csv_filename}")

def quick_start(port='COM3', duration_minutes=None):
    """
    Быстрый запуск записи данных
    
    Args:
        port (str): COM порт Arduino
        duration_minutes (int): Продолжительность записи
    """
    print("=== EEG Data Logger ===")
    print("Поиск Arduino...")
    
    import serial.tools.list_ports
    
    ports = list(serial.tools.list_ports.comports())
    arduino_ports = [p.device for p in ports if 'Arduino' in p.description or 'CH340' in p.description]
    
    if arduino_ports and port not in arduino_ports:
        port = arduino_ports[0]
        print(f"Найден Arduino на порту: {port}")
    
    logger = EEGDataLoggerAdvanced(port=port)
    logger.start_logging(duration_minutes=duration_minutes)

def analyze_csv(csv_file):
    """Простой анализ сохраненных CSV данных"""
    import pandas as pd
    import matplotlib.pyplot as plt
    
    try:
        df = pd.read_csv(csv_file)
        print(f"Загружено {len(df)} записей")
        print("\nСтатистика данных:")
        print(df.describe())
        
        plt.figure(figsize=(12, 8))
        
        channels = ['A0', 'A1', 'A2', 'A3']
        for i, channel in enumerate(channels, 1):
            if channel in df.columns:
                plt.subplot(2, 2, i)
                plt.plot(df[channel].values[:1000])
                plt.title(f'Channel {channel}')
                plt.xlabel('Time')
                plt.ylabel('Value')
        
        plt.tight_layout()
        plt.show()
        
    except Exception as e:
        print(f"Ошибка анализа данных: {e}")

if __name__ == "__main__":
    quick_start(duration_minutes=3)