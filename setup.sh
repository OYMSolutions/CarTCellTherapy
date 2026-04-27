#!/bin/bash
# CAR T-Cell Therapy Video Pipeline — Environment Setup
set -e

echo "🔧 Setting up CAR T-Cell Therapy Video Pipeline..."

# Check for FFmpeg
if ! which ffmpeg &>/dev/null; then
    echo "📦 Installing FFmpeg via Homebrew..."
    brew install ffmpeg
else
    echo "✅ FFmpeg already installed: $(ffmpeg -version 2>&1 | head -1)"
fi

# Create Python virtual environment
if [ ! -d ".venv" ]; then
    echo "🐍 Creating Python virtual environment..."
    python3 -m venv .venv
fi

# Install Python dependencies
echo "📦 Installing Python dependencies..."
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

# Create .env from template if not exists
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo ""
    echo "⚠️  ACTION REQUIRED: Edit .env and add your GEMINI_API_KEY"
    echo "   Get your key at: https://aistudio.google.com"
else
    echo "✅ .env already exists"
fi

# Check content brief
if grep -q "INSTRUCTIONS: Export" inputs/content_brief.md 2>/dev/null; then
    echo ""
    echo "⚠️  ACTION REQUIRED: Fill in inputs/content_brief.md"
    echo "   Export from: https://docs.google.com/document/d/1mXyBfBUou_oYLp00B5ptHQjBuTqN8Fp8lQseFNhbrW4/edit"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Edit .env with your GEMINI_API_KEY"
echo "  2. Fill in inputs/content_brief.md from the Google Doc"
echo "  3. source .venv/bin/activate"
echo "  4. python pipeline.py --reference inputs/reference_video.mp4 --brief inputs/content_brief.md"
