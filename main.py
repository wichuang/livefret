import pyaudio
import numpy as np
import pygame
import pygame.midi
import threading
import queue
import time
import mido
import wave
import os

# --- 音訊設定 ---
FORMAT = pyaudio.paFloat32
CHANNELS = 2
RATE = 44100
CHUNK = 2048 
SILENCE_THRESHOLD = 0.01

# 指定輸入裝置名稱關鍵字 (例如 "BlackHole" 或 "Scarlett")
# 設為 None 則自動優先尋找 Scarlett，若無則選第一個可用裝置
INPUT_DEVICE_KEYWORD = None 

# --- 吉他頻率範圍 ---
MIN_FREQ = 70
MAX_FREQ = 1200

# --- GUI 設定 ---
WIDTH, HEIGHT = 1200, 500
FPS = 30
STRINGS = 6
FRETS = 22

# 指板位置與高度
# 再往下移一些，給上方控制列與第二排控制空間
FRETBOARD_TOP = 170
FRETBOARD_HEIGHT = 170

STRING_FREQS = [329.63, 246.94, 196.00, 146.83, 110.00, 82.41] 
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# 調性與音階型態定義
KEY_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

SCALE_TYPES = [
    "Major (Ionian)",
    "Dorian",
    "Phrygian",
    "Lydian",
    "Natural Minor (Aeolian)",
    "Locrian",
    "Harmonic Minor",
    "Melodic Minor",
    "Major Pentatonic",
    "Minor Pentatonic",
    "Blues",
    "Whole Tone",
    "Diminished (Half-Whole)",
    "Diminished (Whole-Half)",
    "Chromatic",
    "Phrygian Dominant",
    "Hungarian Minor",
    "Japanese (In Sen)",
    "Arabic (Double Harmonic)",
]

SCALE_INTERVALS = {
    "Major (Ionian)":            [0, 2, 4, 5, 7, 9, 11],
    "Dorian":                    [0, 2, 3, 5, 7, 9, 10],
    "Phrygian":                  [0, 1, 3, 5, 7, 8, 10],
    "Lydian":                    [0, 2, 4, 6, 7, 9, 11],
    "Natural Minor (Aeolian)":   [0, 2, 3, 5, 7, 8, 10],
    "Locrian":                   [0, 1, 3, 5, 6, 8, 10],
    "Harmonic Minor":            [0, 2, 3, 5, 7, 8, 11],
    "Melodic Minor":             [0, 2, 3, 5, 7, 9, 11],
    "Major Pentatonic":          [0, 2, 4, 7, 9],
    "Minor Pentatonic":          [0, 3, 5, 7, 10],
    "Blues":                     [0, 3, 5, 6, 7, 10],
    "Whole Tone":                [0, 2, 4, 6, 8, 10],
    "Diminished (Half-Whole)":   [0, 1, 3, 4, 6, 7, 9, 10],
    "Diminished (Whole-Half)":   [0, 2, 3, 5, 6, 8, 9, 11],
    "Chromatic":                 list(range(12)),
    "Phrygian Dominant":         [0, 1, 4, 5, 7, 8, 10],
    "Hungarian Minor":           [0, 2, 3, 6, 7, 8, 11],
    "Japanese (In Sen)":         [0, 1, 5, 7, 10],
    "Arabic (Double Harmonic)":  [0, 1, 4, 5, 7, 8, 11],
}

# 顏色
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
GRAY = (150, 150, 150)
GOLD = (212, 175, 55)
RED = (255, 50, 50)
BLUE_GHOST = (200, 200, 255)
KEY_WHITE = (240, 240, 240)
KEY_BLACK = (30, 30, 30)
KEY_ACTIVE = (255, 100, 100) 

class Synthesizer:
    def __init__(self):
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            self.sounds = {}
            print("Generating synth sounds...")
            self.generate_sounds()
        except Exception as e:
            print(f"Synth Init Error: {e}")

    def generate_sounds(self):
        for note in range(21, 109):
            freq = 440.0 * (2 ** ((note - 69) / 12.0))
            self.sounds[note] = self.make_sound(freq)

    def make_sound(self, freq, duration=0.5):
        sample_rate = 44100
        n_samples = int(sample_rate * duration)
        t = np.linspace(0, duration, n_samples, False)
        wave = 0.6 * np.sin(2 * np.pi * freq * t) + \
               0.3 * np.sin(2 * np.pi * freq * 2 * t) + \
               0.1 * np.sin(2 * np.pi * freq * 3 * t)
        decay = np.linspace(1, 0, n_samples)
        wave = (wave * decay * 32767).astype(np.int16)
        stereo_wave = np.column_stack((wave, wave))
        return pygame.mixer.Sound(stereo_wave)

    def play(self, note):
        if note in self.sounds:
            self.sounds[note].play()

