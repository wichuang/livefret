import pyaudio

def list_audio_devices():
    p = pyaudio.PyAudio()
    print("\n--- 可用的音訊輸入裝置 ---")
    info = p.get_host_api_info_by_index(0)
    numdevices = info.get('deviceCount')

    found_input = False
    for i in range(0, numdevices):
        device_info = p.get_device_info_by_host_api_device_index(0, i)
        if device_info.get('maxInputChannels') > 0:
            print(f"ID {i}: {device_info.get('name')} (輸入聲道: {device_info.get('maxInputChannels')})")
            found_input = True
    
    if not found_input:
        print("未偵測到任何輸入裝置，請檢查 Audio Interface 是否連接。")
    
    print("------------------------\n")
    p.terminate()

if __name__ == "__main__":
    list_audio_devices()

