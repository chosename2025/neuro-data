import csv
import datetime
import time
from collections import deque
from pyfirmata import Arduino, util
import threading

class FirmataEEGLogger:
    def __init__(self, port='/dev/ttyUSB0', csv_filename=None, analog_pins=None):
        """
        Инициализация логгера данных ЭЭГ через протокол Firmata
        
        Args:
            port (str): COM порт Arduino (COM3 для Windows, /dev/ttyUSB0 для Linux/Mac)
            csv_filename (str): Имя CSV файла для сохранения
            analog_pins (list): Список аналоговых пинов для чтения (по умолчанию [0,1,2,3])
        """
        self.port = port
        self.board = None
        self.iterator = None
        
        if csv_filename is None:
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self.csv_filename = f"eeg_firmata_data_{timestamp}.csv"
        else:
            self.csv_filename = csv_filename
        
        self.analog_pins = analog_pins if analog_pins else [0, 1, 2, 3]
        self.pin_objects = {}
        self.latest_data = {}
        self.data_lock = threading.Lock()
        self.data_buffer = deque(maxlen=1000)
        self.is_running = False
        
    def connect(self):
        """Подключение к Arduino через Firmata"""
        try:
            print(f"Подключение к {self.port} через Firmata...")
            self.board = Arduino(self.port)
            
            self.iterator = util.Iterator(self.board)
            self.iterator.start()
            
            print("Инициализация аналоговых пинов...")
            for pin_num in self.analog_pins:
                pin = self.board.get_pin(f'a:{pin_num}:i')
                pin.enable_reporting()
                self.pin_objects[f'A{pin_num}'] = pin
                self.latest_data[f'A{pin_num}'] = 0
            
            time.sleep(2)
            print(f"Подключено к {self.port}")
            print(f"Активные пины: {list(self.pin_objects.keys())}")
            return True
            
        except Exception as e:
            print(f"Ошибка подключения к {self.port}: {e}")
            return False
    
    def read_analog_data(self):
        """Чтение данных с аналоговых пинов"""
        data = {}
        
        try:
            with self.data_lock:
                for pin_name, pin_obj in self.pin_objects.items():
                    value = pin_obj.read()
                    
                    if value is not None:
                        int_value = int(value * 1023)
                        data[pin_name] = int_value
                        self.latest_data[pin_name] = int_value
                    else:
                        data[pin_name] = self.latest_data.get(pin_name, 0)
                        
        except Exception as e:
            print(f"Ошибка чтения данных: {e}")
        
        return data
    
    def save_to_csv(self, data):
        """Сохранение данных в CSV файл"""
        try:
            data['timestamp'] = datetime.datetime.now().isoformat()
            fieldnames = ['timestamp'] + [f'A{i}' for i in self.analog_pins]
            
            with open(self.csv_filename, 'a', newline='', encoding='utf-8') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                
                if csvfile.tell() == 0:
                    writer.writeheader()
                
                writer.writerow(data)
                
        except Exception as e:
            print(f"Ошибка сохранения в CSV: {e}")
    
    def start_logging(self, duration_minutes=None, sample_rate=100):
        """
        Начало записи данных
        
        Args:
            duration_minutes (int): Продолжительность записи в минутах (None - бесконечно)
            sample_rate (int): Частота дискретизации в Гц (по умолчанию 100 Hz)
        """
        if not self.connect():
            return
        
        print(f"Начало записи данных в файл: {self.csv_filename}")
        print(f"Частота дискретизации: {sample_rate} Hz")
        print("Нажмите Ctrl+C для остановки")
        
        self.is_running = True
        start_time = time.time()
        data_count = 0
        read_interval = 1.0 / sample_rate
        
        try:
            while self.is_running:
                loop_start = time.time()
                
                if duration_minutes and (time.time() - start_time) > (duration_minutes * 60):
                    print(f"Запись завершена по истечении {duration_minutes} минут")
                    break
                
                data = self.read_analog_data()
                
                if data:
                    self.save_to_csv(data)
                    self.data_buffer.append(data)
                    data_count += 1
                    
                    if data_count % 100 == 0:
                        print(f"Записано {data_count} строк данных...")
                    
                    if data_count % 10 == 0:
                        self.print_latest_data(data)
                
                elapsed = time.time() - loop_start
                sleep_time = max(0, read_interval - elapsed)
                time.sleep(sleep_time)
                
        except KeyboardInterrupt:
            print("\nОстановка записи по команде пользователя")
        finally:
            self.is_running = False
            self.close()
            print(f"Всего записано {data_count} строк данных")
            print(f"Данные сохранены в: {self.csv_filename}")
    
    def print_latest_data(self, data):
        """Вывод последних данных для мониторинга"""
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] ", end="")
        for field in sorted([k for k in data.keys() if k.startswith('A')]):
            value = data.get(field, 0)
            print(f"{field}:{value:4d} ", end="")
        print()
    
    def close(self):
        """Закрытие соединения"""
        try:
            if self.iterator:
                self.iterator.stop()
            
            if self.board:
                self.board.exit()
                print("Соединение Firmata закрыто")
        except Exception as e:
            print(f"Ошибка при закрытии соединения: {e}")


