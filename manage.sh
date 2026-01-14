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
# [0] Initial Setup Logic
# -----------------------------
initial_setup() {
    echo -e "${BLUE}--- Initial Setup ---${NC}"
    
    # Prerequisites
    echo -e "${BLUE}[1/6] Checking prerequisites...${NC}"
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
        echo -e "${BLUE}[2/6] Installing uv...${NC}"
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
    fi
    echo -e "  ${GREEN}✓${NC} uv ready"

    # Python deps
    echo -e "${BLUE}[3/6] Installing Python dependencies...${NC}"
    cd "$PROJECT_ROOT"
    local PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
    uv sync --python "$PYTHON_VERSION" --all-extras
    uv run download_deps.py
    echo -e "  ${GREEN}✓${NC} Python deps installed"

    # Frontend deps
    echo -e "${BLUE}[4/6] Installing frontend dependencies...${NC}"
    cd "$PROJECT_ROOT/web"
    npm install
    echo -e "  ${GREEN}✓${NC} Frontend deps installed"

    # Docker Infrastructure
    echo -e "${BLUE}[5/6] Starting Docker infrastructure...${NC}"
    
    # Load .env file if it exists (may contain RAGFLOW_PROFILE)
    if [[ -f "$DOCKER_DIR/.env" ]]; then
        set -a
        source "$DOCKER_DIR/.env"
        set +a
    fi
    
    # ARM64/M4 MacBook: Elasticsearch uses x86_64 emulation (platform: linux/amd64)
    # This avoids SVE issues - no JVM options needed for emulated x86_64
    [[ "$IS_ARM_MAC" == true ]] && \
        echo -e "  ${CYAN}ARM64:${NC} Using x86_64 emulation for Elasticsearch (avoids SVE crashes)"
    
    # Determine profile: RAGFLOW_PROFILE > DOC_ENGINE > defaults
    local PROFILE="${RAGFLOW_PROFILE:-${DOC_ENGINE:-}}"
    if [[ -z "$PROFILE" ]]; then
        PROFILE="$([[ "$IS_ARM_MAC" == true ]] && echo "${DEFAULT_VECTOR_DB_PROFILE:-opensearch}" || echo "${DEFAULT_VECTOR_DB_PROFILE:-elasticsearch}")"
        echo -e "  ${CYAN}ARM64:${NC} Defaulting to ${PROFILE^}"
    else
        echo -e "  ${CYAN}Using profile:${NC} $PROFILE"
    fi
    
    # Warn if Infinity selected on ARM64
    [[ "$IS_ARM_MAC" == true && "$PROFILE" == "infinity" ]] && \
        echo -e "  ${YELLOW}Warning:${NC} Infinity not compatible with ARM64 (emulation crashes)"
    
    # Set DOC_ENGINE to match profile
    export DOC_ENGINE="$PROFILE"
    
    cd "$DOCKER_DIR"
    echo -e "  ${CYAN}Starting profile:${NC} $PROFILE"
    docker compose -f docker-compose-base.yml --profile "$PROFILE" up -d
    
    echo -ne "  Waiting for services to be ready..."
    local WAIT_TIME="${SERVICES_WAIT_TIME:-10}"
    sleep "$WAIT_TIME"
    echo -e " ${GREEN}Done${NC}"
    echo -e "  ${GREEN}✓${NC} Docker infrastructure started"

    # Hosts reminder
    local VECTOR_DB_HOST="$([[ "$PROFILE" == "infinity" ]] && echo "infinity" || echo "${PROFILE}01")"
    local HOSTS_ENTRIES="${HOSTS_ENTRIES:-mysql minio redis sandbox-executor-manager}"
    
    echo -e "${BLUE}[6/6] Setup complete!${NC}"
    echo -e "  ${CYAN}/etc/hosts:${NC} 127.0.0.1 ${VECTOR_DB_HOST} ${HOSTS_ENTRIES}"
    echo -e "  ${CYAN}Profile:${NC} ${PROFILE^} (DOC_ENGINE=${PROFILE})"
    echo ""
}

