import os
import json
import queue
import sounddevice as sd
from vosk import Model, KaldiRecognizer

# Load offline model
model_path = "vosk_model"
if not os.path.exists(model_path):
    print("❌ Vosk model not found at", model_path)
else:
    print("✅ Vosk model loaded successfully.")

model = Model(model_path)
recognizer = KaldiRecognizer(model, 16000)
audio_queue = queue.Queue()

# Audio callback
def callback(indata, frames, time, status):
    audio_queue.put(bytes(indata))

# Listen and recognize
def recognize_offline():
    with sd.RawInputStream(samplerate=16000, blocksize=8000, dtype='int16',
                           channels=1, callback=callback):
        print("🎤 (offline) listening...")
        while True:
            data = audio_queue.get()
            if recognizer.AcceptWaveform(data):
                result = json.loads(recognizer.Result())
                text = result.get("text", "").strip()
                if text:
                    print("🧠 (offline) recognized:", text)
                    return text