class GuitarVisualizer:
    def __init__(self):
        pygame.init()
        pygame.midi.init()
        
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("LiveFret (Audio + MIDI + Piano)")
        self.clock = pygame.time.Clock()
        
        self.current_note = ""
        self.current_freq = 0.0
        self.note_queue = queue.Queue()
        
        self.is_sound_enabled = False 
        self.use_midi_out = False
        self.midi_out = None
        self.setup_midi_output()
        self.synth = Synthesizer()

        self.last_hand_pos = (5, 5) 
        self.target_fret_pos = 0 
        self.fret_window_size = 4 
        
        # --- SCALE PRESETS (A 模式：一次顯示一個，但可以有三組設定) ---
        self.key_names = KEY_NAMES
        self.scale_type_names = SCALE_TYPES

        # 三組預設：可以之後在 UI 中修改
        self.scale_presets = [
            {"root_index": self.key_names.index("G"), "scale_index": self.scale_type_names.index("Harmonic Minor")},
            {"root_index": self.key_names.index("A"), "scale_index": self.scale_type_names.index("Minor Pentatonic")},
            {"root_index": self.key_names.index("E"), "scale_index": self.scale_type_names.index("Harmonic Minor")},
        ]
        self.current_preset = 0  # 0,1,2 -> SCALE 1/2/3

        # 畫面模式：live = 自己彈；analyze = 播 YouTube/外部音源
        self.view_mode = "live"

        # 音訊輸入裝置下拉選單狀態
        self.audio_devices = []          # [(device_id, name), ...]
        self.selected_device_idx = 0     # index in audio_devices
        self.selected_device_id = None   # 目前選擇的 device_id，給 audio thread 用
        self.dropdown_open = False       # audio device dropdown
        self.dropdown_rect = None
        self.dropdown_item_rects = []

        # KEY 下拉選單
        self.key_dropdown_open = False
        self.key_dropdown_rect = None
        self.key_dropdown_item_rects = []

        # SCALE TYPE 下拉選單
        self.scale_dropdown_open = False
        self.scale_dropdown_rect = None
        self.scale_dropdown_item_rects = []

        # SCALE PRESET 及 MODE / SOUND / OUT 切換按鈕
        self.preset_button_rects = []   # [(rect, index)]
        self.mode_dropdown_open = False
        self.mode_dropdown_rect = None
        self.mode_dropdown_item_rects = []
        self.sound_button_rect = None
        self.out_button_rect = None

        # POS / REC 控制
        self.pos_dropdown_open = False
        self.pos_dropdown_rect = None
        self.pos_dropdown_item_rects = []  # (rect, start_fret)
        self.midi_button_rect = None
        self.audio_button_rect = None

        # MIDI 錄製狀態
        self.is_recording = False
        self.recorded_events = []   # list of (timestamp, mido.Message)
        self.record_start_time = None

        # 音訊錄製狀態（例如從 BlackHole 錄下系統 / YouTube 音訊）
        self.is_audio_recording = False
        self.audio_record_file = None
        self.audio_record_filename = None

        # 從音訊偵測出來的音符事件（給 YouTube/BlackHole 錄音時用）
        self.is_detect_logging = False
        self.detected_events = []   # list of (timestamp, mido.Message)

        self.init_audio_devices()

    def setup_midi_output(self):
        try:
            for i in range(pygame.midi.get_count()):
                info = pygame.midi.get_device_info(i)
                if info[3] == 1: 
                    if "MPK" not in info[1].decode() and "Akai" not in info[1].decode():
                        self.midi_out = pygame.midi.Output(i)
                        print(f"MIDI Output set to device {i}: {info[1].decode()}")
                        return
            print("No suitable MIDI Output found (skipping MPK).")
        except Exception as e:
            print(f"MIDI Output Init Failed: {e}")

    # 依照 root key 與 scale 類型產生音名集合，例如 {"C","D","E",...}
    def get_scale_notes(self, root_name, scale_type_name):
        intervals = SCALE_INTERVALS.get(scale_type_name, SCALE_INTERVALS["Major (Ionian)"])
        chromatic = KEY_NAMES
        # 處理 Db / Eb ... 轉成 # 系統
        root_str = (
            root_name.replace("Db", "C#")
            .replace("Eb", "D#")
            .replace("Gb", "F#")
            .replace("Ab", "G#")
            .replace("Bb", "A#")
        )
        start_idx = chromatic.index(root_str)
        scale_notes = set()
        for interval in intervals:
            scale_notes.add(chromatic[(start_idx + interval) % 12])
        return scale_notes

    def init_audio_devices(self):
        """列出可用音訊輸入裝置，並設定預設選取的裝置。"""
        pa = pyaudio.PyAudio()
        print("\n--- 可用音訊輸入裝置 ---")
        self.audio_devices = []
        target_name = INPUT_DEVICE_KEYWORD.lower() if INPUT_DEVICE_KEYWORD else None

        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get("maxInputChannels") > 0:
                name = info.get("name")
                print(f"ID {i}: {name}")
                self.audio_devices.append((i, name))

        print("------------------------\n")

        if not self.audio_devices:
            self.selected_device_idx = 0
            self.selected_device_id = None
            pa.terminate()
            return

        # 預設優先使用關鍵字，其次 Scarlett，其次第一個裝置
        default_idx = 0
        if target_name:
            for idx, (dev_id, name) in enumerate(self.audio_devices):
                if target_name in name.lower():
                    default_idx = idx
                    break
        else:
            for idx, (dev_id, name) in enumerate(self.audio_devices):
                if "scarlett" in name.lower():
                    default_idx = idx
                    break

        self.selected_device_idx = default_idx
        self.selected_device_id = self.audio_devices[default_idx][0]
        pa.terminate()

    def record_midi_event(self, msg):
        """由 MIDI 執行緒呼叫，將事件寫入錄製列表。"""
        if not self.is_recording:
            return
        # 使用絕對時間，再在存檔時計算 delta
        self.recorded_events.append((time.time(), msg.copy()))

    def record_detected_event(self, msg, timestamp=None):
        """由音訊執行緒呼叫，用於紀錄從音訊偵測出的 note_on / note_off 事件。"""
        if not self.is_detect_logging:
            return
        if timestamp is None:
            timestamp = time.time()
        self.detected_events.append((timestamp, msg.copy()))

    def start_audio_recording(self):
        """開始錄製目前輸入裝置的原始音訊到 WAV 檔，並同時開始記錄偵測到的音符。"""
        if self.is_audio_recording:
            return
        filename = f"audio_recording_{time.strftime('%Y%m%d_%H%M%S')}.wav"
        try:
            wf = wave.open(filename, "wb")
            wf.setnchannels(CHANNELS)
            # 使用 32-bit (4 bytes) 取樣寬度，和 PyAudio 的 paFloat32 對齊
            wf.setsampwidth(4)
            wf.setframerate(RATE)
            self.audio_record_file = wf
            self.audio_record_filename = filename
            self.is_audio_recording = True

            # 啟動偵測音符的記錄
            self.is_detect_logging = True
            self.detected_events = []

            print(f"Audio recording started: {filename}")
        except Exception as e:
            print(f"Failed to start audio recording: {e}")
            self.is_audio_recording = False
            self.audio_record_file = None
            self.audio_record_filename = None
            self.is_detect_logging = False
            self.detected_events = []

    def stop_audio_recording(self):
        """停止錄製並關閉檔案，並將偵測到的音符存成 MIDI。"""
        if not self.is_audio_recording:
            return

        # 保留當前音訊檔名，給 notes 檔案一起用
        audio_filename = self.audio_record_filename

        self.is_audio_recording = False
        try:
            if self.audio_record_file is not None:
                self.audio_record_file.close()
                print(f"Audio recording saved to {self.audio_record_filename}")
        except Exception as e:
            print(f"Failed to finalize audio recording: {e}")
        finally:
            self.audio_record_file = None
            self.audio_record_filename = None

        # 停止記錄偵測到的音符並存檔
        self.is_detect_logging = False
        self.save_detected_notes(audio_filename)

    def save_midi_recording(self):
        """將錄製到的 MIDI 事件存成 .mid 檔。"""
        if not self.recorded_events:
            print("No MIDI events recorded; nothing to save.")
            return

        try:
            mid = mido.MidiFile()
            track = mido.MidiTrack()
            mid.tracks.append(track)

            tempo = 500000  # 120 BPM
            ticks_per_beat = mid.ticks_per_beat
            track.append(mido.MetaMessage('set_tempo', tempo=tempo, time=0))

            events = sorted(self.recorded_events, key=lambda e: e[0])
            start_time = events[0][0]
            last_time = start_time

            for t, msg in events:
                delta_sec = t - last_time
                delta_ticks = int(mido.second2tick(delta_sec, ticks_per_beat, tempo))
                msg.time = delta_ticks
                track.append(msg)
                last_time = t

            filename = f"midi_recording_{time.strftime('%Y%m%d_%H%M%S')}.mid"
            mid.save(filename)
            print(f"MIDI recording saved to {filename}")
        except Exception as e:
            print(f"Failed to save MIDI recording: {e}")

    def save_detected_notes(self, audio_filename=None):
        """將從音訊偵測到的音符事件存成 MIDI 檔，方便之後在 DAW 裡分析。"""
        if not self.detected_events:
            print("No detected notes recorded; nothing to save.")
            return

        try:
            mid = mido.MidiFile()
            track = mido.MidiTrack()
            mid.tracks.append(track)

            tempo = 500000  # 120 BPM
            ticks_per_beat = mid.ticks_per_beat
            track.append(mido.MetaMessage('set_tempo', tempo=tempo, time=0))

            events = sorted(self.detected_events, key=lambda e: e[0])
            start_time = events[0][0]
            last_time = start_time

            for t, msg in events:
                delta_sec = t - last_time
                delta_ticks = int(mido.second2tick(delta_sec, ticks_per_beat, tempo))
                msg.time = delta_ticks
                track.append(msg)
                last_time = t

            if audio_filename:
                base, _ = os.path.splitext(audio_filename)
                filename = f"{base}_notes.mid"
            else:
                filename = f"audio_notes_{time.strftime('%Y%m%d_%H%M%S')}.mid"

            mid.save(filename)
            print(f"Detected notes MIDI saved to {filename}")
        except Exception as e:
            print(f"Failed to save detected notes: {e}")

    def draw_scale_controls(self, root_name, scale_type):
        """畫出 SCALE PRESET / KEY / SCALE TYPE / MODE / SOUND / OUT 的控制元件。"""
        font = pygame.font.SysFont(None, 20)
        label_font = pygame.font.SysFont(None, 16)

        # y 座標基準（第一排控制）
        base_x, base_y = 20, 70
        box_w, box_h = 40, 24

        # 分組標籤
        # PRESET
        self.screen.blit(label_font.render("PRESET", True, BLACK), (base_x, base_y - 16))

        # --- SCALE PRESET TOGGLES (S1, S2, S3) ---
        self.preset_button_rects = []
        for i in range(3):
            rect = pygame.Rect(base_x + i * (box_w + 8), base_y, box_w, box_h)
            self.preset_button_rects.append((rect, i))
            bg = (80, 160, 255) if i == self.current_preset else (220, 220, 220)
            pygame.draw.rect(self.screen, bg, rect)
            pygame.draw.rect(self.screen, BLACK, rect, 1)
            label = f"S{i+1}"
            txt = font.render(label, True, BLACK)
            self.screen.blit(txt, (rect.x + 8, rect.y + 4))

        # --- MODE DROPDOWN (LIVE / ANALYZE) ---
        mode_y = base_y
        mode_w, mode_h = 130, 24
        mode_label_x = base_x + 3 * (box_w + 8) + 20
        self.screen.blit(label_font.render("MODE", True, BLACK), (mode_label_x, mode_y - 16))

        mode_x = mode_label_x
        pygame.draw.rect(self.screen, WHITE, (mode_x, mode_y, mode_w, mode_h))
        pygame.draw.rect(self.screen, BLACK, (mode_x, mode_y, mode_w, mode_h), 1)
        mode_label = "Live" if self.view_mode == "live" else "Analyze"
        self.screen.blit(font.render(mode_label, True, BLACK), (mode_x + 8, mode_y + 4))
        pygame.draw.polygon(
            self.screen,
            BLACK,
            [(mode_x + mode_w - 16, mode_y + 8), (mode_x + mode_w - 6, mode_y + 8), (mode_x + mode_w - 11, mode_y + 16)],
        )
        self.mode_dropdown_rect = pygame.Rect(mode_x, mode_y, mode_w, mode_h)
        self.mode_dropdown_item_rects = []
        if self.mode_dropdown_open:
            modes = [("Live", "live"), ("Analyze", "analyze")]
            for idx, (label, value) in enumerate(modes):
                item_y = mode_y + mode_h * (idx + 1)
                rect = pygame.Rect(mode_x, item_y, mode_w, mode_h)
                self.mode_dropdown_item_rects.append((rect, value))
                bg = (220, 220, 220) if value == self.view_mode else (245, 245, 245)
                pygame.draw.rect(self.screen, bg, rect)
                pygame.draw.rect(self.screen, BLACK, rect, 1)
                self.screen.blit(font.render(label, True, BLACK), (rect.x + 8, rect.y + 4))

        # --- SOUND / OUT TOGGLES ---
        snd_label_x = mode_x + mode_w + 24
        self.screen.blit(label_font.render("SOUND", True, BLACK), (snd_label_x, mode_y - 16))
        snd_rect = pygame.Rect(snd_label_x, mode_y, 90, mode_h)
        out_label_x = snd_rect.right + 16
        self.screen.blit(label_font.render("OUT", True, BLACK), (out_label_x, mode_y - 16))
        out_rect = pygame.Rect(out_label_x, mode_y, 90, mode_h)
        self.sound_button_rect = snd_rect
        self.out_button_rect = out_rect

        snd_bg = (120, 200, 120) if self.is_sound_enabled else (220, 220, 220)
        out_bg = (120, 200, 120) if self.use_midi_out else (220, 220, 220)
        pygame.draw.rect(self.screen, snd_bg, snd_rect)
        pygame.draw.rect(self.screen, BLACK, snd_rect, 1)
        pygame.draw.rect(self.screen, out_bg, out_rect)
        pygame.draw.rect(self.screen, BLACK, out_rect, 1)
        snd_label = "SOUND ON" if self.is_sound_enabled else "SOUND OFF"
        # use_midi_out = True  表示走 MIDI；False 表示走內部/音訊路由（這裡標成 WAV）
        out_label = "OUT MIDI" if self.use_midi_out else "OUT WAV"
        self.screen.blit(font.render(snd_label, True, BLACK), (snd_rect.x + 4, snd_rect.y + 4))
        self.screen.blit(font.render(out_label, True, BLACK), (out_rect.x + 4, out_rect.y + 4))

        # 第二排控制：KEY / SCALE / POS / REC
        second_y = base_y + box_h + 18

        # --- KEY DROPDOWN ---
        key_box_w, key_box_h = 80, 26
        key_x, key_y = 20, second_y
        self.screen.blit(label_font.render("KEY", True, BLACK), (key_x, key_y - 16))
        pygame.draw.rect(self.screen, WHITE, (key_x, key_y, key_box_w, key_box_h))
        pygame.draw.rect(self.screen, BLACK, (key_x, key_y, key_box_w, key_box_h), 1)
        key_label = root_name
        key_txt = font.render(key_label, True, BLACK)
        self.screen.blit(key_txt, (key_x + 8, key_y + 4))
        pygame.draw.polygon(
            self.screen,
            BLACK,
            [(key_x + key_box_w - 16, key_y + 8), (key_x + key_box_w - 6, key_y + 8), (key_x + key_box_w - 11, key_y + 16)],
        )
        self.key_dropdown_rect = pygame.Rect(key_x, key_y, key_box_w, key_box_h)
        self.key_dropdown_item_rects = []

        if self.key_dropdown_open:
            for idx, name in enumerate(self.key_names):
                item_y = key_y + key_box_h * (idx + 1)
                rect = pygame.Rect(key_x, item_y, key_box_w, key_box_h)
                self.key_dropdown_item_rects.append((rect, idx))
                bg = (220, 220, 220) if name == root_name else (245, 245, 245)
                pygame.draw.rect(self.screen, bg, rect)
                pygame.draw.rect(self.screen, BLACK, rect, 1)
                txt = font.render(name, True, BLACK)
                self.screen.blit(txt, (rect.x + 8, rect.y + 4))

        # --- SCALE TYPE DROPDOWN ---
        scale_box_w, scale_box_h = 260, 26
        scale_x, scale_y = key_x + key_box_w + 32, key_y
        self.screen.blit(label_font.render("SCALE", True, BLACK), (scale_x, scale_y - 16))
        pygame.draw.rect(self.screen, WHITE, (scale_x, scale_y, scale_box_w, scale_box_h))
        pygame.draw.rect(self.screen, BLACK, (scale_x, scale_y, scale_box_w, scale_box_h), 1)
        scale_label = scale_type
        if len(scale_label) > 24:
            scale_label = scale_label[:21] + "..."
        scale_txt = font.render(scale_label, True, BLACK)
        self.screen.blit(scale_txt, (scale_x + 8, scale_y + 4))
        pygame.draw.polygon(
            self.screen,
            BLACK,
            [(scale_x + scale_box_w - 16, scale_y + 8), (scale_x + scale_box_w - 6, scale_y + 8), (scale_x + scale_box_w - 11, scale_y + 16)],
        )
        self.scale_dropdown_rect = pygame.Rect(scale_x, scale_y, scale_box_w, scale_box_h)
        self.scale_dropdown_item_rects = []

        if self.scale_dropdown_open:
            for idx, name in enumerate(self.scale_type_names):
                item_y = scale_y + scale_box_h * (idx + 1)
                rect = pygame.Rect(scale_x, item_y, scale_box_w, scale_box_h)
                self.scale_dropdown_item_rects.append((rect, idx))
                bg = (220, 220, 220) if name == scale_type else (245, 245, 245)
                pygame.draw.rect(self.screen, bg, rect)
                pygame.draw.rect(self.screen, BLACK, rect, 1)
                label = name
                if len(label) > 24:
                    label = label[:21] + "..."
                txt = font.render(label, True, BLACK)
                self.screen.blit(txt, (rect.x + 8, rect.y + 4))

        # --- POS DROPDOWN ---
        pos_box_w, pos_box_h = 90, 26
        pos_x, pos_y = scale_x + scale_box_w + 32, key_y
        self.screen.blit(label_font.render("POS", True, BLACK), (pos_x, pos_y - 16))
        pygame.draw.rect(self.screen, WHITE, (pos_x, pos_y, pos_box_w, pos_box_h))
        pygame.draw.rect(self.screen, BLACK, (pos_x, pos_y, pos_box_w, pos_box_h), 1)
        pos_label = f"{self.target_fret_pos}-{self.target_fret_pos + self.fret_window_size}"
        pos_txt = font.render(pos_label, True, BLACK)
        self.screen.blit(pos_txt, (pos_x + 6, pos_y + 4))
        pygame.draw.polygon(
            self.screen,
            BLACK,
            [(pos_x + pos_box_w - 16, pos_y + 8), (pos_x + pos_box_w - 6, pos_y + 8), (pos_x + pos_box_w - 11, pos_y + 16)],
        )
        self.pos_dropdown_rect = pygame.Rect(pos_x, pos_y, pos_box_w, pos_box_h)
        self.pos_dropdown_item_rects = []
        if self.pos_dropdown_open:
            max_start = FRETS - self.fret_window_size
            for start in range(max_start + 1):
                item_y = pos_y + pos_box_h * (start + 1)
                rect = pygame.Rect(pos_x, item_y, pos_box_w, pos_box_h)
                self.pos_dropdown_item_rects.append((rect, start))
                bg = (220, 220, 220) if start == self.target_fret_pos else (245, 245, 245)
                pygame.draw.rect(self.screen, bg, rect)
                pygame.draw.rect(self.screen, BLACK, rect, 1)
                label = f"{start}-{start + self.fret_window_size}"
                txt = font.render(label, True, BLACK)
                self.screen.blit(txt, (rect.x + 6, rect.y + 4))

        # --- MIDI / AUDIO REC TOGGLES ---
        rec_y = pos_y
        midi_x = pos_x + pos_box_w + 32
        self.screen.blit(label_font.render("REC", True, BLACK), (midi_x, rec_y - 16))
        midi_rect = pygame.Rect(midi_x, rec_y, 90, pos_box_h)
        audio_rect = pygame.Rect(midi_rect.right + 8, rec_y, 110, pos_box_h)
        self.midi_button_rect = midi_rect
        self.audio_button_rect = audio_rect

        midi_bg = (120, 200, 120) if self.is_recording else (220, 220, 220)
        audio_bg = (120, 200, 120) if self.is_audio_recording else (220, 220, 220)
        pygame.draw.rect(self.screen, midi_bg, midi_rect)
        pygame.draw.rect(self.screen, BLACK, midi_rect, 1)
        pygame.draw.rect(self.screen, audio_bg, audio_rect)
        pygame.draw.rect(self.screen, BLACK, audio_rect, 1)
        midi_label = "MIDI REC"
        audio_label = "AUDIO REC"
        self.screen.blit(font.render(midi_label, True, BLACK), (midi_rect.x + 6, midi_rect.y + 4))
        self.screen.blit(font.render(audio_label, True, BLACK), (audio_rect.x + 6, audio_rect.y + 4))

    def draw_device_dropdown(self):
        """在畫面右上方畫出音訊輸入裝置的下拉選單。"""
        box_w, box_h = 260, 28
        x = WIDTH - box_w - 20
        # 往下移一點，避免被視窗上方邊框擋住
        y = 40
        font = pygame.font.SysFont(None, 20)

        # 外框
        pygame.draw.rect(self.screen, WHITE, (x, y, box_w, box_h))
        pygame.draw.rect(self.screen, BLACK, (x, y, box_w, box_h), 1)

        # 顯示目前選取的裝置名稱
        if self.audio_devices:
            _, name = self.audio_devices[self.selected_device_idx]
            label = name
        else:
            label = "No Input Devices"
        if len(label) > 26:
            label = label[:23] + "..."
        text_surf = font.render(label, True, BLACK)
        self.screen.blit(text_surf, (x + 8, y + 5))

        # 下拉箭頭
        pygame.draw.polygon(
            self.screen,
            BLACK,
            [(x + box_w - 18, y + 10), (x + box_w - 8, y + 10), (x + box_w - 13, y + 18)],
        )

        self.dropdown_rect = pygame.Rect(x, y, box_w, box_h)
        self.dropdown_item_rects = []

        if self.dropdown_open and self.audio_devices:
            for idx, (_, name) in enumerate(self.audio_devices):
                item_y = y + box_h * (idx + 1)
                rect = pygame.Rect(x, item_y, box_w, box_h)
                self.dropdown_item_rects.append(rect)
                bg = (220, 220, 220) if idx == self.selected_device_idx else (245, 245, 245)
                pygame.draw.rect(self.screen, bg, rect)
                pygame.draw.rect(self.screen, BLACK, rect, 1)
                label = name
                if len(label) > 26:
                    label = label[:23] + "..."
                text_surf = font.render(label, True, BLACK)
                self.screen.blit(text_surf, (x + 8, item_y + 5))

    def get_note_name_only(self, freq):
        if freq == 0: return ""
        h = 12 * np.log2(freq / 440.0)
        n = int(round(h))
        return NOTE_NAMES[(n + 69) % 12]

    def freq_to_note_name(self, freq):
        if freq == 0: return ""
        h = 12 * np.log2(freq / 440.0)
        n = int(round(h))
        note = NOTE_NAMES[(n + 69) % 12]
        octave = (n + 69) // 12 - 1
        return f"{note}{octave}"
    
    def freq_to_midi_number(self, freq):
        if freq == 0: return 0
        h = 12 * np.log2(freq / 440.0)
        return int(round(h)) + 69

    def get_best_fret_position(self, freq):
        positions = []
        if freq < 70: return None, positions
        tolerance = 0.03
        for s_idx, open_freq in enumerate(STRING_FREQS):
            for fret in range(FRETS + 1):
                fret_freq = open_freq * (2 ** (fret / 12.0))
                if abs(fret_freq - freq) / freq < tolerance:
                    positions.append((s_idx, fret))
        if not positions: return None, []
        best_pos, min_score = None, float('inf')
        last_s, last_f = self.last_hand_pos
        min_target, max_target = self.target_fret_pos, self.target_fret_pos + self.fret_window_size
        for pos in positions:
            s, f = pos
            score = abs(f - last_f) * 0.5 + abs(s - last_s) * 1.0 
            if min_target <= f <= max_target: score -= 100 
            else: score += (min_target - f if f < min_target else f - max_target) * 10
            if score < min_score: min_score, best_pos = score, pos
        if best_pos: self.last_hand_pos = best_pos
        return best_pos, positions

    def draw_piano(self):
        start_note, num_keys = 36, 49 
        key_width, key_height, start_x, start_y = WIDTH/30, 120, 50, 350
        active_midi = self.freq_to_midi_number(self.current_freq) if self.current_freq > 0 else -1
        white_key_index, white_key_positions = 0, {}
        for i in range(num_keys):
            if (start_note + i) % 12 not in [1, 3, 6, 8, 10]:
                x = start_x + white_key_index * key_width
                color = KEY_ACTIVE if (start_note + i) == active_midi else KEY_WHITE
                pygame.draw.rect(self.screen, color, (x, start_y, key_width-1, key_height))
                pygame.draw.rect(self.screen, BLACK, (x, start_y, key_width-1, key_height), 1)
                white_key_positions[start_note + i], white_key_index = x, white_key_index + 1
        for i in range(num_keys):
            if (start_note + i) % 12 in [1, 3, 6, 8, 10]:
                prev_white = (start_note + i) - 1
                if prev_white in white_key_positions:
                    x = white_key_positions[prev_white] + (key_width * 0.7)
                    color = KEY_ACTIVE if (start_note + i) == active_midi else KEY_BLACK
                    pygame.draw.rect(self.screen, color, (x, start_y, key_width*0.6, key_height*0.6))
                    pygame.draw.rect(self.screen, GRAY, (x, start_y, key_width*0.6, key_height*0.6), 1)

    def draw_fretboard(self):
        self.screen.fill(WHITE)

        # 目前的 scale preset
        preset = self.scale_presets[self.current_preset]
        root_name = self.key_names[preset["root_index"]]
        scale_type = self.scale_type_names[preset["scale_index"]]
        scale_notes = self.get_scale_notes(root_name, scale_type)

        # 狀態列
        font = pygame.font.SysFont(None, 24)
        status = "ON" if self.is_sound_enabled else "OFF"
        out_mode = "MIDI" if (self.use_midi_out and self.midi_out) else "WAV"
        mode_label = "LIVE" if self.view_mode == "live" else "ANALYZE"
        header = f"MODE: {mode_label} | SCALE {self.current_preset+1}/3: {root_name} {scale_type} | SOUND: {status} | OUT: {out_mode}"
        self.screen.blit(font.render(header, True, BLACK), (20, 10))

        # 第二行文字暫時只保留錄音狀態（對應下方 REC 按鈕）
        rec_status = "ON" if self.is_recording else "OFF"
        audio_status = "ON" if self.is_audio_recording else "OFF"
        rec_color = (200, 0, 0) if self.is_recording else (120, 120, 120)
        helper = f"MIDI REC: {rec_status} (R) | AUDIO REC: {audio_status} (A)"
        self.screen.blit(font.render(helper, True, (0, 100, 0)), (20, 35))
        pygame.draw.circle(self.screen, rec_color, (WIDTH - 40, 25), 6)

        # 指板本體
        pygame.draw.rect(self.screen, (60, 40, 30), (50, FRETBOARD_TOP, WIDTH-100, FRETBOARD_HEIGHT))
        fret_w = (WIDTH - 100) / FRETS
        box_x = 50 + self.target_fret_pos * fret_w - (fret_w/2 if self.target_fret_pos>0 else 0)
        s = pygame.Surface((self.fret_window_size * fret_w + (fret_w/2 if self.target_fret_pos==0 else 0), FRETBOARD_HEIGHT))
        s.set_alpha(50); s.fill((0, 255, 0)); self.screen.blit(s, (box_x, FRETBOARD_TOP))
        for i in range(FRETS + 1):
            x = 50 + i * fret_w
            pygame.draw.line(self.screen, GOLD if i==0 else GRAY, (x, FRETBOARD_TOP), (x, FRETBOARD_TOP + FRETBOARD_HEIGHT), 5 if i==0 else 2)
            if i > 0 and i in [3, 5, 7, 9, 12, 15, 17, 19, 21]:
                pygame.draw.circle(self.screen, (200, 200, 200), (int(x - fret_w/2), FRETBOARD_TOP + 220), 5)
                self.screen.blit(pygame.font.SysFont(None, 20).render(str(i),True,BLACK), (x-5, FRETBOARD_TOP + 230))
        string_h = FRETBOARD_HEIGHT / (STRINGS - 1)
        for i in range(STRINGS):
            y = FRETBOARD_TOP + i * string_h
            pygame.draw.line(self.screen, (200, 200, 200), (50, y), (WIDTH-50, y), 1 + (i//2))
        for s_idx, open_freq in enumerate(STRING_FREQS):
            for fret in range(FRETS + 1):
                if self.get_note_name_only(open_freq * (2 ** (fret / 12.0))) in scale_notes:
                    x = 50 + fret * fret_w - (fret_w/2 if fret > 0 else 0)
                    pygame.draw.circle(self.screen, BLUE_GHOST, (int(x if fret>0 else 30), int(FRETBOARD_TOP + s_idx * string_h)), 6)
        if self.current_note:
            pygame.draw.rect(self.screen, WHITE, (WIDTH//2-60, 5, 120, 50))
            self.screen.blit(pygame.font.SysFont(None, 48).render(f"{self.current_note}", True, RED), (WIDTH // 2 - 50, 10))
            best_pos, all_positions = self.get_best_fret_position(self.current_freq)
            for s_idx, fret in all_positions:
                if best_pos and (s_idx, fret) == best_pos: continue
                x = 50 + fret * fret_w - (fret_w/2 if fret > 0 else 0)
                pygame.draw.circle(self.screen, GRAY, (int(x if fret>0 else 30), int(FRETBOARD_TOP + s_idx * string_h)), 10, 2)
            if best_pos:
                s_idx, fret = best_pos
                x = 50 + fret * fret_w - (fret_w/2 if fret > 0 else 0)
                y = FRETBOARD_TOP + s_idx * string_h
                pygame.draw.circle(self.screen, RED, (int(x if fret>0 else 30), int(y)), 12)
                pygame.draw.circle(self.screen, WHITE, (int(x if fret>0 else 30), int(y)), 5)

        # 先畫 fretboard / note，最後再畫 SCALE / KEY / MODE / SOUND / OUT 控制，確保蓋在 fretboard 上
        self.draw_scale_controls(root_name, scale_type)

        # 最後再畫音訊裝置下拉選單與鋼琴，確保在最上層
        self.draw_device_dropdown()
        self.draw_piano()

    def run(self):
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    # SCALE preset 選擇
                    if event.key in (pygame.K_1, pygame.K_KP1):
                        self.current_preset = 0
                    elif event.key in (pygame.K_2, pygame.K_KP2):
                        self.current_preset = 1
                    elif event.key in (pygame.K_3, pygame.K_KP3):
                        self.current_preset = 2
                    # 切換 view 模式：F1/F2
                    elif event.key == pygame.K_F1:
                        self.view_mode = "live"
                    elif event.key == pygame.K_F2:
                        self.view_mode = "analyze"
                    # SCALE preset 的 KEY / TYPE
                    elif event.key == pygame.K_RIGHT:
                        preset = self.scale_presets[self.current_preset]
                        preset["root_index"] = (preset["root_index"] + 1) % len(self.key_names)
                    elif event.key == pygame.K_LEFT:
                        preset = self.scale_presets[self.current_preset]
                        preset["root_index"] = (preset["root_index"] - 1) % len(self.key_names)
                    elif event.key == pygame.K_RIGHTBRACKET:  # ']'
                        preset = self.scale_presets[self.current_preset]
                        preset["scale_index"] = (preset["scale_index"] + 1) % len(self.scale_type_names)
                    elif event.key == pygame.K_LEFTBRACKET:   # '['
                        preset = self.scale_presets[self.current_preset]
                        preset["scale_index"] = (preset["scale_index"] - 1) % len(self.scale_type_names)
                    # 其他控制
                    elif event.key == pygame.K_UP: self.target_fret_pos = min(FRETS - 4, self.target_fret_pos + 1)
                    elif event.key == pygame.K_DOWN: self.target_fret_pos = max(0, self.target_fret_pos - 1)
                    elif event.key == pygame.K_s: self.is_sound_enabled = not self.is_sound_enabled
                    elif event.key == pygame.K_o: self.use_midi_out = not self.use_midi_out
                    elif event.key == pygame.K_r:
                        # 切換 MIDI 錄製狀態
                        if not self.is_recording:
                            self.is_recording = True
                            self.record_start_time = time.time()
                            self.recorded_events = []
                            print("MIDI recording started...")
                        else:
                            self.is_recording = False
                            print("MIDI recording stopped. Saving file...")
                            self.save_midi_recording()
                    elif event.key == pygame.K_a:
                        # 切換音訊錄製（例如 BlackHole 輸入）
                        if not self.is_audio_recording:
                            self.start_audio_recording()
                        else:
                            print("Stopping audio recording...")
                            self.stop_audio_recording()
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    mx, my = event.pos

                    # 1) Audio device 下拉
                    if self.dropdown_rect and self.dropdown_rect.collidepoint(mx, my):
                        self.dropdown_open = not self.dropdown_open
                    elif self.dropdown_open:
                        clicked = False
                        for idx, rect in enumerate(self.dropdown_item_rects):
                            if rect.collidepoint(mx, my):
                                self.selected_device_idx = idx
                                if self.audio_devices:
                                    self.selected_device_id = self.audio_devices[idx][0]
                                clicked = True
                                break
                        if not clicked:
                            self.dropdown_open = False

                    # 2) MODE 下拉
                    if self.mode_dropdown_rect and self.mode_dropdown_rect.collidepoint(mx, my):
                        self.mode_dropdown_open = not self.mode_dropdown_open
                    elif self.mode_dropdown_open:
                        clicked = False
                        for rect, value in self.mode_dropdown_item_rects:
                            if rect.collidepoint(mx, my):
                                self.view_mode = value
                                clicked = True
                                break
                        if not clicked:
                            self.mode_dropdown_open = False

                    # 3) KEY 下拉
                    if self.key_dropdown_rect and self.key_dropdown_rect.collidepoint(mx, my):
                        self.key_dropdown_open = not self.key_dropdown_open
                    elif self.key_dropdown_open:
                        clicked = False
                        for rect, idx in self.key_dropdown_item_rects:
                            if rect.collidepoint(mx, my):
                                preset = self.scale_presets[self.current_preset]
                                preset["root_index"] = idx
                                clicked = True
                                break
                        if not clicked:
                            self.key_dropdown_open = False

                    # 4) SCALE TYPE 下拉
                    if self.scale_dropdown_rect and self.scale_dropdown_rect.collidepoint(mx, my):
                        self.scale_dropdown_open = not self.scale_dropdown_open
                    elif self.scale_dropdown_open:
                        clicked = False
                        for rect, idx in self.scale_dropdown_item_rects:
                            if rect.collidepoint(mx, my):
                                preset = self.scale_presets[self.current_preset]
                                preset["scale_index"] = idx
                                clicked = True
                                break
                        if not clicked:
                            self.scale_dropdown_open = False

                    # 5) POS 下拉
                    if self.pos_dropdown_rect and self.pos_dropdown_rect.collidepoint(mx, my):
                        self.pos_dropdown_open = not self.pos_dropdown_open
                    elif self.pos_dropdown_open:
                        clicked = False
                        for rect, start in self.pos_dropdown_item_rects:
                            if rect.collidepoint(mx, my):
                                self.target_fret_pos = start
                                clicked = True
                                break
                        if not clicked:
                            self.pos_dropdown_open = False

                    # 6) SCALE PRESET 按鈕
                    for rect, idx in self.preset_button_rects:
                        if rect.collidepoint(mx, my):
                            self.current_preset = idx
                            break

                    # 7) SOUND / OUT 按鈕
                    if self.sound_button_rect and self.sound_button_rect.collidepoint(mx, my):
                        self.is_sound_enabled = not self.is_sound_enabled
                    if self.out_button_rect and self.out_button_rect.collidepoint(mx, my):
                        self.use_midi_out = not self.use_midi_out

                    # 8) MIDI / AUDIO REC 按鈕
                    if self.midi_button_rect and self.midi_button_rect.collidepoint(mx, my):
                        if not self.is_recording:
                            self.is_recording = True
                            self.record_start_time = time.time()
                            self.recorded_events = []
                            print("MIDI recording started...")
                        else:
                            self.is_recording = False
                            print("MIDI recording stopped. Saving file...")
                            self.save_midi_recording()
                    if self.audio_button_rect and self.audio_button_rect.collidepoint(mx, my):
                        if not self.is_audio_recording:
                            self.start_audio_recording()
                        else:
                            print("Stopping audio recording...")
                            self.stop_audio_recording()
            try:
                last_item = None
                while not self.note_queue.empty(): last_item = self.note_queue.get_nowait()
                if last_item: self.current_note, self.current_freq = last_item
            except queue.Empty: pass
            self.draw_fretboard()
            pygame.display.flip()
            self.clock.tick(FPS)
        pygame.quit()

def midi_note_to_freq(note_number): return 440.0 * (2 ** ((note_number - 69) / 12.0))

def midi_thread_proc(viz):
    try:
        inputs = mido.get_input_names()
        target = next((n for n in inputs if "Akai" in n or "MPK" in n), inputs[0] if inputs else None)
        if target:
            print(f"MIDI Connected: {target}")
            with mido.open_input(target) as inport:
                for msg in inport:
                    if msg.type == 'note_on' and msg.velocity > 0:
                        freq = midi_note_to_freq(msg.note)
                        if MIN_FREQ <= freq <= MAX_FREQ:
                            viz.note_queue.put((viz.freq_to_note_name(freq), freq))
                            if viz.is_sound_enabled:
                                if viz.use_midi_out and viz.midi_out: viz.midi_out.note_on(msg.note, 100)
                                else: viz.synth.play(msg.note)
                        viz.record_midi_event(msg)
                    elif msg.type in ('note_off',) or (msg.type == 'note_on' and msg.velocity == 0):
                        # 記錄關閉音符事件，以便在 MIDI 檔中有正確的 note 長度
                        viz.record_midi_event(msg)
    except Exception as e: print(f"MIDI Error: {e}")

def hps_pitch_detection(audio_data, rate):
    N_FFT = 8192 
    if np.max(np.abs(audio_data)) > 0: audio_data /= np.max(np.abs(audio_data))
    padded = np.pad(audio_data, (0, max(0, N_FFT - len(audio_data))))[:N_FFT]
    fft_data = np.abs(np.fft.rfft(padded * np.hanning(len(padded))))
    fft_data[0] = 0 
    hps = fft_data.copy()
    for ds in [2, 3]:
        ds_s = fft_data[::ds]
        hps = hps[:len(ds_s)] * ds_s
    freq_step = rate / N_FFT
    m_idx, mx_idx = int(MIN_FREQ / freq_step), int(MAX_FREQ / freq_step)
    if m_idx >= mx_idx or mx_idx >= len(hps): return 0
    v_hps = hps[m_idx:mx_idx]
    if len(v_hps) == 0: return 0
    pk = m_idx + np.argmax(v_hps)
    if hps[pk] < 0.1: return 0
    off = 0.0
    if 0 < pk < len(hps) - 1:
        y0, y1, y2 = hps[pk-1], hps[pk], hps[pk+1]
        den = y0 - 2 * y1 + y2
        if den != 0: off = (y0 - y2) / (2 * den)
    return (pk + off) * freq_step

def audio_thread_proc(viz):
    pa = pyaudio.PyAudio()
    last_f, sm = [], 3
    current_device_id = None
    stream = None
    last_midi_note = None  # 追蹤上一次偵測到的音符，方便產生 note_on/note_off

    print("\nAudio thread started. Use the top-right menu to select input device.\n")

    try:
        while True:
            try:
                desired_id = viz.selected_device_id
                if viz.audio_devices and desired_id is None:
                    desired_id = viz.audio_devices[0][0]

                # 如果使用者在下拉選單中更換了裝置，就重新開啟 stream
                if desired_id != current_device_id:
                    if stream is not None:
                        stream.stop_stream()
                        stream.close()
                        stream = None

                    current_device_id = desired_id
                    if current_device_id is not None:
                        try:
                            dev_name = pa.get_device_info_by_index(current_device_id).get("name")
                            print(f"-> 正在監聽音訊裝置: {dev_name} (ID: {current_device_id})")
                            stream = pa.open(
                                format=FORMAT,
                                channels=CHANNELS,
                                rate=RATE,
                                input=True,
                                input_device_index=current_device_id,
                                frames_per_buffer=CHUNK,
                            )
                        except Exception as e:
                            print(f"開啟音訊裝置失敗: {e}")
                            stream = pa.open(
                                format=FORMAT,
                                channels=CHANNELS,
                                rate=RATE,
                                input=True,
                                frames_per_buffer=CHUNK,
                            )

                if stream is None:
                    time.sleep(0.1)
                    continue

                data = stream.read(CHUNK, exception_on_overflow=False)

                # 若正在錄音，直接將 float32 原始資料寫入 WAV（4 bytes / sample）
                # 雖然是 PCM header，但大多數播放器仍可正常解碼並聽到音樂
                if viz.is_audio_recording and getattr(viz, "audio_record_file", None) is not None:
                    try:
                        viz.audio_record_file.writeframes(data)
                    except Exception as e:
                        print(f"Audio record error: {e}")
                        viz.stop_audio_recording()

                raw = np.frombuffer(data, dtype=np.float32)
                mono = np.mean(raw.reshape(-1, 2), axis=1) if len(raw) % 2 == 0 else raw
                if np.max(np.abs(mono)) > SILENCE_THRESHOLD:
                    f = hps_pitch_detection(mono, RATE)
                    if f > MIN_FREQ:
                        last_f.append(f)
                        if len(last_f) > sm:
                            last_f.pop(0)
                        avg = np.median(last_f)
                        viz.note_queue.put((viz.freq_to_note_name(avg), avg))

                        # 若有開啟偵測記錄，將音高轉成 MIDI note，並產生 note_on/note_off
                        if getattr(viz, "is_detect_logging", False):
                            now = time.time()
                            midi_note = viz.freq_to_midi_number(avg)
                            if midi_note != last_midi_note:
                                if last_midi_note is not None:
                                    off_msg = mido.Message('note_off', note=last_midi_note, velocity=0, time=0)
                                    viz.record_detected_event(off_msg, timestamp=now)
                                if midi_note > 0:
                                    on_msg = mido.Message('note_on', note=midi_note, velocity=100, time=0)
                                    viz.record_detected_event(on_msg, timestamp=now)
                                last_midi_note = midi_note
                else:
                    # 靜音時若之前有音符在持續，補上一個 note_off
                    if last_midi_note is not None and getattr(viz, "is_detect_logging", False):
                        now = time.time()
                        off_msg = mido.Message('note_off', note=last_midi_note, velocity=0, time=0)
                        viz.record_detected_event(off_msg, timestamp=now)
                        last_midi_note = None
                    last_f = []
            except Exception as e:
                print(f"Audio Error: {e}")
                break
    finally:
        if stream is not None:
            stream.stop_stream()
            stream.close()
        pa.terminate()

if __name__ == "__main__":
    viz = GuitarVisualizer()
    threading.Thread(target=audio_thread_proc, args=(viz,), daemon=True).start()
    threading.Thread(target=midi_thread_proc, args=(viz,), daemon=True).start()
    viz.run()