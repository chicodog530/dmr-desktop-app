# DMR Transceiver - Standalone Desktop Application 📻

A standalone, cross-platform Desktop Application for Windows, macOS, and Linux that transmits and receives DMR digital voice directly over BrandMeister (and TGIF) networks **without requiring any Raspberry Pi, MMDVM host, or physical hotspot hardware**.

GitHub Repository: [https://github.com/chicodog530/dmr-desktop-app](https://github.com/chicodog530/dmr-desktop-app)

---

## Key Features

- **No Hardware Required**: Bypasses MMDVM hotspots entirely. Connects your PC soundcard directly to BrandMeister over UDP.
- **Virtual Hotspot ID**: Automatically formats a valid 9-digit Repeater/Hotspot ID from your 7-digit DMR ID (`<DMR_ID>01` $\rightarrow$ e.g., `311456001`). No fake hotspot registration needed!
- **One-Click Presets**: Favorite talkgroup buttons (`[TG 91 Worldwide]`, `[TG 3100 USA]`, `[TG 9990 Parrot]`). Click any preset to instantly tune the transceiver ready to listen and speak.
- **BrandMeister Directory Search**: Live search modal filtering talkgroups by name or ID (e.g. search "Texas", "Missouri", "Worldwide").
- **Custom Audio Hardware Selection**: Select specific Microphone Input and Speaker Output devices directly in the Settings menu.
- **Push-To-Talk (PTT)**: Spacebar hotkey or visual PTT button support with real-time status indicators.
- **Modern Dark UI**: Built with PyQt6 and clean dark-mode styling.

---

## 1-Click Windows Installation

1. **Download / Clone this repository**:
   ```cmd
   git clone https://github.com/chicodog530/dmr-desktop-app.git
   cd dmr-desktop-app
   ```

2. **Run `install.bat`**:
   Double-click **`install.bat`** inside the folder. The setup script will automatically:
   - Check for Python 3.9+
   - Create a clean Python Virtual Environment (`.venv`)
   - Install all required Python dependencies (`PyQt6`, `sounddevice`, `numpy`, `bitarray`, `requests`)
   - Create the windowed launcher script (`run.bat`)
   - Prompt to automatically create a **DMR Transceiver** shortcut on your Windows Desktop!

3. **Launch the App**:
   - Double-click the **DMR Transceiver** icon on your Desktop, or run `run.bat`.

---

## Manual Setup (macOS / Linux / Command Line)

1. Create a Python Virtual Environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Run the application:
   ```bash
   python3 app.py
   ```

---

## First-Time Configuration

1. Click **⚙ Settings** in the top right header.
2. Enter your Amateur Radio **Callsign** (e.g., `KE0CGB`) and **7-digit DMR ID** (e.g., `3114560`).
3. Select your **Microphone Input** and **Speaker Output** devices.
4. Select your preferred **BrandMeister Master Server** (e.g., `3102.master.brandmeister.network`).
5. Enter your **Hotspot Security Password** (configured in your BrandMeister Self-Service portal).
6. Click **Save Settings** and enjoy radioless DMR!

---

## Architecture & Credits

- **GUI**: PyQt6
- **Audio I/O**: `sounddevice` (PortAudio)
- **Codec**: Software AMBE+2 Vocoder plugin
- **Protocol**: Homebrew MMDVM Network Protocol (UDP 62031)