# -----------------------------
# [2] Start Backend (with auto-reload)
# -----------------------------
start_backend() {
    # Stop existing processes if running
    if pgrep -f "ragflow_server.py|task_executor.py" > /dev/null; then
        echo -e "${YELLOW}Stopping existing backend processes...${NC}"
        pkill -f "ragflow_server.py|task_executor.py" 2>/dev/null || true
        sleep 2
        pgrep -f "ragflow_server.py|task_executor.py" > /dev/null && \
            pkill -9 -f "ragflow_server.py|task_executor.py" 2>/dev/null || true
        echo -e "${GREEN}✓ Stopped${NC}"
    fi

    echo -e "${BLUE}--- Starting Backend Server (with auto-reload) ---${NC}"
    
    # Check Docker infrastructure
    local INFRA_SERVICES="${INFRA_SERVICES:-mysql|minio|redis|infinity|es01|opensearch01}"
    [[ $(docker ps --format '{{.Names}}' | grep -Ec "$INFRA_SERVICES" || echo 0) -eq 0 ]] && {
        echo -e "${YELLOW}Warning:${NC} Docker infrastructure not running"
        read -p "  Continue anyway? [y/N]: " confirm
        [[ ! "$confirm" =~ ^[Yy]$ ]] && return 1
    }

    cd "$PROJECT_ROOT"
    source .venv/bin/activate
    export PYTHONPATH="$PROJECT_ROOT"
    [[ -f "$DOCKER_DIR/.env" ]] && { set -a; source "$DOCKER_DIR/.env"; set +a; }
    
    # Auto-detect DOC_ENGINE on ARM64 if not set
    if [[ "$IS_ARM_MAC" == true && -z "${DOC_ENGINE:-}" ]]; then
        docker ps --format '{{.Names}}' | grep -q "${ES_CONTAINER:-es01}" && export DOC_ENGINE="elasticsearch" && \
            echo -e "  ${CYAN}Auto-detected:${NC} Elasticsearch" || \
        docker ps --format '{{.Names}}' | grep -q "${OS_CONTAINER:-opensearch01}" && export DOC_ENGINE="opensearch" && \
            echo -e "  ${CYAN}Auto-detected:${NC} OpenSearch"
    fi
    
    export NLTK_DATA="$PROJECT_ROOT/nltk_data"
    
    # Cleanup on exit
    cleanup_backend() {
        echo -e "\n${YELLOW}Shutting down backend...${NC}"
        pkill -f "task_executor.py|ragflow_server.py" 2>/dev/null || true
        trap - SIGINT SIGTERM
    }
    trap cleanup_backend SIGINT SIGTERM
    
    # Start services
    local TASK_EXECUTOR_PATH="${TASK_EXECUTOR_PATH:-rag/svr/task_executor.py}"
    local SERVER_PATH="${SERVER_PATH:-api/ragflow_server.py}"
    local SERVER_PORT="${SERVER_PORT:-9380}"
    
    echo -e "  ${BLUE}Starting task_executor...${NC}"
    python3 "$TASK_EXECUTOR_PATH" "${TASK_EXECUTOR_ID:-0}" &
    sleep 2
    
    echo -e "  ${BLUE}Starting ragflow_server...${NC}"
    echo -e "${GREEN}✓ Backend running${NC}"
    echo -e "  ${CYAN}API:${NC} http://${SERVER_HOST:-localhost}:${SERVER_PORT}"
    echo ""
    python3 "$SERVER_PATH" --debug
}

# -----------------------------
# [1] Start Frontend (with hot reload)
# -----------------------------
start_frontend() {
    pgrep -f "node.*vite|npm.*dev" > /dev/null && {
        echo -e "${YELLOW}Frontend already running!${NC} Use option 3 to stop it first"
        return 1
    }
    
    echo -e "${BLUE}--- Starting Frontend (hot reload) ---${NC}"
    cd "$PROJECT_ROOT/web"
    echo -e "${GREEN}✓ Frontend running${NC}\n"
    npm run dev
}

# -----------------------------
# [3] Stop Dev Environment
# -----------------------------
stop_dev() {
    echo -e "${BLUE}--- Stopping Dev Environment ---${NC}"
    
    # Stop processes
    local procs=("ragflow_server.py" "task_executor.py" "node.*vite" "npm.*dev")
    local killed=false
    for proc in "${procs[@]}"; do
        pgrep -f "$proc" > /dev/null && {
            pkill -f "$proc" 2>/dev/null || true
            killed=true
        }
    done
    
    [[ "$killed" == true ]] && {
        sleep 2
        pkill -9 -f "ragflow_server.py|task_executor.py|node.*vite|npm.*dev" 2>/dev/null || true
    } || echo -e "  No processes to stop"
    
    # Docker (optional)
    read -p "  Stop Docker infrastructure? [y/N]: " stop_docker
    [[ "$stop_docker" =~ ^[Yy]$ ]] && {
        cd "$DOCKER_DIR"
        docker compose -f docker-compose-base.yml down
        echo -e "  ${GREEN}✓ Docker stopped${NC}"
    }
    
    echo -e "${GREEN}✓ All services stopped${NC}"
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
    local OLLAMA_MODELS="${OLLAMA_MODELS:-qwen2.5:7b dengcao/Qwen3-Embedding-0.6B:Q8_0}"
    for model in $OLLAMA_MODELS; do
        ollama pull "$model"
    done

    # 2. Xinference & Chatterbox
    echo -e "${BLUE}[2/3] Starting ML Containers...${NC}"
    
    # Xinference
    local XINFERENCE_NAME="${XINFERENCE_NAME:-ragflow-xinference}"
    local XINFERENCE_IMAGE="${XINFERENCE_IMAGE:-xprobe/xinference:latest}"
    local XINFERENCE_PORT="${XINFERENCE_PORT:-9997}"
    if ! docker ps -a --format '{{.Names}}' | grep -q "^${XINFERENCE_NAME}$"; then
        docker run -d --name "$XINFERENCE_NAME" -p "${XINFERENCE_PORT}:${XINFERENCE_PORT}" "$XINFERENCE_IMAGE" xinference-local --host 0.0.0.0 --port "$XINFERENCE_PORT"
    else
        docker start "$XINFERENCE_NAME" &>/dev/null || true
    fi
    
    # Chatterbox
    local CHATTERBOX_DIR="$PROJECT_ROOT/intergrations/chatterbox-tts-api"
    if [[ -d "$CHATTERBOX_DIR" ]]; then
        cd "$CHATTERBOX_DIR/docker"
        docker compose -f docker-compose.cpu.yml up -d
    fi

    local CHATTERBOX_PORT="${CHATTERBOX_PORT:-4123}"
    echo -e "${GREEN}✓ ML Models are starting up.${NC}"
    echo -e "  Xinference:  http://localhost:${XINFERENCE_PORT}"
    echo -e "  Chatterbox:  http://localhost:${CHATTERBOX_PORT}"
}