class FirmataEEGLoggerAdvanced(FirmataEEGLogger):
    """Расширенная версия с фильтрацией и детекцией артефактов"""
    
    def __init__(self, port='/dev/ttyUSB0', csv_filename=None, analog_pins=None):
        super().__init__(port, csv_filename, analog_pins)
        self.filtered_buffer = deque(maxlen=1000)
        self.artifact_threshold = 900
        self.artifact_count = 0
        
    def detect_artifacts(self, data):
        """Детекция артефактов по насыщению сигнала"""
        artifacts = []
        for pin_name, value in data.items():
            if pin_name.startswith('A'):
                if value > self.artifact_threshold or value < 50:
                    artifacts.append(pin_name)
        return artifacts
    
    def apply_simple_filter(self, data):
        """Применение скользящего среднего фильтра"""
        filtered_data = {}
        
        for pin_name in data.keys():
            if pin_name.startswith('A'):
                recent_values = [d.get(pin_name, 0) 
                               for d in list(self.data_buffer)[-5:] 
                               if pin_name in d]
                
                if recent_values:
                    filtered_data[pin_name] = sum(recent_values) / len(recent_values)
                else:
                    filtered_data[pin_name] = data[pin_name]
            else:
                filtered_data[pin_name] = data[pin_name]
        
        return filtered_data
    
    def start_logging(self, duration_minutes=None, sample_rate=100, enable_filter=False):
        """Запись данных с фильтрацией и детекцией артефактов"""
        if not self.connect():
            return
        
        print(f"Начало записи данных в файл: {self.csv_filename}")
        print(f"Частота дискретизации: {sample_rate} Hz")
        print(f"Фильтрация: {'Включена' if enable_filter else 'Выключена'}")
        print("Нажмите Ctrl+C для остановки")
        
        self.is_running = True
        start_time = time.time()
        data_count = 0
        read_interval = 1.0 / sample_rate
        
        try:
            while self.is_running:
                loop_start = time.time()
                
                if duration_minutes and (time.time() - start_time) > (duration_minutes * 60):
                    print(f"Запись завершена по истечении {duration_minutes} минут")
                    break
                
                data = self.read_analog_data()
                
                if data:
                    artifacts = self.detect_artifacts(data)
                    if artifacts:
                        self.artifact_count += 1
                        data['artifacts'] = ','.join(artifacts)
                    
                    if enable_filter and len(self.data_buffer) >= 5:
                        filtered_data = self.apply_simple_filter(data)
                        data['filtered'] = 'yes'
                        for key in filtered_data:
                            if key.startswith('A'):
                                data[f'{key}_filtered'] = int(filtered_data[key])
                    
                    self.save_to_csv(data)
                    self.data_buffer.append(data)
                    data_count += 1
                    
                    if data_count % 100 == 0:
                        print(f"Записано {data_count} строк | Артефактов: {self.artifact_count}")
                    
                    if data_count % 10 == 0:
                        self.print_latest_data(data)
                
                elapsed = time.time() - loop_start
                sleep_time = max(0, read_interval - elapsed)
                time.sleep(sleep_time)
                
        except KeyboardInterrupt:
            print("\nОстановка записи по команде пользователя")
        finally:
            self.is_running = False
            self.close()
            print(f"Всего записано {data_count} строк данных")
            print(f"Обнаружено артефактов: {self.artifact_count}")
            print(f"Данные сохранены в: {self.csv_filename}")


