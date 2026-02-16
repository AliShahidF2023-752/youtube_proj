# Setup & Deployment Guide

## System Requirements

### Ubuntu Orchestrator
- **OS**: Ubuntu 20.04+ (or any Linux distro)
- **Python**: 3.9+
- **RAM**: 8 GB+ (16 GB+ if running local LLM)
- **Optional**: GPU for local LLM inference (Ollama, vLLM, llama.cpp)
- **FFmpeg**: Required for video post-processing

### Windows GPU Server
- **OS**: Windows 10/11
- **GPU**: NVIDIA RTX 3090 or better (24 GB VRAM)
- **Python**: 3.9+
- **CUDA**: 11.8+ with cuDNN
- **RAM**: 32 GB+

---

## Ubuntu Orchestrator Setup

### 1. Install System Dependencies

```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv ffmpeg git
```

### 2. Create Virtual Environment

```bash
cd newproject
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configuration

```bash
cp config.example.yaml config.yaml
cp .env.example .env
```

Edit `config.yaml`:
- Set `gpu_server.base_url` to your Windows GPU server's IP
- Configure `channels` with your YouTube channel details
- Set `llm.api_url` to your local LLM endpoint

### 4. Set Up Local LLM

Option A — **Ollama** (easiest):
```bash
curl -fsSL https://ollama.ai/install.sh | sh
ollama pull mistral
# LLM API runs on http://localhost:11434
```

Option B — **llama.cpp server**:
```bash
# Build and run llama.cpp with your model
./server -m models/mistral-7b.gguf --port 8080
# Set llm.api_url to http://localhost:8080/v1/chat/completions
```

### 5. Set Up YouTube API

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project → Enable YouTube Data API v3
3. Create OAuth 2.0 credentials (Desktop application)
4. Download `client_secrets.json` to `data/youtube_credentials/`
5. First run will open a browser for OAuth authorization per channel

### 6. Start the Orchestrator

```bash
python run_orchestrator.py
```

The admin panel opens at **http://localhost:8000**.

---

## Windows GPU Server Setup

### 1. Install CUDA & Python

1. Install [CUDA Toolkit 11.8+](https://developer.nvidia.com/cuda-downloads)
2. Install [Python 3.9+](https://www.python.org/downloads/)
3. Install [FFmpeg](https://ffmpeg.org/download.html) and add to PATH

### 2. Set Up Environment

```powershell
cd gpu_server
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

### 3. Install Wav2Lip (for lip-sync)

```powershell
cd models
git clone https://github.com/Rudrabha/Wav2Lip.git
cd Wav2Lip
pip install -r requirements.txt
# Download pretrained model:
# wav2lip_gan.pth → models/Wav2Lip/checkpoints/
```

Download checkpoints from [Wav2Lip releases](https://github.com/Rudrabha/Wav2Lip#getting-the-weights).

### 4. Install GFPGAN (for face enhancement, optional)

```powershell
cd models
git clone https://github.com/TencentARC/GFPGAN.git
cd GFPGAN
pip install -r requirements.txt
pip install basicsr facexlib realesrgan
python setup.py develop
```

### 5. Set Up Avatar Assets

Place avatar reference images in `data/avatars/`:
- High-resolution front-facing photo
- Neutral expression, well-lit
- Minimum 512×512 px, recommended 1024×1024

### 6. Configure API Key

```powershell
set GPU_SERVER_API_KEY=your-secret-key
```

### 7. Start the GPU Server

```powershell
python server.py
```

Server runs on **http://0.0.0.0:8001**.

### 8. Network Configuration

Ensure the Ubuntu orchestrator can reach the Windows GPU server:
- Open port 8001 on Windows Firewall
- If on different networks, set up port forwarding or VPN

---

## Verification

### Test GPU Server
```bash
curl http://YOUR_GPU_IP:8001/health
# Expected: {"status": "healthy", "gpu_available": true, ...}
```

### Test Admin Panel
```bash
curl http://localhost:8000/api/dashboard
# Expected: JSON with stats
```

### Test Full Pipeline (Manual)
1. Open admin panel → Sources → Add an RSS feed
2. Go to Channels → Verify channel config exists
3. The scheduler will run automatically on the configured cron schedule
4. Monitor progress in the Videos and Logs sections

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError` | Ensure virtual environment is activated |
| GPU server unreachable | Check firewall, IP address, port 8001 |
| YouTube upload fails | Re-run OAuth flow, check `client_secrets.json` |
| CUDA out of memory | Reduce batch size, use FP16, or upgrade GPU |
| Wav2Lip poor quality | Use `wav2lip_gan.pth` checkpoint (not `wav2lip.pth`) |
| LLM empty response | Increase `max_tokens`, check LLM server is running |
