#!/bin/bash
set -e
echo "=== WhatsApp Lead Automation Setup ==="

# Check dependencies
command -v python3 >/dev/null 2>&1 || { echo "Need Python 3.10+"; exit 1; }
command -v node >/dev/null 2>&1 || { echo "Need Node.js 18+"; exit 1; }

# Create config
echo "Creating config from template..."
cp config.yaml.example config.yaml

# Create required files
touch contacted_numbers.txt
touch outreach.log
echo '{}' > reply_state.json

# Create leads CSV
cp config/leads.csv.example leads.csv

# Create temp directory
mkdir -p /tmp

echo ""
echo "✅ Setup complete! Next steps:"
echo "  1. Edit config.yaml with your business details"
echo "  2. Add your Gemini API key to config.yaml"
echo "  3. Add your Telegram bot token to config.yaml"
echo "  4. Fill leads.csv with your leads"
echo "  5. Run: node src/bridge.js (scan QR code)"
echo "  6. Start services: sudo cp config/systemd/*.service /etc/systemd/system/"
