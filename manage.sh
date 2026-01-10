#!/bin/bash
#
# RAGFlow Unified Management Script
# Provides a central interface for dev environment tasks
#

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Get the project root directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"
DOCKER_DIR="$PROJECT_ROOT/docker"

# Auto-detect Apple Silicon
if [[ "$(uname)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
    IS_ARM_MAC=true
else
    IS_ARM_MAC=false
fi

print_banner() {
    echo -e "${BLUE}"
    echo "╔════════════════════════════════════════════════════════════╗"
    echo "║             RAGFlow Development Manager                    ║"
    echo "╚════════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
}

# -----------------------------
# [1] Initial Setup Logic
# -----------------------------
initial_setup() {
    echo -e "${BLUE}--- Initial Setup ---${NC}"
    
    # Prerequisites
    echo -e "${BLUE}[1/5] Checking prerequisites...${NC}"
    local missing=()
    command -v docker &> /dev/null || missing+=("docker")
    docker compose version &> /dev/null || missing+=("docker-compose")
    command -v python3 &> /dev/null || missing+=("python3")
    command -v node &> /dev/null || missing+=("nodejs")
    command -v npm &> /dev/null || missing+=("npm")
    
    if [[ ${#missing[@]} -gt 0 ]]; then
        echo -e "${RED}Error: Missing required dependencies: ${missing[*]}${NC}"
        return 1
    fi
    echo -e "  ${GREEN}✓${NC} Prerequisites met"

    # Install uv
    if ! command -v uv &> /dev/null; then
        echo -e "${BLUE}[2/5] Installing uv...${NC}"
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
    fi
    echo -e "  ${GREEN}✓${NC} uv ready"

    # Python deps
    echo -e "${BLUE}[3/5] Installing Python dependencies...${NC}"
    cd "$PROJECT_ROOT"
    uv sync --python 3.12 --all-extras
    uv run download_deps.py
    echo -e "  ${GREEN}✓${NC} Python deps installed"

    # Frontend deps
    echo -e "${BLUE}[4/5] Installing frontend dependencies...${NC}"
    cd "$PROJECT_ROOT/web"
    npm install
    echo -e "  ${GREEN}✓${NC} Frontend deps installed"

    # Hosts reminder
    echo -e "${BLUE}[5/5] Setup complete!${NC}"
    echo -e "  ${YELLOW}Note:${NC} Please ensure your /etc/hosts has:"
    echo -e "  ${CYAN}127.0.0.1  es01 infinity mysql minio redis sandbox-executor-manager${NC}"
    echo ""
}

# -----------------------------
# [2] Run Dev Environment
# -----------------------------
run_dev() {
    local PROFILE="${RAGFLOW_PROFILE:-infinity}"
    local BACKEND_PID=""
    local FRONTEND_PID=""

    cleanup_dev() {
        echo -e "\n${YELLOW}Shutting down dev services...${NC}"
        [[ -n "$BACKEND_PID" ]] && kill "$BACKEND_PID" 2>/dev/null || true
        [[ -n "$FRONTEND_PID" ]] && kill "$FRONTEND_PID" 2>/dev/null || true
        pkill -f "ragflow_server.py" 2>/dev/null || true
        pkill -f "task_executor.py" 2>/dev/null || true
        echo -e "${GREEN}Dev services stopped.${NC}"
    }

    trap cleanup_dev SIGINT SIGTERM

    echo -e "${BLUE}--- Running Dev Environment (Profile: $PROFILE) ---${NC}"
    
    # 1. Docker Infra
    echo -e "${BLUE}[1/3] Starting Docker infrastructure...${NC}"
    cd "$DOCKER_DIR"
    docker compose -f docker-compose-base.yml --profile "$PROFILE" up -d
    
    # Wait for health (simplified)
    echo -ne "  Waiting for services to be ready..."
    sleep 10
    echo -e " ${GREEN}Done${NC}"

    # 2. Backend
    echo -e "${BLUE}[2/3] Starting backend server...${NC}"
    cd "$PROJECT_ROOT"
    source .venv/bin/activate
    export PYTHONPATH="$PROJECT_ROOT"
    if [[ -f "$DOCKER_DIR/.env" ]]; then set -a; source "$DOCKER_DIR/.env"; set +a; fi
    export NLTK_DATA="$PROJECT_ROOT/nltk_data"
    
    python3 api/ragflow_server.py &
    BACKEND_PID=$!
    python3 rag/svr/task_executor.py 0 &
    echo -e "  ${GREEN}✓${NC} Backend started (PID: $BACKEND_PID)"

    # 3. Frontend
    echo -e "${BLUE}[3/3] Starting frontend...${NC}"
    cd "$PROJECT_ROOT/web"
    npm run dev &
    FRONTEND_PID=$!
    echo -e "  ${GREEN}✓${NC} Frontend started (PID: $FRONTEND_PID)"

    echo -e "\n${GREEN}RAGFlow is ready!${NC}"
    echo -e "  UI: http://localhost:9380"
    echo -e "  MinIO: http://localhost:9001"
    echo -e "\n${YELLOW}Press Ctrl+C to stop services and return to menu...${NC}"
    
    wait
    trap - SIGINT SIGTERM
}

# -----------------------------
# [3] Stop Dev Environment
# -----------------------------
stop_dev() {
    echo -e "${BLUE}--- Stopping Dev Environment ---${NC}"
    
    # 1. Processes
    echo -e "  Stopping local processes..."
    pkill -f "ragflow_server.py" 2>/dev/null || true
    pkill -f "task_executor.py" 2>/dev/null || true
    pkill -f "node.*vite" 2>/dev/null || true
    pkill -f "npm.*dev" 2>/dev/null || true
    
    # 2. Docker
    echo -e "  Stopping Docker infrastructure..."
    cd "$DOCKER_DIR"
    docker compose -f docker-compose-base.yml down
    
    echo -e "${GREEN}✓ All dev services stopped.${NC}"
}

# -----------------------------
# [4] Run/Setup Local ML Models
# -----------------------------
run_models() {
    echo -e "${BLUE}--- Running Local ML Models ---${NC}"
    
    # 1. Ollama
    if ! command -v ollama &> /dev/null; then
        echo -e "  Ollama not found. Please install it from ollama.com"
        return 1
    fi
    if ! pgrep -x "ollama" > /dev/null; then
        echo -e "  Starting Ollama..."
        ollama serve &> /dev/null &
        sleep 3
    fi
    echo -e "  Pulling models (this may take time)..."
    ollama pull qwen2.5:7b
    ollama pull dengcao/Qwen3-Embedding-0.6B:Q8_0

    # 2. Xinference & Chatterbox
    echo -e "${BLUE}[2/3] Starting ML Containers...${NC}"
    
    # Xinference
    if ! docker ps -a --format '{{.Names}}' | grep -q "ragflow-xinference"; then
        docker run -d --name ragflow-xinference -p 9997:9997 xprobe/xinference:latest xinference-local --host 0.0.0.0 --port 9997
    else
        docker start ragflow-xinference &>/dev/null || true
    fi
    
    # Chatterbox
    local CHATTERBOX_DIR="$PROJECT_ROOT/intergrations/chatterbox-tts-api"
    if [[ -d "$CHATTERBOX_DIR" ]]; then
        cd "$CHATTERBOX_DIR/docker"
        docker compose -f docker-compose.cpu.yml up -d
    fi

    echo -e "${GREEN}✓ ML Models are starting up.${NC}"
    echo -e "  Xinference:  http://localhost:9997"
    echo -e "  Chatterbox:  http://localhost:4123"
}

# -----------------------------
# [5] Stop ML Models
# -----------------------------
stop_models() {
    echo -e "${YELLOW}--- Stopping Local ML Models ---${NC}"
    
    # Stop Containers
    local containers=("ragflow-xinference" "ragflow-chatterbox" "chatterbox-tts-api-cpu")
    for container in "${containers[@]}"; do
        if docker ps -a --format '{{.Names}}' | grep -q "^${container}$"; then
            echo -e "  Stopping ${container}..."
            docker stop ${container} &> /dev/null || true
        fi
    done

    # Stop Ollama
    if pgrep -x "ollama" > /dev/null; then
        echo -e "  Stopping Ollama..."
        pkill ollama || true
    fi
    
    echo -e "${GREEN}✓ All local models stopped.${NC}\n"
}

# -----------------------------
# [6] Service Status
# -----------------------------
service_status() {
    echo -e "\n${BLUE}--- Service Status ---${NC}"
    
    # RAGFlow
    pgrep -f "ragflow_server.py" > /dev/null && echo -e "Backend:       ${GREEN}RUNNING${NC}" || echo -e "Backend:       ${RED}STOPPED${NC}"
    pgrep -f "node.*vite" > /dev/null || pgrep -f "npm.*dev" > /dev/null && echo -e "Frontend:      ${GREEN}RUNNING${NC}" || echo -e "Frontend:      ${RED}STOPPED${NC}"
    
    # Infra
    local icount=$(docker ps --format '{{.Names}}' | grep -E "mysql|minio|redis|infinity|es01" | wc -l | xargs)
    [[ "$icount" -gt 0 ]] && echo -e "Infra:         ${GREEN}RUNNING (${icount} containers)${NC}" || echo -e "Infra:         ${RED}STOPPED${NC}"

    # ML
    pgrep -x "ollama" > /dev/null && echo -e "Ollama:        ${GREEN}RUNNING${NC}" || echo -e "Ollama:        ${RED}STOPPED${NC}"
    docker ps --format '{{.Names}}' | grep -q "ragflow-xinference" && echo -e "Xinference:    ${GREEN}RUNNING${NC}" || echo -e "Xinference:    ${RED}STOPPED${NC}"
    docker ps --format '{{.Names}}' | grep -qE "ragflow-chatterbox|chatterbox-tts-api-cpu" && echo -e "Chatterbox:    ${GREEN}RUNNING${NC}" || echo -e "Chatterbox:    ${RED}STOPPED${NC}"
    echo ""
}

show_menu() {
    echo -e "${CYAN}Available Actions:${NC}"
    echo -e "  ${GREEN}1)${NC} Initial Setup          ${BLUE}(Install deps)${NC}"
    echo -e "  ${GREEN}2)${NC} Run Dev Environment    ${BLUE}(Start RAGFlow)${NC}"
    echo -e "  ${GREEN}3)${NC} Stop Dev Environment   ${BLUE}(Stop RAGFlow + Infra)${NC}"
    echo -e "  ${GREEN}4)${NC} Run Models Locally     ${BLUE}(Start LLM/ASR/TTS)${NC}"
    echo -e "  ${GREEN}5)${NC} Stop Models Locally    ${BLUE}(Stop ML services)${NC}"
    echo -e "  ${GREEN}6)${NC} Service Status         ${BLUE}(Check status)${NC}"
    echo -e "  ${GREEN}q)${NC} Quit"
    echo ""
    read -p "Select an option [1-6, q]: " choice
}

run_action() {
    case $1 in
        1) initial_setup ;;
        2) run_dev ;;
        3) stop_dev ;;
        4) run_models ;;
        5) stop_models ;;
        6) service_status ;;
        q) exit 0 ;;
        *) echo -e "${RED}Invalid option${NC}" ;;
    esac
}

# Main Loop
print_banner

if [[ -n "$1" ]]; then
    run_action "$1"
else
    while true; do
        show_menu
        run_action "$choice"
        echo -e "\n${YELLOW}Press Enter to return to menu...${NC}"
        read
    done
fi