def auto_detect_arduino():
    """Автоматическое определение Arduino порта"""
    import serial.tools.list_ports
    
    ports = list(serial.tools.list_ports.comports())
    arduino_ports = [
        p.device for p in ports 
        if 'Arduino' in p.description 
        or 'CH340' in p.description 
        or 'USB' in p.description
        or 'ACM' in p.device
    ]
    
    if arduino_ports:
        return arduino_ports[0]
    return None


def quick_start(port=None, duration_minutes=None, sample_rate=100, advanced=False):
    """
    Быстрый запуск записи данных
    
    Args:
        port (str): COM порт Arduino (автоопределение если None)
        duration_minutes (int): Продолжительность записи
        sample_rate (int): Частота дискретизации в Гц
        advanced (bool): Использовать расширенную версию с фильтрацией
    """
    print("=== Firmata EEG Data Logger ===")
    
    if port is None:
        print("Поиск Arduino...")
        port = auto_detect_arduino()
        
        if port:
            print(f"Найден Arduino на порту: {port}")
        else:
            print("Arduino не найден. Укажите порт вручную.")
            print("Пример: /dev/ttyUSB0 (Linux), /dev/tty.usbmodem* (Mac), COM3 (Windows)")
            return
    
    if advanced:
        logger = FirmataEEGLoggerAdvanced(port=port)
        logger.start_logging(duration_minutes=duration_minutes, 
                           sample_rate=sample_rate, 
                           enable_filter=True)
    else:
        logger = FirmataEEGLogger(port=port)
        logger.start_logging(duration_minutes=duration_minutes, 
                           sample_rate=sample_rate)


def analyze_csv(csv_file):
    """Анализ сохраненных CSV данных"""
    import pandas as pd
    import matplotlib.pyplot as plt
    
    try:
        df = pd.read_csv(csv_file)
        print(f"Загружено {len(df)} записей")
        print("\nСтатистика данных:")
        
        analog_cols = [col for col in df.columns if col.startswith('A') and col[1].isdigit()]
        print(df[analog_cols].describe())
        
        # Визуализация
        plt.figure(figsize=(14, 10))
        
        for i, channel in enumerate(analog_cols, 1):
            plt.subplot(len(analog_cols), 1, i)
            plt.plot(df[channel].values[:1000])
            plt.title(f'Channel {channel}')
            plt.xlabel('Sample')
            plt.ylabel('Value (0-1023)')
            plt.grid(True, alpha=0.3)
        
        plt.tight_layout()
        plt.savefig(csv_file.replace('.csv', '_plot.png'))
        print(f"График сохранен: {csv_file.replace('.csv', '_plot.png')}")
        plt.show()
        
    except Exception as e:
        print(f"Ошибка анализа данных: {e}")


def test_connection(port=None):
    """Тест подключения и чтения данных"""
    print("=== Тест подключения Firmata ===")
    
    if port is None:
        port = auto_detect_arduino()
        if not port:
            print("Arduino не найден")
            return
    
    logger = FirmataEEGLogger(port=port)
    
    if logger.connect():
        print("\nТест чтения данных (10 секунд)...")
        for i in range(10):
            data = logger.read_analog_data()
            logger.print_latest_data(data)
            time.sleep(1)
        
        logger.close()
        print("\nТест завершен успешно!")
    else:
        print("Не удалось подключиться")


if __name__ == "__main__":
    quick_start(duration_minutes=3, sample_rate=100)