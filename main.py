import webview
import threading
import json
import time
import sys
import os
import csv

try:
    from ref import EEGDataLoggerAdvanced
    from firmata_logger import FirmataEEGLoggerAdvanced
    import serial.tools.list_ports
except ImportError as e:
    print(f"Error importing modules: {e}")
    print("Please install required packages: pip3 install pyserial pyfirmata")
    sys.exit(1)

class EEGApp:
    def __init__(self):
        self.logger = None
        self.is_logging = False
        self.current_data = []
        self.settings = {
            'port': 'COM3',
            'baudrate': 115200,
            'duration': None,
            'protocol': 'pyserial'
        }

    def get_available_ports(self):
        """Получение списка доступных COM портов"""
        ports = list(serial.tools.list_ports.comports())
        return [{'device': p.device, 'description': p.description} for p in ports]
    
    def update_settings(self, port, baudrate, duration, protocol):
        """Обновление настроек подключения"""
        self.settings['port'] = port
        self.settings['baudrate'] = int(baudrate)
        self.settings['duration'] = int(duration) if duration else None
        self.settings['protocol'] = protocol
        return {'status': 'success'}
    
    def start_logging(self):
        """Начало записи данных"""
        if self.is_logging:
            return {'status': 'error', 'message': 'Already logging'}
        
        self.is_logging = True
        self.current_data = []
        
        def log_thread_pyserial():
            self.logger = EEGDataLoggerAdvanced(
                port=self.settings['port'],
                baudrate=self.settings['baudrate']
            )
            
            if not self.logger.connect():
                self.is_logging = False
                return
            
            start_time = time.time()
            
            try:
                while self.is_logging:
                    duration = self.settings['duration']
                    if duration and (time.time() - start_time) > (duration * 60):
                        self.is_logging = False
                        break
                    
                    if self.logger.serial_conn.in_waiting > 0:
                        raw_data = self.logger.serial_conn.read(self.logger.serial_conn.in_waiting)
                        if raw_data:
                            parsed_data = self.logger.parse_bitronics_data(raw_data)
                            if parsed_data:
                                self.logger.save_to_csv(parsed_data)
                                self.current_data.append(parsed_data)
                                if len(self.current_data) > 1000:
                                    self.current_data.pop(0)
                    
                    time.sleep(0.01)
            finally:
                self.logger.close()
        
        def log_thread_firmata():
            self.logger = FirmataEEGLoggerAdvanced(port=self.settings['port'])
            
            if not self.logger.connect():
                self.is_logging = False
                return
            
            start_time = time.time()
            
            try:
                while self.is_logging:
                    duration = self.settings['duration']
                    if duration and (time.time() - start_time) > (duration * 60):
                        self.is_logging = False
                        break
                    
                    data = self.logger.read_analog_data()
                    if data:
                        self.logger.save_to_csv(data)
                        self.current_data.append(data)
                        if len(self.current_data) > 1000:
                            self.current_data.pop(0)
                    
                    time.sleep(0.01)
            finally:
                self.logger.close()
        
        if self.settings['protocol'] == 'firmata':
            threading.Thread(target=log_thread_firmata, daemon=True).start()
        else:
            threading.Thread(target=log_thread_pyserial, daemon=True).start()
        
        return {'status': 'success'}
    
    def stop_logging(self):
        """Остановка записи данных"""
        self.is_logging = False
        return {'status': 'success'}
    
    def get_status(self):
        """Получение текущего статуса"""
        return {
            'is_logging': self.is_logging,
            'data_count': len(self.current_data),
            'csv_file': self.logger.csv_filename if self.logger else None
        }
    
    def get_latest_data(self):
        """Получение последних записанных данных"""
        if len(self.current_data) > 0:
            return self.current_data[-100:]
        return []
    
    def get_csv_files(self):
        """Получение списка сохраненных CSV файлов"""
        files = [f for f in os.listdir('.') if (f.startswith('eeg_data_') or f.startswith('eeg_firmata_data_')) and f.endswith('.csv')]
        return sorted(files, reverse=True)

    def load_csv_data(self, filename):
        """Загрузка данных из CSV файла"""
        data = []
        try:
            with open(filename, 'r') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    data.append(row)
                    if len(data) >= 1000:
                        break
        except:
            pass
        return data

html = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>EEG Data Logger</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { 
            background: #0a0a0a; 
            color: #e5e5e5; 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        }
    </style>
</head>
<body class="p-6">
    <div class="max-w-7xl mx-auto">
        <h1 class="text-3xl font-bold mb-8 text-white">EEG Data Logger</h1>
        
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
            <div class="lg:col-span-1 bg-neutral-900 rounded-2xl p-6 border border-neutral-800">
                <h2 class="text-xl font-semibold mb-4 text-white">Settings</h2>
                
                <div class="space-y-4">
                    <div>
                        <label class="block text-sm mb-2 text-neutral-400">Port</label>
                        <select id="port" class="w-full bg-neutral-800 border border-neutral-700 rounded-xl px-4 py-2 text-white focus:outline-none focus:border-neutral-600">
                            <option>COM3</option>
                        </select>
                        <button onclick="refreshPorts()" class="mt-2 text-sm text-neutral-400 hover:text-white">Refresh Ports</button>
                    </div>
                    
                    <div>
                        <label class="block text-sm mb-2 text-neutral-400">Protocol</label>
                        <select id="protocol" onchange="toggleBaudrate()" class="w-full bg-neutral-800 border border-neutral-700 rounded-xl px-4 py-2 text-white focus:outline-none focus:border-neutral-600">
                            <option value="pyserial">PySerial</option>
                            <option value="firmata">Firmata</option>
                        </select>
                    </div>
                    
                    <div id="baudrateDiv">
                        <label class="block text-sm mb-2 text-neutral-400">Baudrate</label>
                        <input type="number" id="baudrate" value="115200" class="w-full bg-neutral-800 border border-neutral-700 rounded-xl px-4 py-2 text-white focus:outline-none focus:border-neutral-600">
                    </div>
                    
                    <div>
                        <label class="block text-sm mb-2 text-neutral-400">Duration (minutes, 0 = infinite)</label>
                        <input type="number" id="duration" value="0" class="w-full bg-neutral-800 border border-neutral-700 rounded-xl px-4 py-2 text-white focus:outline-none focus:border-neutral-600">
                    </div>
                    
                    <button onclick="updateSettings()" class="w-full bg-neutral-800 hover:bg-neutral-700 border border-neutral-700 rounded-xl px-4 py-3 text-white font-medium transition">
                        Update Settings
                    </button>
                </div>
            </div>
            
            <div class="lg:col-span-1 bg-neutral-900 rounded-2xl p-6 border border-neutral-800">
                <h2 class="text-xl font-semibold mb-4 text-white">Control</h2>
                
                <div class="space-y-4">
                    <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                        <div class="text-sm text-neutral-400 mb-1">Status</div>
                        <div id="status" class="text-lg font-semibold text-white">Idle</div>
                    </div>
                    
                    <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                        <div class="text-sm text-neutral-400 mb-1">Data Points</div>
                        <div id="dataCount" class="text-lg font-semibold text-white">0</div>
                    </div>
                    
                    <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                        <div class="text-sm text-neutral-400 mb-1">CSV File</div>
                        <div id="csvFile" class="text-sm text-white truncate">None</div>
                    </div>
                    
                    <button id="startBtn" onclick="startLogging()" class="w-full bg-white hover:bg-neutral-200 text-black rounded-xl px-4 py-3 font-medium transition">
                        Start Logging
                    </button>
                    
                    <button id="stopBtn" onclick="stopLogging()" disabled class="w-full bg-neutral-800 hover:bg-neutral-700 border border-neutral-700 rounded-xl px-4 py-3 text-white font-medium transition disabled:opacity-50 disabled:cursor-not-allowed">
                        Stop Logging
                    </button>
                </div>
            </div>
            
            <div class="lg:col-span-1 bg-neutral-900 rounded-2xl p-6 border border-neutral-800">
                <h2 class="text-xl font-semibold mb-4 text-white">Saved Files</h2>
                
                <div id="filesList" class="space-y-2 max-h-96 overflow-y-auto">
                    <div class="text-sm text-neutral-400">No files yet</div>
                </div>
            </div>
        </div>
        
        <div class="bg-neutral-900 rounded-2xl p-6 border border-neutral-800">
            <h2 class="text-xl font-semibold mb-4 text-white">Live Data Visualization</h2>
            
            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                    <h3 class="text-sm font-medium mb-2 text-neutral-400">Channel A0</h3>
                    <canvas id="chartA0"></canvas>
                </div>
                
                <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                    <h3 class="text-sm font-medium mb-2 text-neutral-400">Channel A1</h3>
                    <canvas id="chartA1"></canvas>
                </div>
                
                <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                    <h3 class="text-sm font-medium mb-2 text-neutral-400">Channel A2</h3>
                    <canvas id="chartA2"></canvas>
                </div>
                
                <div class="bg-neutral-800 rounded-xl p-4 border border-neutral-700">
                    <h3 class="text-sm font-medium mb-2 text-neutral-400">Channel A3</h3>
                    <canvas id="chartA3"></canvas>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        console.log('Starting initialization...');
        document.addEventListener('DOMContentLoaded', () => {
            console.log('DOM loaded');
            document.body.style.background = '#0a0a0a';
        });
        
        const charts = {};
        const channels = ['A0', 'A1', 'A2', 'A3'];
        
        function toggleBaudrate() {
            const protocol = document.getElementById('protocol').value;
            const baudrateDiv = document.getElementById('baudrateDiv');
            baudrateDiv.style.display = protocol === 'firmata' ? 'none' : 'block';
        }
        
        function initCharts() {
            console.log('Initializing charts...');
            channels.forEach(channel => {
                const canvas = document.getElementById(`chart${channel}`);
                if (!canvas) {
                    console.error(`Canvas not found: chart${channel}`);
                    return;
                }
                const ctx = canvas.getContext('2d');
                charts[channel] = new Chart(ctx, {
                type: 'line',
                data: {
                    labels: [],
                    datasets: [{
                        label: channel,
                        data: [],
                        borderColor: '#ffffff',
                        backgroundColor: 'rgba(255, 255, 255, 0.1)',
                        borderWidth: 2,
                        tension: 0.4,
                        pointRadius: 0
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true,
                    plugins: {
                        legend: { display: false }
                    },
                    scales: {
                        x: { 
                            display: false,
                            grid: { color: '#262626' }
                        },
                        y: { 
                            grid: { color: '#262626' },
                            ticks: { color: '#737373' }
                        }
                    },
                    animation: false
                }
                });
            });
            console.log('Charts initialized');
        }
        
        async function refreshPorts() {
            const ports = await pywebview.api.get_available_ports();
            const select = document.getElementById('port');
            select.innerHTML = ports.map(p => 
                `<option value="${p.device}">${p.device} - ${p.description}</option>`
            ).join('');
        }
        
        async function updateSettings() {
            const port = document.getElementById('port').value;
            const baudrate = document.getElementById('baudrate').value;
            const duration = document.getElementById('duration').value;
            const protocol = document.getElementById('protocol').value;
            await pywebview.api.update_settings(port, baudrate, duration || null, protocol);
        }
        
        async function startLogging() {
            await updateSettings();
            await pywebview.api.start_logging();
            document.getElementById('startBtn').disabled = true;
            document.getElementById('stopBtn').disabled = false;
        }
        
        async function stopLogging() {
            await pywebview.api.stop_logging();
            document.getElementById('startBtn').disabled = false;
            document.getElementById('stopBtn').disabled = true;
        }
        
        async function loadCsvFile(filename) {
            const data = await pywebview.api.load_csv_data(filename);
            updateChartsWithData(data);
        }
        
        function updateChartsWithData(data) {
            channels.forEach(channel => {
                const values = data.map(d => parseFloat(d[channel]) || 0);
                const labels = Array.from({length: values.length}, (_, i) => i);
                
                charts[channel].data.labels = labels;
                charts[channel].data.datasets[0].data = values;
                charts[channel].update();
            });
        }
        
        async function updateStatus() {
            const status = await pywebview.api.get_status();
            document.getElementById('status').textContent = status.is_logging ? 'Logging' : 'Idle';
            document.getElementById('dataCount').textContent = status.data_count;
            document.getElementById('csvFile').textContent = status.csv_file || 'None';
            
            if (status.is_logging) {
                const data = await pywebview.api.get_latest_data();
                if (data.length > 0) {
                    updateChartsWithData(data);
                }
            }
        }
        
        async function updateFilesList() {
            const files = await pywebview.api.get_csv_files();
            const filesList = document.getElementById('filesList');
            
            if (files.length === 0) {
                filesList.innerHTML = '<div class="text-sm text-neutral-400">No files yet</div>';
            } else {
                filesList.innerHTML = files.map(f => 
                    `<button onclick="loadCsvFile('${f}')" class="w-full text-left bg-neutral-800 hover:bg-neutral-700 border border-neutral-700 rounded-xl px-4 py-2 text-sm text-white transition truncate">
                        ${f}
                    </button>`
                ).join('');
            }
        }
        
        window.addEventListener('pywebviewready', () => {
            console.log('pywebview ready');
            initCharts();
            refreshPorts();
            updateFilesList();
            toggleBaudrate();
            setInterval(updateStatus, 500);
            setInterval(updateFilesList, 5000);
        });
        
        if (typeof Chart === 'undefined') {
            console.error('Chart.js not loaded!');
        } else {
            console.log('Chart.js loaded successfully');
        }
        
        console.log('Script loaded');
    </script>
</body>
</html>
"""

def main():
    print("Starting EEG Data Logger...")
    app = EEGApp()
    
    window = webview.create_window(
        'EEG Data Logger',
        html=html,
        js_api=app,
        width=1400,
        height=900,
        background_color='#0a0a0a',
        resizable=True,
        text_select=True
    )
    print("Window created, starting webview...")
    webview.start(debug=True)

if __name__ == '__main__':
    main()
