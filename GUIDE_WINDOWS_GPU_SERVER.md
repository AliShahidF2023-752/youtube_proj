# Windows GPU Server — Implementation Guide

> **Hardware**: Windows 10/11 PC with NVIDIA GPU (8+ GB VRAM, RTX 3060+)
> **Role**: Runs GPU-intensive tasks — TTS synthesis and avatar video generation

---

## 1. System Prerequisites

### 1.1 NVIDIA GPU Drivers

1. Download latest drivers from https://www.nvidia.com/drivers
2. Install and restart
3. Verify: Open PowerShell and run `nvidia-smi`

### 1.2 CUDA Toolkit

1. Download CUDA 11.8 or 12.1 from https://developer.nvidia.com/cuda-toolkit
2. Install with default options
3. Verify: `nvcc --version`

### 1.3 Python 3.10+

1. Download from https://www.python.org/downloads/
2. **Check "Add Python to PATH"** during installation
3. Verify: `python --version`

### 1.4 FFmpeg

```powershell
# Option A: Install via winget
winget install FFmpeg

# Option B: Manual install
# Download from https://www.gyan.dev/ffmpeg/builds/
# Extract to C:\ffmpeg and add C:\ffmpeg\bin to PATH

# Verify
ffmpeg -version
```

### 1.5 Git

```powershell
winget install Git.Git
```

---

## 2. Project Setup

```powershell
# Open PowerShell as Administrator
cd C:\
git clone <your-repo-url> newproject
cd newproject

# Create virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# Install PyTorch with CUDA support FIRST
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

# Install remaining dependencies
pip install -r gpu_server/requirements.txt
```

### Required Python Packages (gpu_server/requirements.txt)

| Package | Purpose |
|---------|---------|
| `torch` (CUDA) | GPU compute framework |
| `fastapi` | GPU server REST API |
| `uvicorn` | ASGI server |
| `TTS` | Coqui Text-to-Speech |
| `bark` | Suno Bark TTS |
| `gfpgan` | Face enhancement |
| `opencv-python` | Image/video processing |
| `scipy` | Audio file I/O |
| `numpy` | Numerical operations |
| `loguru` | Structured logging |
| `pydantic` | Request validation |

---

## 3. Model Downloads

### 3.1 Wav2Lip

```powershell
# Clone Wav2Lip
mkdir tools
cd tools
git clone https://github.com/Rudrabha/Wav2Lip.git
cd ..

# Download Wav2Lip model weights
mkdir models
# Download wav2lip_gan.pth from:
# https://iiitaphyd-my.sharepoint.com/:f:/g/personal/radrabha_m_research_iiit_ac_in/Eb3LEKLJZqdAgjk0V5T66K0BxXmZgAyLXA1CrDDAJXn0Ow
# Save to: models/wav2lip_gan.pth
```

### 3.2 GFPGAN

```powershell
# Install GFPGAN
pip install gfpgan

# Download model weights
# GFPGANv1.4.pth downloads automatically on first use
# OR manually download from:
# https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth
# Save to: models/GFPGANv1.4.pth
```

### 3.3 Coqui TTS (Auto-downloads)

```powershell
# Coqui TTS models download automatically on first use
# The XTTS v2 model will download (~2 GB) on first synthesis
python -c "from TTS.api import TTS; TTS('tts_models/multilingual/multi-dataset/xtts_v2')"
```

### 3.4 Bark (Auto-downloads)

```powershell
# Bark models download automatically on first use (~5 GB)
python -c "from bark import preload_models; preload_models()"
```

---

## 4. Configuration

### 4.1 Environment Variables

Create a `.env` file or set system environment variables:

```powershell
# PowerShell — set for current session
$env:GPU_SERVER_API_KEY = "your-secret-api-key"
$env:GPU_SERVER_PORT = "8001"
$env:GPU_OUTPUT_DIR = "outputs"

# OR permanently via System Settings → Environment Variables
```

> [!IMPORTANT]
> The `GPU_SERVER_API_KEY` must match the value in the Ubuntu orchestrator's `config.yaml`.

### 4.2 Create Output Directories

```powershell
mkdir outputs\tts
mkdir outputs\avatar
```

---

## 5. Running the GPU Server

```powershell
# Activate virtual environment
.\venv\Scripts\Activate.ps1

# Start the GPU server
python -m gpu_server.server
# OR
uvicorn gpu_server.server:app --host 0.0.0.0 --port 8001
```

The server starts on `http://0.0.0.0:8001`

### Verify it's working:

```powershell
# From the same machine
curl http://localhost:8001/health

# Expected response:
# {"status": "ok", "gpu_available": true, "gpu_name": "NVIDIA GeForce RTX 3060"}
```

### Test from the Ubuntu orchestrator:

```bash
curl http://YOUR_WINDOWS_IP:8001/health
```