# -----------------------------
# [5] Stop ML Models
# -----------------------------
stop_models() {
    echo -e "${YELLOW}--- Stopping Local ML Models ---${NC}"
    
    # Stop Containers
    local ML_CONTAINERS="${ML_CONTAINERS:-ragflow-xinference ragflow-chatterbox chatterbox-tts-api-cpu}"
    for container in $ML_CONTAINERS; do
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
    
    # Status check helpers
    check_proc() { pgrep -f "$1" > /dev/null && echo -e "${2}:${NC} ${GREEN}RUNNING${NC}" || echo -e "${2}:${NC} ${RED}STOPPED${NC}"; }
    check_docker() { docker ps --format '{{.Names}}' | grep -qE "$1" && echo -e "${2}:${NC} ${GREEN}RUNNING${NC}" || echo -e "${2}:${NC} ${RED}STOPPED${NC}"; }
    
    check_proc "ragflow_server.py" "Backend"
    check_proc "node.*vite|npm.*dev" "Frontend"
    
    local INFRA_SERVICES="${INFRA_SERVICES:-mysql|minio|redis|infinity|es01|opensearch01}"
    local count=$(docker ps --format '{{.Names}}' | grep -Ec "$INFRA_SERVICES" || echo 0)
    [[ $count -gt 0 ]] && echo -e "Infra:${NC} ${GREEN}RUNNING ($count)${NC}" || echo -e "Infra:${NC} ${RED}STOPPED${NC}"
    
    # Vector DB
    if docker ps --format '{{.Names}}' | grep -q "${ES_CONTAINER:-es01}"; then
        echo -e "Vector DB:${NC} ${GREEN}Elasticsearch${NC}"
    elif docker ps --format '{{.Names}}' | grep -q "${OS_CONTAINER:-opensearch01}"; then
        echo -e "Vector DB:${NC} ${GREEN}OpenSearch${NC}"
    elif docker ps --format '{{.Names}}' | grep -q "${INFINITY_CONTAINER:-infinity}"; then
        echo -e "Vector DB:${NC} ${GREEN}Infinity${NC}"
    else
        echo -e "Vector DB:${NC} ${RED}STOPPED${NC}"
    fi
    
    check_proc "ollama" "Ollama"
    check_docker "${XINFERENCE_NAME:-ragflow-xinference}" "Xinference"
    check_docker "${CHATTERBOX_PATTERN:-ragflow-chatterbox|chatterbox-tts-api-cpu}" "Chatterbox"
    echo ""
}

show_menu() {
    echo -e "${CYAN}Available Actions:${NC}"
    echo -e "  ${GREEN}0)${NC} Initial Setup          ${BLUE}(Install deps + Start Docker)${NC}"
    echo -e "  ${GREEN}1)${NC} Start Frontend          ${BLUE}(Start frontend with hot reload)${NC}"
    echo -e "  ${GREEN}2)${NC} Start Backend           ${BLUE}(Start backend with auto-reload)${NC}"
    echo -e "  ${GREEN}3)${NC} Stop Dev Environment    ${BLUE}(Stop RAGFlow + Infra)${NC}"
    echo -e "  ${GREEN}4)${NC} Run Models Locally      ${BLUE}(Start LLM/ASR/TTS)${NC}"
    echo -e "  ${GREEN}5)${NC} Stop Models Locally     ${BLUE}(Stop ML services)${NC}"
    echo -e "  ${GREEN}6)${NC} Service Status          ${BLUE}(Check status)${NC}"
    echo -e "  ${GREEN}q)${NC} Quit"
    echo ""
    read -p "Select an option [0-6, q]: " choice
}

run_action() {
    case $1 in
        0) initial_setup ;;
        1) start_frontend ;;
        2) start_backend ;;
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
        # Options 1 and 2 run in foreground and exit when stopped, so we won't reach here
        # For other options, wait for Enter
        echo -e "\n${YELLOW}Press Enter to return to menu...${NC}"
        read
    done
fi