---

## 6. Windows Firewall Configuration

The GPU server must be accessible from the Ubuntu orchestrator:

```powershell
# Open PowerShell as Administrator
# Allow inbound connections on port 8001
New-NetFirewallRule -DisplayName "GPU Server" -Direction Inbound -Protocol TCP -LocalPort 8001 -Action Allow
```

Or via Windows Firewall GUI:
1. Open **Windows Defender Firewall with Advanced Security**
2. Click **Inbound Rules** → **New Rule**
3. Select **Port** → TCP → Specific port: `8001`
4. Allow the connection
5. Name it "GPU Processing Server"

---

## 7. API Endpoints Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Server health + GPU info |
| `POST` | `/tts` | Submit TTS job |
| `POST` | `/avatar` | Submit avatar generation job |
| `GET` | `/status/{id}` | Get job status + progress |
| `GET` | `/download/{id}` | Download completed output |
| `GET` | `/jobs` | List all jobs |

### TTS Request Example

```bash
curl -X POST http://localhost:8001/tts \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-secret-api-key" \
  -d '{
    "text": "Hello, welcome to today tech news roundup.",
    "voice_id": "default_male",
    "engine": "coqui"
  }'

# Response: {"job_id": "abc-123", "status": "queued"}
```

### Avatar Request Example

```bash
curl -X POST http://localhost:8001/avatar \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your-secret-api-key" \
  -d '{
    "audio_path": "outputs/tts/tts_abc-123.wav",
    "avatar_image": "assets/avatars/host.png",
    "style": "news_anchor"
  }'
```

---

## 8. Running as a Windows Service

### Option A: NSSM (Recommended)

```powershell
# Download NSSM from https://nssm.cc/download
# Extract and run:
nssm install GPUServer "C:\newproject\venv\Scripts\python.exe" "-m" "gpu_server.server"
nssm set GPUServer AppDirectory "C:\newproject"
nssm set GPUServer AppEnvironmentExtra "GPU_SERVER_API_KEY=your-key" "GPU_SERVER_PORT=8001"
nssm start GPUServer
```

### Option B: Task Scheduler

1. Open **Task Scheduler**
2. Create Basic Task → "GPU Processing Server"
3. Trigger: "When the computer starts"
4. Action: Start a program
   - Program: `C:\newproject\venv\Scripts\python.exe`
   - Arguments: `-m gpu_server.server`
   - Start in: `C:\newproject`

---

## 9. Performance Tuning

### GPU Memory Management

| Component | VRAM Usage | Notes |
|-----------|-----------|-------|
| Coqui XTTS v2 | ~2 GB | Stays loaded in memory |
| Bark | ~4 GB | Loaded on demand |
| Wav2Lip | ~2 GB | Per-job loading |
| GFPGAN | ~1 GB | Per-job loading |

> [!WARNING]
> With all models loaded, you need 8+ GB VRAM.
> If VRAM is limited, disable Bark or GFPGAN in the server config.

### Batch Processing

The server processes one job at a time per type (TTS/Avatar).
For higher throughput, consider running multiple server instances
on different ports if you have multiple GPUs.

---

## 10. Troubleshooting

| Issue | Solution |
|-------|----------|
| CUDA not found | Install CUDA toolkit and restart. Verify: `python -c "import torch; print(torch.cuda.is_available())"` |
| Out of GPU memory | Close other GPU apps, reduce model count, or use smaller models |
| Wav2Lip model not found | Download `wav2lip_gan.pth` to `models/` directory |
| FFmpeg not found | Install FFmpeg and add to PATH. Restart PowerShell |
| Port 8001 in use | Change port via `GPU_SERVER_PORT` env variable |
| Connection refused from Ubuntu | Check Windows Firewall rules (Step 6) |
| Slow TTS on CPU | Ensure CUDA is installed: `python -c "import torch; print(torch.cuda.is_available())"` |
| Avatar video artifacts | Enable GFPGAN face enhancement (on by default) |

---

## 11. Directory Structure (After Setup)

```
C:\newproject\
├── gpu_server/
│   ├── server.py           ← FastAPI application (main entry point)
│   ├── job_manager.py      ← Job queue management
│   ├── tts_engine.py       ← Text-to-Speech (Coqui + Bark)
│   └── avatar_engine.py    ← Lip-sync generation (Wav2Lip + GFPGAN)
├── models/
│   ├── wav2lip_gan.pth     ← Wav2Lip model weights
│   └── GFPGANv1.4.pth     ← GFPGAN model weights
├── tools/
│   └── Wav2Lip/            ← Wav2Lip repository
├── outputs/
│   ├── tts/                ← Generated audio files
│   └── avatar/             ← Generated avatar videos
├── venv/                   ← Python virtual environment
└── gpu_server/requirements.txt    ← GPU server dependencies
```
